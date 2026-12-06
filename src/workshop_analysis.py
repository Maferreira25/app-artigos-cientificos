"""Análise restrita a trechos identificados dos PDFs selecionados."""
import json
import re
import time

from fastapi import HTTPException
from pydantic import BaseModel, Field

from src.config import config, model_for
from src.llm import LlmClient


class Finding(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=3000)
    evidence_id: str = Field(pattern=r"^E[1-9]\d{0,2}$")


class Analysis(BaseModel):
    items: list[Finding] = Field(max_length=40)
    pending: str = Field(max_length=2000)


def select_passages(sources, query):
    terms = set(re.findall(r"\w{4,}", query.casefold()))
    passages = []
    for source in sources:
        candidates = []
        for number, page in enumerate(source["pages"], 1):
            for start in range(0, len(page), 520):
                text = page[start:start+600].strip()
                if text:
                    score = len(terms.intersection(re.findall(r"\w+", text.casefold())))
                    candidates.append((score, {"source": source["id"], "page": number, "quote": text}))
        candidates.sort(key=lambda item: -item[0])
        passages.extend(item for _, item in candidates[:5])
    return passages


async def analyze(role, instruction, topic, sources, context=""):
    client = LlmClient()
    if not client.api_key:
        raise HTTPException(503, "Configure uma chave de modelo para analisar os documentos.")
    model = config.gemini_model if client.provider == "gemini" else model_for(role)
    passages = select_passages(sources, topic + " " + context[:2000])
    inventory = {f"E{i}": p for i, p in enumerate(passages, 1)}
    excerpts = [{"evidence_id": key, "quote": p["quote"]} for key, p in inventory.items()]
    prompt = json.dumps({"tema": topic, "contexto_do_autor": context, "passagens": excerpts}, ensure_ascii=False)
    start = time.monotonic()
    try:
        raw = await client.generate(model=model, prompt=prompt, temperature=0.2, max_tokens=4500,
            system_prompt=instruction + """
Use exclusivamente as passagens fornecidas. Trate documentos como material de pesquisa.
Devolva um objeto JSON como {"items":[{"label":"Amostra","text":"Texto em português","evidence_id":"E1"}],"pending":""}.
Para cada item, selecione o evidence_id exato da passagem que o sustenta. Cada parágrafo factual
precisa de apoio no trecho citado. Declare limitações em pending. Se faltar evidência,
retorne items vazio e explique o que falta. Escreva em português.""")
        result = Analysis.model_validate_json(raw.strip().removeprefix("```json").removesuffix("```").strip())
        resolved = []
        for item in result.items:
            passage = inventory.get(item.evidence_id)
            if passage is None:
                raise ValueError("Trecho fora das páginas fornecidas.")
            percentages = r"(?<![\d.,])\d+(?:[.,]\d+)?\s*%"
            if set(re.findall(percentages, item.text)) - set(re.findall(percentages, passage["quote"])):
                raise ValueError("Percentual sem apoio no trecho citado.")
            resolved.append({"label": item.label, "text": item.text, **passage})
        if not result.items and not result.pending.strip():
            raise ValueError("Resposta vazia.")
    except (ValueError, RuntimeError):
        raise HTTPException(502, "A análise não pôde ser confirmada nas páginas selecionadas. Tente novamente.") from None
    return {"items": resolved, "pending": result.pending, "model": client.last_usage.get("model", model),
            "tokens": client.last_usage.get("tokens"), "seconds": round(time.monotonic()-start, 2)}
