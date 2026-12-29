import pytest

from src.agents.literature_review_agent import LiteratureReviewAgent
from src.schemas import ArtigoCientificoPesquisadoSchema
from src.web_researcher import AcademicWebResearcher


@pytest.mark.asyncio
async def test_web_researcher_reconstruir_abstract():
    researcher = AcademicWebResearcher()
    inverted = {"A": [0], "proteção": [1], "jurídica": [2]}
    abstract = researcher._reconstruir_abstract_openalex(inverted)
    assert abstract == "A proteção jurídica"

@pytest.mark.asyncio
async def test_web_researcher_sintese_markdown():
    artigos = [
        ArtigoCientificoPesquisadoSchema(
            titulo="A Proteção à Mulher na Jurisprudência do STJ",
            autores="Maria Berenice Dias",
            ano="2023",
            periodico_ou_repositorio="Revista dos Tribunais",
            doi_ou_url="https://doi.org/10.1234/exemplo",
            resumo_doutrinario="Estudo aprofundado sobre a autonomia das medidas protetivas.",
            fonte_pesquisa="openalex"
        )
    ]
    md = AcademicWebResearcher.sintetizar_corpus_web_em_markdown(artigos)
    assert "# Acervo de Doutrina e Artigos Científicos" in md
    assert "Maria Berenice Dias" in md
    assert "Revista dos Tribunais" in md
    assert "10.1234/exemplo" in md

@pytest.mark.asyncio
async def test_web_researcher_pesquisa_live_resiliente():
    researcher = AcademicWebResearcher(timeout=8.0)
    # Busca com termo acadêmico real
    artigos = await researcher.pesquisar_tudo("violencia domestica maria da penha", max_total=3)
    assert isinstance(artigos, list)
    # Se houver conexão de rede, deve retornar artigos com metadados
    if artigos:
        assert len(artigos) <= 3
        assert hasattr(artigos[0], "titulo")
        assert hasattr(artigos[0], "periodico_ou_repositorio")

def test_literature_review_normaliza_e_deduplica_referencias():
    artigos = [
        ArtigoCientificoPesquisadoSchema(
            titulo="Fonte A", autores="Autora A", periodico_ou_repositorio="Revista",
            doi_ou_url="https://doi.org/10.1234/a", fonte_pesquisa="openalex"
        ),
        ArtigoCientificoPesquisadoSchema(
            titulo="Fonte A duplicada", autores="Autora A", periodico_ou_repositorio="Revista",
            doi_ou_url="HTTPS://DOI.ORG/10.1234/A", fonte_pesquisa="crossref"
        ),
        ArtigoCientificoPesquisadoSchema(
            titulo="Fonte B", autores="Autora B", periodico_ou_repositorio="Repositorio",
            fonte_pesquisa="scielo"
        ),
    ]

    normalizadas = LiteratureReviewAgent._normalizar_referencias(artigos)

    assert len(normalizadas) == 2
    assert normalizadas[0].id_citacao == "https://doi.org/10.1234/a"
    assert normalizadas[0].origem == "openalex"
    assert not any(item.verificada for item in normalizadas)
