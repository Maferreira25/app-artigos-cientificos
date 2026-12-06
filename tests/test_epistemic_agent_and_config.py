import pytest
from pathlib import Path
from src.config import PipelineConfig
from src.schemas import DocumentoAcademicoState
from src.agents.epistemic_agent import EpistemicAgent


class _FakeMcpClient:
    async def mapear_overruling(self, tema: str) -> str:
        return f"Registro de overruling simulado para {tema}."


class _FakeLlmClient:
    def __init__(self, response: str = "", should_fail: bool = False):
        self.response = response
        self.should_fail = should_fail
        self.last_prompt = ""

    async def generate(self, **kwargs) -> str:
        self.last_prompt = kwargs.get("prompt", "")
        if self.should_fail:
            raise RuntimeError("Erro simulado de LLM")
        return self.response


def test_pipeline_config_has_no_directory_side_effect_on_instantiation(tmp_path, monkeypatch):
    corpus_dir = tmp_path / "corpus_test"
    drafts_dir = tmp_path / "drafts_test"
    output_dir = tmp_path / "output_test"
    templates_dir = tmp_path / "templates_test"

    cfg = PipelineConfig(
        base_dir=tmp_path,
        corpus_dir=corpus_dir,
        drafts_dir=drafts_dir,
        output_dir=output_dir,
        templates_dir=templates_dir,
    )
    assert not corpus_dir.exists()
    assert not drafts_dir.exists()
    assert not output_dir.exists()
    assert not templates_dir.exists()

    cfg.ensure_directories()
    assert corpus_dir.is_dir()
    assert drafts_dir.is_dir()
    assert output_dir.is_dir()
    assert templates_dir.is_dir()

def test_epistemic_agent_gera_outline_base_sem_llm():
    state = DocumentoAcademicoState(
        titulo="Titulo de teste",
        tema="Tema de teste",
        problema_pesquisa="Qual e o problema de pesquisa delimitado?",
        hipotese="A hipotese pode ser testada no corpus selecionado.",
    )
    outline = EpistemicAgent._gerar_outline_base(state)
    assert len(outline.secoes) == 4
    assert outline.secoes[0].titulo.startswith("1.")
    assert outline.problema_pesquisa == state.problema_pesquisa


@pytest.mark.asyncio
async def test_epistemic_agent_uses_llm_problem_and_hypothesis():
    llm_text = (
        "1. PROBLEMA DE PESQUISA: Em que medida a inteligência artificial generativa aplicada ao processo civil "
        "altera a motivação das decisões judiciais e a paridade de armas entre as partes?\n\n"
        "2. HIPÓTESE CENTRAL: A adoção de sistemas de apoio decisório sem auditabilidade algorítmica viola o "
        "dever constitucional de fundamentação analítica previsto no art. 489, § 1º, do CPC.\n\n"
        "3. MARCO TEÓRICO PRELIMINAR: Fundamentado em Michele Taruffo e Ronald Dworkin sobre racionalidade decisória."
    )
    llm = _FakeLlmClient(response=llm_text)
    agent = EpistemicAgent(mcp_client=_FakeMcpClient(), llm_client=llm)
    state = DocumentoAcademicoState(titulo="IA e Processo", tema="IA no Processo Civil")

    updated = await agent.formular_problema_e_hipotese(
        state,
        tema="IA no Processo Civil",
        recorte_tematico="Motivação das decisões no CPC/2015",
    )

    assert "inteligência artificial generativa" in updated.problema_pesquisa
    assert "auditabilidade algorítmica" in updated.hipotese
    assert "Michele Taruffo" in updated.marco_teorico
    assert "Motivação das decisões no CPC/2015" in llm.last_prompt


@pytest.mark.asyncio
async def test_epistemic_agent_falls_back_when_llm_fails_or_incomplete():
    llm_fail = _FakeLlmClient(should_fail=True)
    agent = EpistemicAgent(mcp_client=_FakeMcpClient(), llm_client=llm_fail)
    state = DocumentoAcademicoState(titulo="Fallback", tema="Segurança Jurídica")

    updated = await agent.formular_problema_e_hipotese(state, tema="Segurança Jurídica")
    assert len(updated.problema_pesquisa) >= 30
    assert len(updated.hipotese) >= 30
    assert "Segurança Jurídica" in updated.problema_pesquisa

    llm_incomplete = _FakeLlmClient(response="Texto curto sem estrutura")
    agent_inc = EpistemicAgent(mcp_client=_FakeMcpClient(), llm_client=llm_incomplete)
    updated_inc = await agent_inc.formular_problema_e_hipotese(
        DocumentoAcademicoState(titulo="Incompleto", tema="Coisa Julgada"),
        tema="Coisa Julgada",
    )
    assert len(updated_inc.problema_pesquisa) >= 30
    assert "Coisa Julgada" in updated_inc.problema_pesquisa
