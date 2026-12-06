import os

import pytest

from src.config import config
from src.llm import LlmClient
from src.mcp_client import JurisprudenciaMcpClient
from src.rag_store import RagStore


def _enabled(name: str) -> bool:
    return os.getenv(name, "").lower() in {"1", "true", "yes"}


@pytest.mark.integration
def test_real_supabase_connectivity():
    if not _enabled("RUN_REAL_RAG_INTEGRATION"):
        pytest.skip("Defina RUN_REAL_RAG_INTEGRATION=1 para testar Supabase e Qdrant reais.")
    store = RagStore(
        supabase_url=config.supabase_url,
        supabase_key=config.supabase_service_role_key,
        supabase_bucket=config.supabase_bucket,
        qdrant_url=config.qdrant_url,
        qdrant_key=config.qdrant_api_key,
        qdrant_collection=config.qdrant_collection,
    )
    with store._supabase_client() as client:
        result = client.post(f"{store.supabase_url}/storage/v1/object/list/{store.supabase_bucket}",
                             json={"prefix":"", "limit":1})
        assert result.is_success and isinstance(result.json(), list)

@pytest.mark.integration
def test_real_qdrant_collections():
    if not (_enabled("RUN_REAL_RAG_INTEGRATION") or _enabled("RUN_REAL_QDRANT_INTEGRATION")):
        pytest.skip("Habilite a integração Qdrant para testar a leitura das coleções.")
    store = RagStore()
    rows = store.resumo_colecoes()
    assert rows and all(isinstance(row["points"], int) for row in rows)
    with store._qdrant_client() as client:
        for row in rows:
            res = client.post(f"{store.qdrant_url}/collections/{row['name']}/points/scroll",
                              json={"limit": 1, "with_payload": False, "with_vector": False})
            assert res.is_success and isinstance(res.json()["result"]["points"], list)
            if row["points"] > 0:
                assert res.json()["result"]["points"]



@pytest.mark.asyncio
@pytest.mark.integration
async def test_real_mcp_search_opt_in():
    if not _enabled("RUN_REAL_MCP_INTEGRATION"):
        pytest.skip("Defina RUN_REAL_MCP_INTEGRATION=1 para consultar o MCP real.")
    client = JurisprudenciaMcpClient()
    result = await client.pesquisar_ementas("segurança jurídica", tribunal="STJ")
    assert result.strip()


@pytest.mark.asyncio
@pytest.mark.integration
async def test_real_llm_generation_opt_in():
    if not _enabled("RUN_REAL_LLM_INTEGRATION"):
        pytest.skip("Defina RUN_REAL_LLM_INTEGRATION=1 para chamar o LLM real.")
    provider = os.getenv("REAL_LLM_PROVIDER", config.llm_provider).lower()
    if provider == "gemini":
        if not config.gemini_api_key:
            pytest.skip("GEMINI_API_KEY não configurada.")
        model = os.getenv("REAL_LLM_MODEL", config.gemini_model)
        client = LlmClient(provider="gemini", timeout=60.0)
    else:
        if not config.openrouter_api_key:
            pytest.skip("OPENROUTER_API_KEY não configurada.")
        model = os.getenv("REAL_LLM_MODEL", "openai/gpt-4o-mini")
        client = LlmClient(timeout=60.0)
    result = await client.generate(
        model=model,
        prompt="Responda somente com a palavra OK.",
        max_tokens=64,
    )
    assert result.strip()
