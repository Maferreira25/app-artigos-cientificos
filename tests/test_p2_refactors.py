import httpx
import pytest

from src.agents.defense_validator_agent import DefenseValidatorAgent
from src.domain_fallbacks import (
    obter_precedentes_fallback_por_tema,
    obter_referencias_base_por_tema,
)
from src.llm import LlmClient
from src.mcp_client import JurisprudenciaMcpClient
from src.orchestrator import AcademicPipelineOrchestrator
from src.rag_store import RagStore
from src.schemas import DocumentoAcademicoState


def test_domain_fallbacks_do_not_leak_maria_da_penha_into_other_themes():
    precs_tributario = obter_precedentes_fallback_por_tema("Modulação de Efeitos Tributários")
    processos = [p.processo for p in precs_tributario]
    assert "REsp 2.070.857/MG" not in processos
    assert "ADI 6138" not in processos

    refs_tributario = obter_referencias_base_por_tema("Modulação de Efeitos Tributários")
    assert not any("Maria da Penha" in r for r in refs_tributario)

    precs_genero = obter_precedentes_fallback_por_tema("Medidas Protetivas da Lei Maria da Penha")
    assert any("2.070.857" in p.processo for p in precs_genero)


def test_defense_validator_rejects_unindexed_citation_without_fixed_whitelist(tmp_path):
    store = RagStore(storage_dir=tmp_path / "corpus")
    agent = DefenseValidatorAgent(rag_store=store, llm_client=LlmClient(api_key=""))
    state = DocumentoAcademicoState(
        titulo="Teste",
        tema="Tema Genérico",
        capitulos={"1. Introdução": "Conforme decidido no REsp 2.070.857/MG pelo STJ."},
        precedentes_mcp=[],
    )
    erros = agent.auditar_citacoes_contra_corpus(state)
    assert len(erros) == 1
    assert "2.070.857" in erros[0]


@pytest.mark.asyncio
async def test_orchestrator_retries_rejected_gate_and_succeeds(tmp_path, monkeypatch):
    def mcp_handler(request: httpx.Request):
        return httpx.Response(200, json={
            "jsonrpc": "2.0",
            "id": 1,
            "result": {"content": [{"type": "text", "text": "Resposta mock MCP"}]}
        })

    transport = httpx.MockTransport(mcp_handler)
    mcp_client = JurisprudenciaMcpClient(mcp_url="http://mock-mcp:8787", transport=transport)
    rag_store = RagStore(storage_dir=tmp_path / "corpus")
    orchestrator = AcademicPipelineOrchestrator(
        mcp_client=mcp_client,
        rag_store=rag_store,
        llm_client=LlmClient(api_key=""),
        threshold=85.0,
        max_gate_retries=1,
    )

    chamadas_epistemic = {"count": 0}
    orig_fn = orchestrator.epistemic_agent.formular_problema_e_hipotese

    async def flaky_epistemic(state, tema, recorte_tematico=None):
        chamadas_epistemic["count"] += 1
        if chamadas_epistemic["count"] == 1:
            state.tema = tema
            state.problema_pesquisa = "Curto"
            state.hipotese = "Curto"
            return state
        return await orig_fn(state, tema, recorte_tematico=recorte_tematico)

    monkeypatch.setattr(orchestrator.epistemic_agent, "formular_problema_e_hipotese", flaky_epistemic)

    eventos = []
    state = await orchestrator.executar_pipeline_completo(
        titulo="Teste de Retry no Gate 1",
        tema="Precedentes Vinculantes",
        progress_callback=lambda ev: eventos.append(ev),
    )

    assert chamadas_epistemic["count"] == 2
    assert state.status_geral == "REPROVADO_GATE_2"
    assert state.precedentes_mcp == []
    assert any(ev["status"] == "RETRYING" and ev["gate"] == "GATE_1_EPISTEMICO" for ev in eventos)
