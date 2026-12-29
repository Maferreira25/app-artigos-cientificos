"""Preferências locais e catálogo público do OpenRouter para o painel."""
import asyncio
import sqlite3
from contextlib import closing

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.config import ASTRA_MODEL, config, model_for, modelos_banca, selected_models

ROLES = {
    "supervisor": "Supervisão", "literature": "Pesquisa", "methodology": "Método",
    "writer": "Redação", "defense": "Banca", "research_advisor": "Orientação de pesquisa",
    "counter_review": "Contraparecerista", "arbiter": "Árbitro de divergências",
}
QUALITIES = {
    ASTRA_MODEL: "GPT-6.3 Astra para avaliação crítica e conferência dos fundamentos do artigo.",
    "openai/gpt-6.2-astra": "Raciocínio aprofundado para problemas científicos exigentes.",
    "openai/gpt-6.2-sol": "Versatilidade e eficiência em tarefas do dia a dia.",
    "anthropic/claude-fable-5.2": "Teto máximo para redação científica densa e raciocínio complexo.",
    "anthropic/claude-opus-5.5": "Alta qualidade em prosa acadêmica, síntese doutrinária e revisão.",
    "anthropic/claude-sonnet-5.5": "Execução de tarefas com objetivos e limites bem definidos.",
    "google/gemini-4-neon": "Rapidez em tarefas que exigem várias etapas.",
    "google/gemini-4-carbon": "Contexto longo (1M) com raciocínio avançado da família Gemini.",
    "openai/gpt-5.4": "Banca examinadora rigorosa de família distinta para auditoria.",
    "openai/gpt-4o-mini": "Modelo leve para revisão do manuscrito.",
    "anthropic/claude-haiku-4.5": "Revisão independente das críticas e das evidências.",
    "google/gemini-3.5-flash": "Análise das divergências entre pareceres.",
    "openai/gpt-5-mini": "Auditoria crítica rápida e econômica.",
    "deepseek/deepseek-v4-pro": "Ótimo custo-benefício em extração, metodologia e estruturação.",
    "anthropic/claude-sonnet-4.6": "Elaboração e revisão de documentos em várias rodadas.",
}
MODEL_PROFILES: dict[str, dict[str, str]] = {
    "equilibrado": {
        "research_advisor": "anthropic/claude-opus-5.5",
        "supervisor": "deepseek/deepseek-v4-pro",
        "literature": "deepseek/deepseek-v4-pro",
        "methodology": "deepseek/deepseek-v4-pro",
        "writer": "anthropic/claude-opus-5.5",
        "defense": ASTRA_MODEL,
        "counter_review": "google/gemini-3.5-flash",
        "arbiter": "deepseek/deepseek-v4-pro",
    },
    "maximo": {
        "research_advisor": "anthropic/claude-fable-5.2",
        "supervisor": "anthropic/claude-opus-5.5",
        "literature": "deepseek/deepseek-v4-pro",
        "methodology": "deepseek/deepseek-v4-pro",
        "writer": "anthropic/claude-fable-5.2",
        "defense": "openai/gpt-5.4",
    },
    "economico": {
        "research_advisor": "anthropic/claude-sonnet-5.5",
        "supervisor": "deepseek/deepseek-v4-pro",
        "literature": "deepseek/deepseek-v4-pro",
        "methodology": "deepseek/deepseek-v4-pro",
        "writer": "deepseek/deepseek-v4-pro",
        "defense": "openai/gpt-5-mini",
    },
}


def apply_model_profile(perfil: str | None) -> None:
    """Sobrepõe os modelos do contexto atual conforme o perfil escolhido na execução."""
    chave = (perfil or "").strip().lower()
    if chave not in MODEL_PROFILES:
        return
    atual = dict(selected_models.get() or {})
    atual.update(MODEL_PROFILES[chave])
    selected_models.set(atual)
CATALOG_URL = "https://openrouter.ai/api/v1/models"
router = APIRouter(prefix="/api/config/models")


def _preferences(changes=None):
    with closing(sqlite3.connect(config.jobs_db_path, timeout=5)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS model_preferences (role TEXT PRIMARY KEY, model TEXT NOT NULL)")
        if changes:
            if changes.keys() & {"defense", "counter_review", "arbiter"}:
                db.execute("BEGIN IMMEDIATE")
                anteriores = dict(db.execute("SELECT role, model FROM model_preferences"))
                try:
                    modelos_banca(anteriores | changes)
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from None
            db.executemany("INSERT OR REPLACE INTO model_preferences VALUES (?, ?)", changes.items())
        return dict(db.execute("SELECT role, model FROM model_preferences"))


async def use_model_preferences():
    # Cada requisição e suas tarefas em segundo plano usam a mesma seleção.
    saved = await asyncio.to_thread(_preferences)
    if config.llm_provider != "openrouter":
        saved = {key: value for key, value in saved.items() if key == "research_advisor"}
    selected_models.set(saved)


async def available_models():
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.get(CATALOG_URL)
            response.raise_for_status()
            entries = response.json()["data"]
            return {
                item["id"]: {"name": item["name"], "quality": QUALITIES[item["id"]]}
                for item in entries if item["id"] in QUALITIES
                and "text" in item["architecture"]["output_modalities"]
            }
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "Catálogo do OpenRouter indisponível. Tente novamente.") from None


@router.get("")
async def options():
    await use_model_preferences()
    warning = None
    try:
        catalog = await available_models()
    except HTTPException as exc:
        catalog = {}
        warning = exc.detail
    return {"roles": ROLES, "current": {role: model_for(role) for role in ROLES},
            "options": catalog, "profiles": MODEL_PROFILES,
            "warning": warning, "provider": config.llm_provider}


class ModelChanges(BaseModel):
    models: dict[str, str] = Field(min_length=1, max_length=len(ROLES))


@router.put("")
async def save_models(request: ModelChanges):
    changes = request.models
    if changes.keys() - ROLES.keys():
        raise HTTPException(422, "Etapa desconhecida.")
    if config.llm_provider != "openrouter" and changes.keys() - {"research_advisor"}:
        raise HTTPException(409, "Selecione OpenRouter como provedor da aplicação.")
    ativos = {v for k, v in changes.items() if v or k not in {"counter_review", "arbiter"}}
    if ativos - QUALITIES.keys():
        raise HTTPException(422, "Modelo desconhecido.")
    available = await available_models() if ativos else {}
    if ativos - available.keys():
        raise HTTPException(409, "A disponibilidade mudou. Reabra as configurações.")
    await asyncio.to_thread(_preferences, changes)
    return {"saved": changes}
