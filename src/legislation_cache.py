"""Contingência local de recortes oficiais, segregada por consulta e corpus."""
import asyncio
import hashlib
import json
import logging
import os
import tempfile
import time
from pathlib import Path

import httpx

from src.planalto_client import PlanaltoLegislationClient
from src.schemas import NormaPlanaltoSchema

logger = logging.getLogger(__name__)
VALIDADE = 7 * 24 * 3600


def _oficial(n):
    numero, _, ano = n.numero.partition("/")
    return (n.fonte == "planalto" and ano == n.ano and bool(n.data_acesso.strip())
            and numero.replace(".", "").isdigit() and len(ano) == 4 and ano.isdigit()
            and any(t.strip() for t in n.artigos_chave)
            and n.url in PlanaltoLegislationClient.construir_urls_planalto(numero, ano))


def _persistir(arquivo, normas):
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    dados = {"consulta": arquivo.stem, "instante": time.time(),
             "normas": [n.model_dump() for n in normas]}
    temporario = tempfile.NamedTemporaryFile(dir=arquivo.parent, delete=False, mode="w", encoding="utf8")
    try:
        with temporario:
            json.dump(dados, temporario, ensure_ascii=False)
        os.replace(temporario.name, arquivo)
    finally:
        Path(temporario.name).unlink(missing_ok=True)


def _ler(arquivo):
    if arquivo.stat().st_size > 2_000_000:
        return []
    dados = json.loads(arquivo.read_text(encoding="utf8"))
    if dados["consulta"] != arquivo.stem or not 0 <= time.time() - dados["instante"] <= VALIDADE:
        return []
    normas = [NormaPlanaltoSchema.model_validate(n) for n in dados["normas"]]
    return [n.model_copy(update={"fonte": "planalto_cache"}) for n in normas if _oficial(n)]


async def recuperar_normas(client, pasta, tema, citadas):
    try:
        atuais = await client.buscar_normas_recentes(tema=tema, normas_citadas=citadas) or []
    except (OSError, httpx.HTTPError, RuntimeError, ValueError) as exc:
        logger.warning("Consulta legislativa indisponível (%s)", type(exc).__name__)
        atuais = []
    consulta = " ".join((tema or "").casefold().split())
    if not consulta:
        return atuais
    chave = hashlib.sha256(consulta.encode()).hexdigest()
    arquivo = Path(pasta) / ".legislacao" / f"{chave}.json"
    oficiais = [n for n in atuais if _oficial(n)]
    try:
        if oficiais:
            await asyncio.to_thread(_persistir, arquivo, oficiais)
        else:
            copias = await asyncio.to_thread(_ler, arquivo)
            numeros = {n.numero for n in copias}
            return copias + [n for n in atuais if n.numero not in numeros]
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("Cópia legislativa indisponível (%s)", type(exc).__name__)
    return atuais
