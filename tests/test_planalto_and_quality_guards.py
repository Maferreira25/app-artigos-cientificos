"""Testes para busca legislativa no Planalto, filtro de pertinência, citações órfãs e Gate 4."""
import httpx
import pytest

from src.agents.chief_academic_reviewer import ChiefAcademicReviewer
from src.agents.defense_validator_agent import DefenseValidatorAgent
from src.agents.literature_review_agent import LiteratureReviewAgent
from src.agents.sectional_writer_agent import SectionalWriterAgent
from src.export_renderers.markdown_utils import gerar_referencias_tematicas
from src.planalto_client import PlanaltoLegislationClient
from src.rag_store import RagStore
from src.schemas import (
    ArtigoCientificoPesquisadoSchema,
    DocumentoAcademicoState,
    NormaPlanaltoSchema,
)


def test_planalto_extrair_leis_alteradoras_e_decoding():
    html_cp1252 = (
        "<html><head><meta charset='iso-8859-1'></head><body>"
        "<p class='ementa'>Cria mecanismos para coibir a violência doméstica.</p>"
        "<p>Art. 19. § 5º (Incluído pela Lei nº 14.550, de 2023)</p>"
        "<p>Art. 22. § 6º (Incluído pela Lei nº 15.383, de 2026)</p>"
        "<p>Art. 1º (Redação dada pela Lei nº 12.000, de 2009)</p>"
        "</body></html>"
    ).encode("cp1252")

    resp = httpx.Response(200, content=html_cp1252, headers={"Content-Type": "text/html"})
    texto = PlanaltoLegislationClient._decodificar_html(resp)
    assert "violência doméstica" in texto

    alteradoras = PlanaltoLegislationClient.extrair_leis_alteradoras(texto, ano_minimo=2023)
    assert ("15.383", "2026") in alteradoras
    assert ("14.550", "2023") in alteradoras
    assert ("12.000", "2009") not in alteradoras
    assert "Cria mecanismos" in PlanaltoLegislationClient.extrair_ementa_planalto(texto)


@pytest.mark.asyncio
async def test_planalto_buscar_normas_recentes_mock_e_lexml_backup():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "l11340.htm" in url:
            html = (
                "<html><body>Presidência da República"
                "<p class='ementa'>Cria mecanismos para coibir a violência doméstica.</p>"
                "<p>Art. 19 (Incluído pela Lei nº 15.383, de 2026)</p>"
                "</body></html>"
            )
            return httpx.Response(200, text=html)
        if "l15383.htm" in url:
            html = (
                "<html><body>Presidência da República"
                "<p class='ementa'>Altera a Lei nº 11.340/2006 para instituir monitoração eletrônica.</p>"
                "</body></html>"
            )
            return httpx.Response(200, text=html)
        return httpx.Response(404)

    client = PlanaltoLegislationClient(transport=httpx.MockTransport(handler))
    normas = await client.buscar_normas_recentes("Inovações da Lei nº 11.340/2006", ano_minimo=2023)
    numeros = {n.numero for n in normas}
    assert "11.340/2006" in numeros
    assert "15.383/2026" in numeros

    # Cenário negativo: Planalto fora do ar, aciona backup LexML
    def handler_lexml(request: httpx.Request) -> httpx.Response:
        if "lexml.gov.br" in str(request.url):
            xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<searchRetrieveResponse><records><record><recordData>'
                'Lei nº 15.380, de 2026 - Altera a audiência de retratação.'
                '</recordData></record></records></searchRetrieveResponse>'
            )
            return httpx.Response(200, text=xml)
        return httpx.Response(503)

    client_bkp = PlanaltoLegislationClient(transport=httpx.MockTransport(handler_lexml))
    normas_bkp = await client_bkp.buscar_normas_recentes("Violência doméstica", ano_minimo=2023)
    assert any(n.numero == "15.380/2026" and n.fonte == "lexml" for n in normas_bkp)

    # Caso de borda: tema vazio
    assert await client.buscar_normas_recentes("") == []


def test_literature_ranking_prioritizes_relevance_and_recency():
    artigos = [
        ArtigoCientificoPesquisadoSchema(
            titulo="Usucapião e Programa Minha Casa",
            autores="Autor A",
            ano="2017",
            periodico_ou_repositorio="Revista X",
            doi_ou_url="https://openalex.org/W1",
            verificada=True,
            resumo_doutrinario="Proteção da mulher na propriedade.",
        ),
        ArtigoCientificoPesquisadoSchema(
            titulo="Medidas protetivas na Lei Maria da Penha e violência doméstica",
            autores="Autor B",
            ano="2025",
            periodico_ou_repositorio="Revista Y",
            doi_ou_url="https://openalex.org/W2",
            verificada=True,
            resumo_doutrinario="Análise das medidas protetivas contra violência doméstica.",
        ),
    ]
    filtrados = LiteratureReviewAgent._filtrar_fontes_web_pertinentes(
        artigos,
        "Medidas protetivas na violência doméstica e Lei Maria da Penha",
        "Qual a eficácia das medidas protetivas?",
    )
    assert filtrados[0].autores == "Autor B"


def test_gate4_rejeita_secao_curta_ou_vazia():
    reviewer = ChiefAcademicReviewer(threshold=85.0)
    state = DocumentoAcademicoState(
        titulo="Teste",
        tema="Violência Doméstica",
        capitulos={
            "1. Introdução": "Introdução extensa e válida. " * 20,
            "2. Marco Teórico": "Texto curto.",
        },
    )
    parecer = reviewer.avaliar_gate_4_redacao_seccional(state)
    assert parecer.autorizacao_avanco is False
    assert any("Extensão ou densidade" in d.problema_identificado for d in parecer.diretrizes_refatoracao)


def test_auditoria_citacoes_orfas_e_referencias_planalto(tmp_path):
    validator = DefenseValidatorAgent(rag_store=RagStore(storage_dir=tmp_path))
    state = DocumentoAcademicoState(
        tema="Violência doméstica na Lei nº 11.340/2006",
        web_pesquisa_executada=True,
        artigos_pesquisados_web=[
            ArtigoCientificoPesquisadoSchema(
                titulo="Estudo Válido",
                autores="Alice Bianchini",
                ano="2022",
                periodico_ou_repositorio="Revista Z",
                doi_ou_url="https://doi.org/10.1234/abc",
                verificada=True,
            )
        ],
        normas_planalto=[
            NormaPlanaltoSchema(
                numero="15.383/2026",
                ano="2026",
                url="https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2026/lei/l15383.htm",
                ementa="Institui monitoração eletrônica autônoma.",
                data_acesso="24 dez. 2026",
            ),
            NormaPlanaltoSchema(
                numero="15.999/2026",
                ano="2026",
                url="https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2026/lei/l15999.htm",
                ementa="Norma não citada no texto.",
                data_acesso="24 dez. 2026",
            ),
        ],
        capitulos={
            "2. Marco Teórico": (
                "Conforme Bianchini (2022) e a Lei nº 15.383/2026, o sistema evoluiu. "
                "Contudo, segundo (Pedroso, Moraes e Pereira, 2025), há entraves."
            )
        },
    )
    erros = validator.auditar_citacoes_contra_corpus(state)
    assert any("Pedroso, Moraes e Pereira, 2025" in e for e in erros)
    assert not any("Bianchini" in e for e in erros)

    refs = gerar_referencias_tematicas(state)
    assert any("15.383, de 2026" in r and "planalto.gov.br" in r for r in refs)
    assert not any("15.999" in r for r in refs)


@pytest.mark.asyncio
async def test_writer_translates_titulo_en():
    class MockCases:
        async def pesquisar_ementas(self, *args):
            return ""

    class MockLlm:
        api_key = "test"

        async def generate(self, prompt, **kwargs):
            if "Translate ONLY the academic paper title" in prompt:
                return "Recent Legislative Amendments in Addressing Domestic Violence"
            raise RuntimeError("Fallback")

    state = DocumentoAcademicoState(
        titulo="AS RECENTES ALTERAÇÕES LEGISLATIVAS NO ENFRENTAMENTO DA VIOLÊNCIA DOMÉSTICA",
        tema="Lei Maria da Penha",
    )
    writer = SectionalWriterAgent(mcp_client=MockCases(), llm_client=MockLlm())
    res = await writer.redigir_secoes(state)
    assert res.titulo_en == "Recent Legislative Amendments in Addressing Domestic Violence"


def test_formatar_autor_abnt_multiplos_autores_e_sobrenome_composto():
    from src.export_renderers.markdown_utils import _formatar_autor_abnt

    assert _formatar_autor_abnt("Alice Bianchini") == "BIANCHINI, Alice"
    assert _formatar_autor_abnt("BIANCHINI, Alice") == "BIANCHINI, Alice"
    assert _formatar_autor_abnt("Camilla Varella, Adriana Monteiro") == "VARELLA, Camilla; MONTEIRO, Adriana"
    assert _formatar_autor_abnt("Maria Oliveira, Jorge Barros Filho") == "OLIVEIRA, Maria; BARROS FILHO, Jorge"
    assert _formatar_autor_abnt("Ana Silva, Bruno Costa, Carla Lima, Daniel Souza") == "SILVA, Ana et al."


@pytest.mark.asyncio
async def test_planalto_resolver_normas_citadas_adiciona_lei_faltante():
    def handler(request: httpx.Request) -> httpx.Response:
        if "l14550.htm" in str(request.url):
            return httpx.Response(200, text="<html><body>Presidência da República<p class='ementa'>Altera a Lei nº 11.340/2006.</p></body></html>")
        return httpx.Response(404)

    client = PlanaltoLegislationClient(transport=httpx.MockTransport(handler))
    existentes = [NormaPlanaltoSchema(numero="11.340/2006", ano="2006", url="https://planalto/l11340.htm")]
    atualizadas = await client.resolver_normas_citadas("Conforme a Lei nº 11.340/2006 e a Lei nº 14.550/2023.", existentes)
    numeros = {n.numero for n in atualizadas}
    assert {"11.340/2006", "14.550/2023"} <= numeros


def test_extrair_descritores_mcp_curtos():
    desc = LiteratureReviewAgent._extrair_descritores_mcp(
        "Análise das recentes alterações legislativas e jurisprudenciais no enfrentamento da violência doméstica na Lei Maria da Penha"
    )
    assert "Lei Maria da Penha" in desc
    assert len(desc) <= 2


@pytest.mark.asyncio
async def test_official_empirical_researcher_mock_e_fallback():
    from src.empirical_researcher import OfficialEmpiricalResearcher

    def handler(request: httpx.Request) -> httpx.Response:
        html = (
            "<html><body>"
            "<div class='result__title'><a href='https://www.ipea.gov.br/atlas'>Atlas da Violência 2025</a></div>"
            "<div class='result__snippet'>Em 2025, 66% das vítimas de violência doméstica sofreram reincidência.</div>"
            "<div class='result__title'><a href='https://www.cnj.jus.br/painel'>Painel CNJ</a></div>"
            "<div class='result__snippet'>Texto sem número estatístico relevante.</div>"
            "</body></html>"
        )
        return httpx.Response(200, text=html)

    res = OfficialEmpiricalResearcher(transport=httpx.MockTransport(handler))
    dados = await res.pesquisar_dados_empiricos("Violência doméstica Lei Maria da Penha", limite=4)
    assert len(dados) == 1
    assert dados[0].fonte_institucional == "Ipea / Atlas da Violência"
    assert dados[0].valor == "66%"
    assert dados[0].ano == "2025"

    # Caso de borda: tema vazio e erro de rede
    assert await res.pesquisar_dados_empiricos("") == []
    res_err = OfficialEmpiricalResearcher(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    assert await res_err.pesquisar_dados_empiricos("Violência doméstica") == []


@pytest.mark.asyncio
async def test_web_researcher_cotas_internacionais_e_filtro_ingles():
    from src.web_researcher import AcademicWebResearcher

    researcher = AcademicWebResearcher()
    q_en = await researcher.gerar_query_ingles("Inovações na Lei Maria da Penha e medidas protetivas")
    assert "intimate partner violence" in q_en or "protective orders" in q_en

    artigos_en = [
        ArtigoCientificoPesquisadoSchema(
            titulo="Protective orders and electronic monitoring in domestic violence",
            autores="John Doe",
            ano="2025",
            periodico_ou_repositorio="Journal of Law",
            doi_ou_url="https://doi.org/10.1000/test",
            verificada=True,
        )
    ]
    filtrados = LiteratureReviewAgent._filtrar_fontes_web_pertinentes(
        artigos_en,
        "Medidas protetivas na Lei Maria da Penha",
        "Qual a eficácia?",
    )
    assert len(filtrados) == 1


@pytest.mark.asyncio
async def test_sprint3_artigos_chave_e_subsecoes_modulares_secao2():
    html_lei = (
        "<html><body>"
        "<p class='ementa'>Altera a Lei nº 11.340/2006.</p>"
        "<p>Art. 1º Esta Lei altera a Lei nº 11.340, de 7 de agosto de 2006, para prever a violência vicária.</p>"
        "<p>Art. 121-B. Matar descendente ou dependente com o fim de causar sofrimento à mulher.</p>"
        "<p>Art. 3º Esta Lei entra em vigor na data de sua publicação.</p>"
        "</body></html>"
    )
    artigos = PlanaltoLegislationClient.extrair_artigos_chave_planalto(html_lei)
    assert len(artigos) == 2
    assert any("Art. 121-B" in a for a in artigos)

    class MockCases:
        async def pesquisar_ementas(self, *args):
            return ""

    class MockLlm:
        api_key = "test"

        async def generate(self, prompt, **kwargs):
            if "Translate ONLY" in prompt:
                return "Legislative Innovations in Maria da Penha Law"
            if "subseção" in prompt:
                return ("Análise dogmática detalhada dos dispositivos legais recuperados do Planalto e seu impacto na tutela protetiva. " * 6).strip()
            return ("Texto acadêmico contínuo e fundamentado sobre a Lei Maria da Penha e garantias constitucionais. " * 12).strip()

    state = DocumentoAcademicoState(
        titulo="Inovações na Lei Maria da Penha",
        tema="Lei Maria da Penha",
        normas_planalto=[
            NormaPlanaltoSchema(numero="15.384/2026", ano="2026", ementa="Violência vicária", artigos_chave=["Art. 121-B..."]),
            NormaPlanaltoSchema(numero="15.383/2026", ano="2026", ementa="Monitoração eletrônica", artigos_chave=["Art. 22, VIII..."]),
            NormaPlanaltoSchema(numero="15.380/2026", ano="2026", ementa="Retratação", artigos_chave=["Art. 16, parágrafo único..."]),
        ],
    )
    writer = SectionalWriterAgent(mcp_client=MockCases(), llm_client=MockLlm())
    res = await writer.redigir_secoes(state)
    sec2 = list(res.capitulos.values())[1]
    assert "### 2.1" in sec2 or len(sec2.split()) >= 120
