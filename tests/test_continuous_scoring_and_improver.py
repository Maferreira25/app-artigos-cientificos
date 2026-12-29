import pytest

from src.agents.chief_academic_reviewer import ChiefAcademicReviewer
from src.improver import AcademicPaperImprover
from src.orchestrator import AcademicPipelineOrchestrator
from src.rag_store import RagStore
from src.schemas import DocumentoAcademicoState


def test_continuous_scoring_varies_with_content_density():
    reviewer = ChiefAcademicReviewer(threshold=85.0)

    state_curto = DocumentoAcademicoState(
        titulo="Teste Curto",
        tema="Direito Digital",
        problema_pesquisa="Como regular a responsabilidade civil de plataformas digitais?",
        hipotese="A responsabilidade objetiva mitigada garante reparação efetiva.",
    )
    state_denso = DocumentoAcademicoState(
        titulo="Teste Denso",
        tema="Direito Digital",
        problema_pesquisa=(
            "Como compatibilizar a responsabilidade civil das plataformas digitais "
            "frente à moderação algorítmica de conteúdo ilícito e aos direitos fundamentais "
            "à liberdade de expressão e proteção de dados pessoais no ordenamento brasileiro?"
        ),
        hipotese=(
            "A responsabilidade civil subjetiva qualificada por dever de cuidado sistêmico "
            "e transparência algorítmica equilibra inovação tecnológica e tutela da dignidade humana, "
            "superando a dicotomia clássica entre culpa presumida e risco integral."
        ),
    )

    p_curto = reviewer.avaliar_gate_1_epistemico(state_curto)
    p_denso = reviewer.avaliar_gate_1_epistemico(state_denso)

    assert p_curto.autorizacao_avanco is True
    assert p_denso.autorizacao_avanco is True
    assert p_denso.score_global > p_curto.score_global


@pytest.mark.asyncio
async def test_orchestrator_incremental_improvement_max_3_cycles(tmp_path, monkeypatch):
    orch = AcademicPipelineOrchestrator(
        rag_store=RagStore(storage_dir=tmp_path / "corpus"),
        threshold=99.9,  # força pontuação abaixo do limiar para acionar melhoria incremental
        max_gate_retries=0,
    )
    async def mcp(*args, **kwargs):
        return "STJ REsp 456/SP. Registro consultado."

    async def literature(*args, **kwargs):
        from src.schemas import ArtigoCientificoPesquisadoSchema

        return [ArtigoCientificoPesquisadoSchema(
            titulo=f"Direito Tributário e Segurança Jurídica {i}", autores=autor, ano="2024",
            periodico_ou_repositorio="Revista", doi_ou_url=f"https://example.org/{i}",
            trecho_evidencia=f"Análise da segurança jurídica no caso {i}.", verificada=True,
        ) for i, autor in enumerate(("Ana Silva", "José Souza"))]

    async def generate(**kwargs):
        import json

        sistema = kwargs.get("system_prompt", "")
        if "Planeje uma contribuição" in sistema:
            fontes = json.loads(kwargs["prompt"])["fontes"]
            ids = ["D1", "D2"] + [k for k in fontes if k.startswith("J")][:1]
            return json.dumps(dict(estado_da_arte="Dois casos", lacuna="Critérios", proposta="Teste",
                alternativa="Exceção", objecao="Custo", resposta="Limitação", refutacao="Contraprova",
                matriz=[dict(fonte=k, premissa="Análise", limite="Caso", objecao="Custo",
                             resposta="Limitação", aplicacao="Caso individual") for k in ids]))
        if "parecerista adversarial" in sistema:
            trecho = json.loads(kwargs["prompt"])["paragrafos"]["1"][:50]
            return json.dumps(dict(paragrafo=1, trecho=trecho, critica="Escopo limitado", pendente=False, correcoes=[]))
        if "dois resumos acadêmicos" in kwargs["prompt"]:
            return json.dumps(dict(resumo="Estudo documental dos casos selecionados. " * 22,
                                   abstract="Documentary study of selected cases. " * 22))
        if "apontamentos (lista)" in kwargs["prompt"]:
            return '{"parecer":"Revisado","apontamentos":[]}'
        secao = next((n for n in range(1, 5) if f"SEÇÃO {n}" in kwargs["prompt"]), 0)
        trecho = "O estudo confronta as hipóteses concorrentes com a documentação recuperada. "
        if secao == 2 or "Revise o desenvolvimento" in kwargs["prompt"]:
            return "\n\n".join(f"Análise do caso {i}. " + trecho * 16 for i in range(4))
        return f"Análise da questão {secao}. " + trecho * 10

    monkeypatch.setattr(orch.mcp_client, "call_tool", mcp)
    monkeypatch.setattr(orch.llm_client, "generate", generate)
    monkeypatch.setattr(orch.web_researcher, "pesquisar_tudo", literature)
    orch.reviewer.threshold = 85.0

    # Simular que o Gate 6/global fique < 85.0 na primeira passada e melhore
    calls = {"count": 0}
    original_g6 = orch.reviewer.avaliar_gate_6_homologacao_final

    def fake_g6(state):
        calls["count"] += 1
        parecer = original_g6(state)
        if calls["count"] <= 3:
            parecer.score_global = 80.0
            parecer.autorizacao_avanco = False
        return parecer

    orch.reviewer.avaliar_gate_6_homologacao_final = fake_g6  # type: ignore

    state = await orch.executar_pipeline_completo(
        titulo="Análise de Precedentes",
        tema="Direito Tributário e Segurança Jurídica",
    )
    assert state.ciclos_refinamento <= 3
    assert calls["count"] >= 2


@pytest.mark.asyncio
async def test_improver_removes_hardcoded_resp_when_mcp_returns_real_precedent(tmp_path):
    class FakeMcp:
        async def buscar_teses_vinculantes(self, tema: str) -> str:
            return "STJ - REsp 2.111.222/DF - Tese vinculante real sobre Direito Ambiental."

        async def analisar_tese_juridica(self, tese: str) -> str:
            return "Tese consistente."

    paper = tmp_path / "rascunho.md"
    paper.write_text(
        "# 1. Introdução\n\nTexto introdutório com mais de cinquenta caracteres para refatoração.\n",
        encoding="utf-8",
    )

    from src.llm import LlmClient

    improver = AcademicPaperImprover(
        mcp_client=FakeMcp(),
        rag_store=RagStore(storage_dir=tmp_path / "corpus"),
        llm_client=LlmClient(api_key=""),
    )
    state, _rel = await improver.aprimorar_paper(paper, gerar_pdf=False, gerar_docx=False)
    processos = [p.processo for p in state.precedentes_mcp]
    assert "REsp 1.845.234/SP" not in processos
    assert any("REsp 2.111.222/DF" in p for p in processos)
