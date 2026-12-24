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
