"""Preferências locais e catálogo público do OpenRouter para o painel."""
import asyncio
import sqlite3
from contextlib import closing

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.config import config, model_for, selected_models


ROLES = {
    "supervisor": "Supervisão", "literature": "Pesquisa", "methodology": "Método",
    "writer": "Redação", "defense": "Banca", "research_advisor": "Orientação de pesquisa",
}
QUALITIES = {
    "openai/gpt-6.2-astra": "Raciocínio aprofundado para problemas científicos exigentes.",
    "openai/gpt-6.2-sol": "Versatilidade e eficiência em tarefas do dia a dia.",
    "anthropic/claude-fable-5.2": "Raciocínio em problemas técnicos complexos.",
    "anthropic/claude-sonnet-5.5": "Execução de tarefas com objetivos e limites bem definidos.",
    "google/gemini-4-neon": "Rapidez em tarefas que exigem várias etapas.",
    "anthropic/claude-sonnet-4.6": "Elaboração e revisão de documentos em várias rodadas.",
}
CATALOG_URL = "https://openrouter.ai/api/v1/models"
router = APIRouter(prefix="/api/config/models")


def _preferences(changes=None):
    with closing(sqlite3.connect(config.jobs_db_path, timeout=5)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS model_preferences (role TEXT PRIMARY KEY, model TEXT NOT NULL)")
        if changes:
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
            "options": catalog, "warning": warning, "provider": config.llm_provider}


class ModelChanges(BaseModel):
    models: dict[str, str] = Field(min_length=1, max_length=len(ROLES))


@router.put("")
async def save_models(request: ModelChanges):
    changes = request.models
    if changes.keys() - ROLES.keys():
        raise HTTPException(422, "Etapa desconhecida.")
    if config.llm_provider != "openrouter" and changes.keys() - {"research_advisor"}:
        raise HTTPException(409, "Selecione OpenRouter como provedor da aplicação.")
    if set(changes.values()) - QUALITIES.keys():
        raise HTTPException(422, "Modelo desconhecido.")
    available = await available_models()
    if set(changes.values()) - available.keys():
        raise HTTPException(409, "A disponibilidade mudou. Reabra as configurações.")
    await asyncio.to_thread(_preferences, changes)
    return {"saved": changes}
