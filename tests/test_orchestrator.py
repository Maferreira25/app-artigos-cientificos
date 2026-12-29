import httpx
import pytest

from src.exporter import AcademicExporter
from src.mcp_client import JurisprudenciaMcpClient
from src.orchestrator import AcademicPipelineOrchestrator
from src.rag_store import RagStore


@pytest.mark.asyncio
async def test_orchestrator_end_to_end_flow(tmp_path, monkeypatch):
    # Mock do servidor MCP respondendo as tools chamadas pelos agentes
    def mcp_handler(request: httpx.Request):
        import json
        body = json.loads(request.content.decode("utf-8"))
        tool_name = body.get("params", {}).get("name", "")
        
        text_map = {
            "listar_overruling_tema": "Mutação jurisprudencial registrada no Tema 1015 do STJ.",
            "linha_do_tempo_precedentes": "1998: Início da controvérsia. 2015: CPC institui rito dos repetitivos. 2023: Fixação da tese.",
            "buscar_precedentes_qualificados": "STJ REsp 1.845.234/SP fixou tese vinculante com eficácia geral sobre a matéria.",
            "analisar_jurimetria": "STJ analisou 4.520 recursos com 82% de aderência à tese vinculante.",
            "pesquisar_jurisprudencia": "Ementa oficial: RECURSO ESPECIAL. AÇÃO COLETIVA. PRESCRIÇÃO INTERCORRENTE.",
            "analisar_tese_juridica": "Pontos de cautela da tese: confrontar com o entendimento da Corte Especial quanto à retroatividade."
        }
        
        resp_text = text_map.get(tool_name, "Resposta genérica de ferramenta MCP")
        return httpx.Response(200, json={
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "content": [{"type": "text", "text": resp_text}]
            }
        })

    transport = httpx.MockTransport(mcp_handler)
    mcp_client = JurisprudenciaMcpClient(mcp_url="http://mock-mcp:8787", transport=transport)
    rag_store = RagStore(storage_dir=tmp_path / "corpus")
    from src.llm import LlmClient
    offline_llm = LlmClient(api_key="")
    
    orchestrator = AcademicPipelineOrchestrator(
        mcp_client=mcp_client,
        rag_store=rag_store,
        llm_client=offline_llm,
        threshold=85.0
    )

    async def generated(model, prompt, **kwargs):
        secao = next((n for n in range(1, 5) if f"SEÇÃO {n}" in prompt), 0)
        return (f"Análise da questão {secao}. " + "O estudo examina o alcance das decisões e as limitações da análise documental. " * 9
                + "A análise inclui o STJ REsp 1.845.234/SP.")

    async def search(*args, **kwargs):
        from src.schemas import ArtigoCientificoPesquisadoSchema
        return [
            ArtigoCientificoPesquisadoSchema(
                titulo="Precedentes Vinculantes e Segurança Jurídica",
                autores="Autor Teste",
                ano="2025",
                periodico_ou_repositorio="SciELO",
                doi_ou_url="https://doi.org/10.1234/prec.2025",
                verificada=True,
                fonte_pesquisa="openalex",
            )
        ]

    monkeypatch.setattr(orchestrator.web_researcher, "pesquisar_tudo", search)
    monkeypatch.setattr(offline_llm, "generate", generated)
    state = await orchestrator.executar_pipeline_completo(
        titulo="A Eficácia Vinculante dos Precedentes Judiciais",
        tema="Precedentes Vinculantes e Segurança Jurídica"
    )

    # Verificação de status geral
    assert state.status_geral == "REPROVADO_GATE_6"
    assert state.refatoracao_pendente is True
    assert "pending" in state.abstract.lower()

    # Verificação dos 6 gates
    assert len(state.pareceres_gates) == 6
    for gate_name, parecer in state.pareceres_gates.items():
        if gate_name.endswith("HOMOLOGACAO_FINAL"):
            assert parecer.autorizacao_avanco is False
        else:
            assert parecer.autorizacao_avanco is True
            assert parecer.score_global >= 85.0

    # Verificação do corpus indexado
    docs = rag_store.listar_documentos()
    assert len(docs) > 0
    assert rag_store.verificar_citacao_no_corpus("1.845.234") is True

    # Verificação da exportação consolidada
    exporter = AcademicExporter(output_dir=tmp_path / "output")
    md_file = exporter.gerar_markdown_consolidado(state)
    assert md_file.exists()
    conteudo_exportado = md_file.read_text(encoding="utf-8")
    assert "A Eficácia Vinculante dos Precedentes Judiciais" in conteudo_exportado
    assert "Referências" in conteudo_exportado
    assert "DWORKIN, Ronald" not in conteudo_exportado
    assert "REsp 1.845.234/SP" in conteudo_exportado

