"""Testes para fallback lexical de livros, grafo de leis alteradoras, referências do usuário e UI."""
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from src.agents.contribution import catalogo
from src.agents.literature_review_agent import LiteratureReviewAgent
from src.books_catalog import BooksCatalogService
from src.planalto_client import PlanaltoLegislationClient
from src.schemas import DocumentoAcademicoState, ReferenciaUsuarioSchema
from src.web_jobs import GeneratePaperRequest


def test_buscar_acervo_tematico_fallback_lexical_sem_embedding(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/points/scroll")
        return httpx.Response(
            200,
            json={
                "result": {
                    "points": [
                        {
                            "payload": {
                                "book_id": "b1",
                                "title": "Curso de Processo Penal",
                                "author": "Autor Excluido",
                                "edition": "2024",
                                "chunk_index": 0,
                                "page": 10,
                                "content": "Monitoração eletrônica na Lei Maria da Penha.",
                            }
                        },
                        {
                            "payload": {
                                "book_id": "b2",
                                "title": "Direitos Fundamentais e Proteção",
                                "author": "Ingo Sarlet",
                                "edition": "13. ed.",
                                "chunk_index": 2,
                                "page": 88,
                                "content": "Proibição de proteção deficiente e monitoração eletrônica na violência doméstica.",
                            }
                        },
                        {
                            "payload": {
                                "book_id": "b3",
                                "title": "Direito Tributário",
                                "author": "Outro",
                                "edition": "2022",
                                "chunk_index": 1,
                                "page": 5,
                                "content": "Imposto sobre circulação de mercadorias.",
                            }
                        },
                    ]
                }
            },
        )

    service = BooksCatalogService(
        qdrant_url="https://qdrant.local",
        qdrant_key="k",
        qdrant_collection="books",
    )
    monkeypatch.setattr(service, "_gerar_embedding_768", lambda texto: None)
    monkeypatch.setattr(
        service,
        "_qdrant_client",
        lambda: httpx.Client(transport=httpx.MockTransport(handler)),
    )

    res = service.buscar_acervo_tematico(
        "monitoração eletrônica violência doméstica", limite=3, exclude_book_id="b1"
    )
    assert len(res) == 1
    assert res[0]["book_id"] == "b2"
    assert res[0]["author"] == "Ingo Sarlet"


@pytest.mark.asyncio
async def test_planalto_preserva_leis_alteradoras_diretas_mesmo_sem_termo_na_ementa():
    html_base = """
    <html><body>
      <p>Institui mecanismos para coibir a violência doméstica e familiar contra a mulher.</p>
      <p>Art. 12-D. Monitoração eletrônica. (Incluído pela Lei nº 15.383, de 2026)</p>
    </body></html>
    """
    html_alt = """
    <html><body>
      <p>Altera dispositivos para dispor sobre novos mecanismos tecnológicos de segurança.</p>
      <p>Art. 1º Esta Lei altera dispositivo específico.</p>
    </body></html>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        if "l11340.htm" in u:
            return httpx.Response(200, text=html_base)
        if "l15383.htm" in u:
            return httpx.Response(200, text=html_alt)
        return httpx.Response(404)

    cli = PlanaltoLegislationClient(transport=httpx.MockTransport(handler))
    normas = await cli.buscar_normas_recentes(
        "Lei 11.340/2006 proteção jurídica", ano_minimo=2023, limite=5
    )
    numeros = {n.numero for n in normas}
    assert "11.340/2006" in numeros
    assert "15.383/2026" in numeros


@pytest.mark.asyncio
async def test_referencias_usuario_integradas_em_literature_agent_e_catalogo():
    refs = [
        ReferenciaUsuarioSchema(
            tipo="livro",
            titulo="A Eficácia dos Direitos Fundamentais",
            autor="Ingo Wolfgang Sarlet",
            ano="2018",
            referencia="p. 210",
            trecho="A proibição de proteção deficiente exige atuação estatal proporcional.",
        ),
        ReferenciaUsuarioSchema(
            tipo="artigo",
            titulo="Monitoração eletrônica e risco atual",
            autor="Maria Silva",
            ano="2026",
            referencia="https://exemplo.org/artigo",
            trecho="O estudo analisa critérios de revisão da medida protetiva de urgência.",
        ),
        ReferenciaUsuarioSchema(
            tipo="lei",
            titulo="15.383/2026",
            autor="Altera a Lei 11.340/2006",
            ano="2026",
            referencia="",
            trecho="Art. 12-D. Verificada a existência de risco atual ou iminente, o agressor será submetido à monitoração eletrônica.",
        ),
    ]
    req = GeneratePaperRequest(
        titulo="Teste de referências manuais",
        tema="Lei Maria da Penha e monitoração eletrônica",
        referencias_usuario=refs,
    )
    assert len(req.referencias_usuario) == 3

    state = DocumentoAcademicoState(
        titulo=req.titulo,
        tema=req.tema,
        referencias_usuario=req.referencias_usuario,
    )
    agent = LiteratureReviewAgent(
        mcp_client=AsyncMock(
            pesquisar_ementas=AsyncMock(return_value=""),
            obter_linha_do_tempo=AsyncMock(return_value=""),
            buscar_teses_vinculantes=AsyncMock(return_value=""),
            mapear_overruling=AsyncMock(return_value=""),
            pesquisar_corte_idh=AsyncMock(return_value=""),
        ),
        rag_store=MagicMock(
            buscar_jurisprudencia_semantica_schemas=MagicMock(return_value=[]),
            salvar_documento=MagicMock(),
            storage_dir=None,
        ),
    )
    agent.web_researcher.pesquisar_tudo = AsyncMock(return_value=[])
    agent.books_catalog.buscar_acervo_tematico = MagicMock(return_value=[])
    agent.llm_client = MagicMock(api_key="")

    state = await agent.conduzir_revisao_bibliografica(state)
    cat = catalogo(state)
    tipos = {k[0] for k in cat}
    assert {"B", "D", "L"} <= tipos
    assert any("Sarlet" in v["referencia"] for v in cat.values())
    assert any("15.383/2026" in v["referencia"] for v in cat.values())


def test_ui_possui_rotas_e_controles_de_referencias_usuario():
    html = Path("src/static/index.html").read_text(encoding="utf-8")
    for marcador in (
        'id="user-refs-panel"',
        "function addUserRef()",
        "referencias_usuario: _userRefs",
        "/api/books/upload",
        "/api/books?q=",
        "/api/generate",
    ):
        assert marcador in html
    assert html.count("_userRefs.length = 0") == 1


def test_buscar_acervo_tematico_fallback_lexical_pagina_scroll(monkeypatch):
    chamadas = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json as _json
        body = _json.loads(request.content.decode())
        chamadas.append(body.get("offset"))
        if body.get("offset") is None:
            return httpx.Response(
                200,
                json={
                    "result": {
                        "points": [
                            {
                                "payload": {
                                    "book_id": "b1",
                                    "title": "Direito Tributário",
                                    "author": "A",
                                    "edition": "2020",
                                    "chunk_index": 0,
                                    "page": 1,
                                    "content": "Tributos estaduais.",
                                }
                            }
                        ],
                        "next_page_offset": "cursor-2",
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "result": {
                    "points": [
                        {
                            "payload": {
                                "book_id": "b2",
                                "title": "Violência Doméstica e Tutela",
                                "author": "Lenio Streck",
                                "edition": "2024",
                                "chunk_index": 1,
                                "page": 42,
                                "content": "Proibição de proteção deficiente e monitoração eletrônica.",
                            }
                        }
                    ],
                    "next_page_offset": None,
                }
            },
        )

    service = BooksCatalogService(
        qdrant_url="https://qdrant.local",
        qdrant_key="k",
        qdrant_collection="books",
    )
    monkeypatch.setattr(service, "_gerar_embedding_768", lambda texto: None)
    monkeypatch.setattr(
        service,
        "_qdrant_client",
        lambda: httpx.Client(transport=httpx.MockTransport(handler)),
    )

    res = service.buscar_acervo_tematico("monitoração eletrônica", limite=2)
    assert chamadas == [None, "cursor-2"]
    assert len(res) == 1
    assert res[0]["author"] == "Lenio Streck"
