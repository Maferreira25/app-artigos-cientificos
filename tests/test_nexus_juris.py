import os
import sys
import threading
from datetime import date
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest

from src import nexus_juris
from src.agents.contribution import catalogo
from src.agents.defense_validator_agent import DefenseValidatorAgent
from src.agents.literature_review_agent import LiteratureReviewAgent
from src.config import config
from src.evidence import unir_precedentes
from src.export_renderers.markdown_utils import gerar_referencias_tematicas
from src.exporter import AcademicExporter
from src.improver import AcademicPaperImprover
from src.llm import LlmClient
from src.rag_store import RagStore
from src.schemas import DocumentoAcademicoState

TEMA = ("Lei Maria da Penha e monitoração eletrônica do agressor. Critérios de concessão, "
        "execução e revisão diante de risco atual, contraditório diferido e indisponibilidade de equipamentos.")
TESE = "A indisponibilidade de equipamento de monitoração eletrônica é relevante no caso concreto."
EMENTA = "Ementa sobre as medidas protetivas da Lei Maria da Penha em situação de violência doméstica."
DATA = date(2026, 7, 14)
TJ = (31, "TJGO", "Habeas Corpus", "1111111-22.2026.8.09.0001", "Relator", DATA, TESE, EMENTA)
STJ = (42, "STJ", "AGRAVO REGIMENTAL", "AgRg no RHC 12345", "Relator", DATA, None, EMENTA)


def test_sql_parametrizado_e_somente_leitura(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("DATABASE_URL=postgresql://example.supabase.co/postgres\n", encoding="utf8")
    driver = MagicMock()
    monkeypatch.setitem(sys.modules, "psycopg2", driver)
    conn = driver.connect.return_value
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [TJ, STJ]
    casos = nexus_juris.buscar(env, TEMA + "'; DELETE FROM qualquer; --", 2, ["tjgo"])
    assert len(casos) == 1 and casos[0].processo.startswith("HC 1111111-")
    assert casos[0].ementa == TESE and casos[0].nexus_campo == "legal_thesis"
    assert driver.connect.call_args.kwargs["sslmode"] == "require"
    conn.set_session.assert_called_once_with(readonly=True, autocommit=False)
    sql, args = cursor.execute.call_args.args
    assert "DELETE" not in sql and "repository_scope = 'global'" in sql and "is_active IS TRUE" in sql
    assert args[-2:] == (["TJGO"], 12)
    assert "statement_timeout" in cursor.execute.call_args_list[0].args[0]
    conn.close.assert_called_once()
    conn.commit.assert_not_called()


@pytest.mark.parametrize("tema,limite,filtro", [
    ("", 1, None), (None, 1, None), ("...", 2, None), (TEMA, 0, None),
    (TEMA, -1, None), (TEMA, 2, ["GABINETE"]), (TEMA, 1, ["TJGO' OR TRUE"]),
])
def test_entrada_invalida_nao_consulta(monkeypatch, tema, limite, filtro):
    sql = Mock()
    monkeypatch.setattr(nexus_juris, "_linhas", sql)
    assert nexus_juris.buscar("arquivo", tema, limite, filtro) == []
    sql.assert_not_called()


def test_deduplicacao_e_dados_incompletos(monkeypatch):
    linhas = [TJ, (*TJ[:4], None, *TJ[5:]), (*TJ[:5], None, *TJ[6:]),
              (*STJ[:3], "AgRg no RHC 12.345", *STJ[4:]), STJ,
              (*STJ[:3], "RHC 12345", *STJ[4:]),
              (*TJ[:6], None, None), (*TJ[:3], "", *TJ[4:]),
              (*TJ[:6], None, "Assunto alheio ao tema. " * 5)]
    monkeypatch.setattr(nexus_juris, "_linhas", lambda *args: linhas)
    casos = nexus_juris.buscar("arquivo", TEMA, 5)
    assert [p.processo for p in casos] == ["HC " + TJ[3], "AgRg no RHC 12.345", "RHC 12345"]
    assert casos[1].nexus_campo == "content"
    assert len(unir_precedentes(casos, casos)) == 3
    assert nexus_juris.buscar("arquivo", TEMA, 1) == casos[:1]


def test_indisponibilidade_preserva_alternativa_sem_expor_segredos(monkeypatch, caplog, tmp_path):
    monkeypatch.setattr(config, "nexus_juris_env", "arquivo")
    sql = Mock(side_effect=RuntimeError("segredo-simulado"))
    monkeypatch.setattr(nexus_juris, "_linhas", sql)
    store = RagStore()
    vetorial = Mock(return_value=[dict(source="STJ", process_number="111", process_class="HC", content="Fonte")])
    monkeypatch.setattr(store, "buscar_jurisprudencia_semantica", vetorial)
    assert store.buscar_jurisprudencia_semantica_schemas(TEMA)[0].processo == "HC 111"
    assert "segredo-simulado" not in caplog.text
    assert RagStore(storage_dir=tmp_path).buscar_jurisprudencia_semantica_schemas(TEMA) == []
    sql.assert_called_once()
    vetorial.assert_called_once()


@pytest.mark.asyncio
async def test_revisao_matriz_citacao_parecer_e_releitura(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "nexus_juris_env", "arquivo")
    monkeypatch.setattr(config, "corpus_dir", tmp_path)
    threads = []
    def buscar(*args):
        threads.append(threading.get_ident())
        return [TJ, STJ]

    monkeypatch.setattr(nexus_juris, "_linhas", buscar)
    store = RagStore()
    vetorial = Mock(side_effect=AssertionError("sem consulta vetorial"))
    monkeypatch.setattr(store, "buscar_jurisprudencia_semantica", vetorial)
    llm = Mock(api_key=None, generate=AsyncMock(return_value="Revisão"))
    mcp = AsyncMock()
    mcp.obter_linha_do_tempo.return_value = ""
    mcp.buscar_teses_vinculantes.return_value = "STJ AgRg no RHC 12.345 - Lei Maria da Penha."
    agent = LiteratureReviewAgent(
        rag_store=store, mcp_client=mcp, llm_client=llm,
        books_catalog=Mock(buscar_acervo_tematico=Mock(return_value=[])),
        international_client=Mock(pesquisar_corte_idh=AsyncMock(return_value="")),
        web_researcher=Mock(pesquisar_tudo=AsyncMock(return_value=[])),
    )
    estado = DocumentoAcademicoState(tema=TEMA)
    for _ in range(2):
        await agent.conduzir_revisao_bibliografica(estado)
    assert len(threads) == 2 and threading.get_ident() not in threads
    vetorial.assert_not_called()
    assert [p.nexus_id for p in estado.precedentes_mcp] == [31, 42]
    assert TESE in llm.generate.call_args.kwargs["prompt"]
    assert "Nexus Juris #31, tese cadastrada" in catalogo(estado)["J1"]["referencia"]
    assert "Nexus Juris #42" in AcademicExporter(tmp_path).gerar_parecer_cientifico(estado).read_text(encoding="utf8")
    estado.capitulos = {"1": f"TJGO HC {TJ[3]}. STJ AgRg no RHC 12.345."}
    auditor = DefenseValidatorAgent(rag_store=RagStore(storage_dir=tmp_path))
    assert not auditor.auditar_citacoes_contra_corpus(estado)
    assert len(gerar_referencias_tematicas(estado)) == 2
    estado.capitulos = {"1": "STJ RHC 12345."}
    assert auditor.auditar_citacoes_contra_corpus(estado)
    assert not gerar_referencias_tematicas(estado)
    copias = RagStore(storage_dir=store._work_dir).buscar_jurisprudencia_semantica_schemas(TEMA)
    assert {p.nexus_id for p in copias if p.origem == "nexus"} == {31, 42}
    assert next(p.ementa for p in copias if p.nexus_id == 31) == TESE


@pytest.mark.asyncio
async def test_revisao_de_manuscrito_sem_mcp(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "nexus_juris_env", "arquivo")
    monkeypatch.setattr(config, "output_dir", tmp_path)
    monkeypatch.setattr(config, "corpus_dir", tmp_path / "corpus")
    monkeypatch.setattr(nexus_juris, "_linhas", lambda *args: [TJ, STJ])
    mcp = AsyncMock()
    mcp.buscar_teses_vinculantes.side_effect = TimeoutError
    mcp.analisar_tese_juridica.return_value = ""
    artigo = tmp_path / "artigo.md"
    artigo.write_text(f"# Pesquisa\n\nTema Central: {TEMA}\n\n## 1. Introdução\n\n{EMENTA}", encoding="utf8")
    app = AcademicPaperImprover(mcp_client=mcp, rag_store=RagStore(), llm_client=LlmClient(api_key=""))
    app.defense_agent.submeter_a_banca_sintetica = AsyncMock(return_value=([], ""))
    estado, _ = await app.aprimorar_paper(artigo, gerar_pdf=False, gerar_docx=False)
    assert {p.nexus_id for p in estado.precedentes_mcp} == {31, 42}
    assert "Nexus Juris #31" in estado.marco_teorico


def test_preserva_ressalvas_e_prioriza_escassez(monkeypatch):
    texto = "A prisão já havia sido substituída por outras cautelares no caso concreto. 2. " + TESE
    monkeypatch.setattr(nexus_juris, "_linhas", lambda *args: [STJ, (*TJ[:6], texto, EMENTA)])
    caso, = nexus_juris.buscar("arquivo", TEMA, 1)
    assert caso.nexus_id == 31 and caso.ementa == texto


def test_conexao_fechada_apos_timeout_e_url_invalida(tmp_path, monkeypatch, caplog):
    env = tmp_path / ".env"
    driver = MagicMock()
    monkeypatch.setitem(sys.modules, "psycopg2", driver)
    for dsn in ("", "postgresql://exemplo.invalid/db"):
        env.write_text(f"DATABASE_URL={dsn}\n", encoding="utf8")
        assert nexus_juris.buscar(env, "segurança jurídica", 1) == []
    driver.connect.assert_not_called()
    env.write_text("DATABASE_URL=postgresql://example.supabase.co/postgres\n", encoding="utf8")
    conn = driver.connect.return_value
    conn.cursor.return_value.__enter__.return_value.execute.side_effect = TimeoutError("mensagem privada")
    assert nexus_juris.buscar(env, "segurança jurídica", 1) == []
    assert "mensagem privada" not in caplog.text
    conn.close.assert_called_once()


@pytest.mark.integration
def test_nexus_real():
    if os.getenv("RUN_REAL_NEXUS_INTEGRATION") != "1":
        pytest.skip("Defina RUN_REAL_NEXUS_INTEGRATION=1 para consultar o Nexus Juris.")
    assert config.nexus_juris_env
    store = RagStore()
    for filtro in (None, ["stj"]):
        casos = store.buscar_jurisprudencia_semantica_schemas(TEMA, source_filter=filtro)
        assert 1 <= len(casos) <= 5
        assert all(p.origem == "nexus" and p.nexus_id and p.nexus_campo for p in casos)
        assert len({p.nexus_id for p in casos}) == len(casos)
        if filtro:
            assert all(p.tribunal == "STJ" for p in casos)
        else:
            assert any("indisponibilidade" in p.ementa.casefold() for p in casos)
