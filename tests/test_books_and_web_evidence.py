import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import fitz
import httpx
import pytest
from fastapi.testclient import TestClient

from src.agents.chief_academic_reviewer import ChiefAcademicReviewer
from src.agents.defense_validator_agent import DefenseValidatorAgent
from src.agents.literature_review_agent import LiteratureReviewAgent
from src.agents.sectional_writer_agent import SectionalWriterAgent
from src.books_catalog import BooksCatalogService, MAX_PDF_BYTES
from src.importer import AcademicPaperImporter, PdfExtractionError
from src.schemas import (
    ArtigoCientificoPesquisadoSchema,
    BookEvidenceSchema,
    DocumentoAcademicoState,
    PrecedenteJudicialSchema,
)


def _make_pdf_bytes(pages_text: list[str], encrypt: bool = False) -> bytes:
    doc = fitz.open()
    for text in pages_text:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    if encrypt:
        return doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="user")
    return doc.tobytes()


def test_pdf_extraction_preserves_pages_and_rejects_bad_inputs():
    importer = AcademicPaperImporter()

    # 1. PDF válido preserva página do arquivo e numeração impressa
    pdf_ok = _make_pdf_bytes(["10\nConteúdo da página inicial sobre Lei Maria da Penha.", "11\nSegunda página."])
    pages = importer.extrair_paginas_pdf(pdf_ok)
    assert len(pages) == 2
    assert pages[0]["file_page"] == 1
    assert pages[0]["printed_page"] == "10"
    assert pages[1]["file_page"] == 2
    assert pages[1]["printed_page"] == "11"

    # 2. Formato disfarçado
    with pytest.raises(PdfExtractionError) as exc_magic:
        importer.extrair_paginas_pdf(b"NOT_A_PDF_FILE")
    assert exc_magic.value.code == "invalid_pdf_magic"

    # 3. PDF protegido por senha
    pdf_enc = _make_pdf_bytes(["Texto protegido"], encrypt=True)
    with pytest.raises(PdfExtractionError) as exc_enc:
        importer.extrair_paginas_pdf(pdf_enc)
    assert exc_enc.value.code == "pdf_encrypted"

    # 4. PDF sem texto selecionável (digitalizado sem OCR)
    pdf_empty = _make_pdf_bytes(["", "   "])
    with pytest.raises(PdfExtractionError) as exc_empty:
        importer.extrair_paginas_pdf(pdf_empty)
    assert exc_empty.value.code == "pdf_no_text"


def test_books_ingestion_dedup_size_limit_and_partial_failure(tmp_path, monkeypatch):
    storage_calls = []
    qdrant_points = {}
    fail_qdrant = {"flag": False}

    def sb_handler(request: httpx.Request) -> httpx.Response:
        if "/storage/v1/object/" in str(request.url):
            storage_calls.append(str(request.url))
            return httpx.Response(200, json={"Key": "ok"})
        if "/rest/v1/" in str(request.url):
            return httpx.Response(201, text="")
        return httpx.Response(404)

    def qd_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "GET" and "/collections/" in url:
            return httpx.Response(200, json={"result": {"points_count": len(qdrant_points)}})
        if request.method == "PUT" and "/points" in url:
            if fail_qdrant["flag"]:
                return httpx.Response(500, text="qdrant down")
            body = json.loads(request.content.decode("utf-8"))
            for pt in body["points"]:
                qdrant_points[pt["id"]] = pt
            return httpx.Response(200, json={"status": "ok"})
        if request.method == "POST" and "/points/scroll" in url:
            body = json.loads(request.content.decode("utf-8"))
            bid = None
            for m in body.get("filter", {}).get("must", []):
                if m.get("key") == "book_id":
                    bid = m["match"]["value"]
            pts = [
                {"id": k, "payload": v["payload"]}
                for k, v in qdrant_points.items()
                if bid is None or v["payload"]["book_id"] == bid
            ]
            return httpx.Response(200, json={"result": {"points": pts, "next_page_offset": None}})
        return httpx.Response(404)

    def gm_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embedding": {"values": [0.01] * 768}})

    svc = BooksCatalogService(
        db_path=tmp_path / "jobs.db",
        qdrant_url="https://qdrant.test",
        qdrant_key="qk",
        qdrant_collection="livros_rag_teste",
        supabase_url="https://sb.test",
        supabase_write_key="wk",
        supabase_bucket="livros-teste",
        supabase_table="livros_rag",
        gemini_api_key="gk",
        qdrant_transport=httpx.MockTransport(qd_handler),
        supabase_transport=httpx.MockTransport(sb_handler),
        gemini_transport=httpx.MockTransport(gm_handler),
    )

    # Limite de tamanho
    with pytest.raises(PdfExtractionError) as exc_big:
        svc.preparar_upload_pdf(
            content=b"%PDF-" + b"0" * MAX_PDF_BYTES,
            filename="grande.pdf",
            title="Grande",
            author="Autor",
        )
    assert exc_big.value.code == "file_too_large"

    # Autorização por token
    monkeypatch.setattr("src.books_catalog.config.books_upload_token", "segredo-123")
    pdf_bytes = _make_pdf_bytes(["Texto de teste sobre violência doméstica e medidas protetivas."])
    with pytest.raises(PermissionError):
        svc.preparar_upload_pdf(
            content=pdf_bytes, filename="t.pdf", title="Obra", author="Autor", upload_token="errado"
        )

    # Deduplicação por SHA-256
    rec1, pag1, created1 = svc.preparar_upload_pdf(
        content=pdf_bytes, filename="obra.pdf", title="Obra Teste", author="Maria Silva",
        edition="2ª ed.", upload_token="segredo-123"
    )
    rec2, pag2, created2 = svc.preparar_upload_pdf(
        content=pdf_bytes, filename="obra_copia.pdf", title="Obra Teste", author="Maria Silva",
        edition="2ª ed.", upload_token="segredo-123"
    )
    assert created1 is True
    assert created2 is False
    assert rec1["book_id"] == rec2["book_id"]
    assert pag2 == []

    # Falha parcial entre Storage e Qdrant preserva storage_path e permite retomada sem reupload
    fail_qdrant["flag"] = True
    failed_rec = svc.processar_ingestao_livro(book_id=rec1["book_id"], content=pdf_bytes, paginas=pag1)
    assert failed_rec["status"] == "FAILED"
    assert failed_rec["storage_path"]
    assert len(storage_calls) == 1

    fail_qdrant["flag"] = False
    ok_rec = svc.processar_ingestao_livro(book_id=rec1["book_id"], content=pdf_bytes, paginas=pag1)
    assert ok_rec["status"] == "AVAILABLE"
    assert len(storage_calls) == 1  # não duplicou Storage

    # Catálogo paginação + consulta por ID
    cat = svc.listar_livros(page=1, page_size=10)
    assert cat["total"] == 1
    assert cat["items"][0]["book_id"] == rec1["book_id"]
    trechos = svc.consultar_trechos_livro(rec1["book_id"], "medidas protetivas")
    assert len(trechos) >= 1
    assert trechos[0]["page"] == 1


def test_web_books_endpoints_and_selection_validation(monkeypatch):
    from src.web import app

    sample_books = [
        {"book_id": "b1", "title": "Manual Penal", "author": "Autor A", "edition": "1ª ed.", "status": "AVAILABLE", "available": True},
        {"book_id": "b2", "title": "Manual Penal", "author": "Autor A", "edition": "2ª ed.", "status": "AVAILABLE", "available": True},
        {"book_id": "b3", "title": "Em Processamento", "author": "Autor B", "edition": "", "status": "INDEXING", "available": False},
    ]

    class FakeCatalog:
        def listar_livros(self, query="", page=1, page_size=15):
            items = [b for b in sample_books if not query or query.lower() in b["title"].lower()]
            return {"items": items, "total": len(items), "page": page, "page_size": page_size, "total_pages": 1}

        def obter_livro(self, book_id):
            return next((b for b in sample_books if b["book_id"] == book_id), None)

    monkeypatch.setattr("src.web.BooksCatalogService", FakeCatalog)
    client = TestClient(app)

    res_list = client.get("/api/books")
    assert res_list.status_code == 200
    assert len(res_list.json()["items"]) == 3

    # Livro inexistente -> 404
    res_404 = client.post("/api/generate", json={
        "titulo": "Título Válido de Teste",
        "tema": "Tema Válido de Teste",
        "book_id": "inexistente",
    })
    assert res_404.status_code == 404

    # Livro em processamento -> 409
    res_409 = client.post("/api/generate", json={
        "titulo": "Título Válido de Teste",
        "tema": "Tema Válido de Teste",
        "book_id": "b3",
    })
    assert res_409.status_code == 409


@pytest.mark.asyncio
async def test_three_queries_mandatory_web_and_defense_validation(tmp_path):
    # 1. Mesmo com livro altamente relevante, pesquisa web é executada
    web_mock = MagicMock()
    web_mock.pesquisar_tudo = AsyncMock(return_value=[
        ArtigoCientificoPesquisadoSchema(
            titulo="Inovações da Lei Maria da Penha",
            autores="Ana Souza",
            ano="2024",
            periodico_ou_repositorio="SciELO",
            doi_ou_url="https://doi.org/10.1234/lmp.2024",
            resumo_doutrinario="Análise das medidas protetivas e alterações legislativas recentes.",
            verificada=True,
            fonte_pesquisa="openalex",
        )
    ])
    web_mock.sintetizar_corpus_web_em_markdown = MagicMock(return_value="# Corpus Web")

    mcp_mock = MagicMock()
    mcp_mock.obter_linha_do_tempo = AsyncMock(return_value="STJ REsp 2.070.857/MG")
    mcp_mock.buscar_teses_vinculantes = AsyncMock(return_value=json.dumps([
        {"tribunal": "STJ", "processo": "REsp 2.070.857/MG", "relator": "Min.", "data_julgamento": "2024-05-01", "ementa": "Violência doméstica"}
    ]))

    llm_mock = MagicMock()
    llm_mock.generate = AsyncMock(return_value=(
        "A Lei Maria da Penha sofreu importantes alterações legislativas recentes, conforme evidencia "
        "Ana Souza (2024) e a obra indicada [LIVRO-book1234-C0], ampliando a proteção cautelar."
    ))

    books_mock = MagicMock()
    books_mock.obter_livro.return_value = {
        "book_id": "book1234-5678",
        "title": "Violência Doméstica Comentada",
        "author": "Alice Bianchini",
        "edition": "5ª ed.",
        "available": True,
    }
    books_mock.consultar_trechos_livro.return_value = [{
        "evidence_id": "LIVRO-book1234-C0",
        "book_id": "book1234-5678",
        "title": "Violência Doméstica Comentada",
        "author": "Alice Bianchini",
        "edition": "5ª ed.",
        "chunk_index": 0,
        "page": None,  # livro legado sem paginação
        "printed_page": None,
        "content": "As medidas protetivas na Lei Maria da Penha possuem natureza jurídica autônoma.",
        "adjacent_context": "",
    }]
    books_mock.buscar_acervo_tematico.return_value = []

    from src.rag_store import RagStore
    agent = LiteratureReviewAgent(
        mcp_client=mcp_mock,
        rag_store=RagStore(storage_dir=tmp_path / "rag"),
        llm_client=llm_mock,
        web_researcher=web_mock,
        books_catalog=books_mock,
    )
    state = DocumentoAcademicoState(
        titulo="Inovações da Lei Maria da Penha",
        tema="Violência doméstica e alterações legislativas na Lei Maria da Penha",
        problema_pesquisa="Qual o alcance das alterações recentes da Lei Maria da Penha?",
        livro_indicado_id="book1234-5678",
    )
    state = await agent.conduzir_revisao_bibliografica(state)
    assert state.web_pesquisa_executada is True
    assert state.web_pesquisa_pendencia == ""
    assert state.livro_consulta_status == "CONSULTADO_COM_CONTRIBUICAO"
    web_mock.pesquisar_tudo.assert_awaited_once()
    books_mock.consultar_trechos_livro.assert_called_once()
    books_mock.buscar_acervo_tematico.assert_called_once()

    # 2. Redação recebe evidência e registra seção
    writer = SectionalWriterAgent(mcp_client=mcp_mock, llm_client=llm_mock, web_researcher=web_mock)
    llm_mock.generate = AsyncMock(return_value=(
        "Parágrafo acadêmico denso analisando as alterações legislativas na Lei Maria da Penha, "
        "articulando a posição de Alice Bianchini [LIVRO-book1234-C0] com os achados da web e precedentes."
    ) * 4)
    state = await writer.redigir_secoes(state)
    assert state.evidencias_livro[0].secao_contribuicao

    # 3. Banca detecta citação de ID inexistente e página inventada para livro sem paginação
    validator = DefenseValidatorAgent(mcp_client=mcp_mock, rag_store=RagStore(storage_dir=tmp_path / "rag"), llm_client=llm_mock)
    state.capitulos["sec"] = "Conforme [LIVRO-falso99-C9] e Bianchini, p. 42, o argumento procede."
    erros = validator.auditar_citacoes_contra_corpus(state)
    assert any("LIVRO-falso99-C9" in e for e in erros)
    assert any("página ausente" in e for e in erros)

    # 4. Sem fonte web verificável e pertinente -> sinaliza pendência e bloqueia homologação automática no Gate 6
    web_mock.pesquisar_tudo = AsyncMock(return_value=[])
    state_no_web = DocumentoAcademicoState(
        titulo="Tema Teste",
        tema="Violência doméstica",
        problema_pesquisa="Como funciona?",
        livro_indicado_id="book1234-5678",
    )
    state_no_web = await agent.conduzir_revisao_bibliografica(state_no_web)
    assert state_no_web.web_pesquisa_pendencia != ""
    reviewer = ChiefAcademicReviewer()
    parecer = reviewer.avaliar_gate_6_homologacao_final(state_no_web)
    assert parecer.autorizacao_avanco is False


@pytest.mark.asyncio
async def test_out_of_theme_book_technical_failure_and_batch_isolation(tmp_path, monkeypatch):
    from src.rag_store import RagStore
    from src.web import app

    web_mock = MagicMock()
    web_mock.pesquisar_tudo = AsyncMock(return_value=[
        ArtigoCientificoPesquisadoSchema(
            titulo="Violência Doméstica e Medidas Protetivas",
            autores="Ana Souza",
            ano="2024",
            periodico_ou_repositorio="SciELO",
            doi_ou_url="https://doi.org/10.1234/vd.2024",
            resumo_doutrinario="Violência doméstica e Lei Maria da Penha.",
            verificada=True,
            fonte_pesquisa="openalex",
        )
    ])
    web_mock.sintetizar_corpus_web_em_markdown = MagicMock(return_value="# Web")

    mcp_mock = MagicMock()
    mcp_mock.obter_linha_do_tempo = AsyncMock(return_value="")
    mcp_mock.buscar_teses_vinculantes = AsyncMock(return_value="")

    llm_mock = MagicMock()
    llm_mock.generate = AsyncMock(return_value="Síntese acadêmica.")

    books_mock = MagicMock()
    books_mock.obter_livro.return_value = {
        "book_id": "book-tributario",
        "title": "Direito Tributário Geral",
        "author": "Paulo Barros",
        "edition": "1ª ed.",
        "available": True,
    }
    books_mock.consultar_trechos_livro.return_value = [{
        "evidence_id": "LIVRO-booktrib-C0",
        "book_id": "book-tributario",
        "title": "Direito Tributário Geral",
        "author": "Paulo Barros",
        "edition": "1ª ed.",
        "chunk_index": 0,
        "page": 12,
        "printed_page": "12",
        "content": "O fato gerador do ICMS ocorre na saída da mercadoria do estabelecimento.",
        "adjacent_context": "",
    }]
    books_mock.buscar_acervo_tematico.return_value = []

    agent = LiteratureReviewAgent(
        mcp_client=mcp_mock,
        rag_store=RagStore(storage_dir=tmp_path / "rag2"),
        llm_client=llm_mock,
        web_researcher=web_mock,
        books_catalog=books_mock,
    )
    state_off = DocumentoAcademicoState(
        titulo="Violência Doméstica",
        tema="Violência doméstica na Lei Maria da Penha",
        problema_pesquisa="Qual o alcance das medidas protetivas?",
        livro_indicado_id="book-tributario",
    )
    state_off = await agent.conduzir_revisao_bibliografica(state_off)
    assert state_off.livro_consulta_status == "CONSULTADO_SEM_CONTRIBUICAO"
    assert state_off.evidencias_livro[0].pertinente is False

    # Falha técnica na consulta do livro
    books_mock.consultar_trechos_livro.side_effect = RuntimeError("Qdrant timeout")
    state_err = await agent.conduzir_revisao_bibliografica(
        DocumentoAcademicoState(
            titulo="Violência Doméstica",
            tema="Violência doméstica",
            problema_pesquisa="Alcance?",
            livro_indicado_id="book-tributario",
        )
    )
    assert state_err.livro_consulta_status == "FALHA_TECNICA"

    # Paginação de /api/books e rejeição HTTP 422 de upload inválido
    catalog_items = [
        {"book_id": f"id-{i}", "title": f"Livro {i:02d}", "author": "Autor", "edition": "1ª ed.", "available": True, "status": "AVAILABLE"}
        for i in range(5)
    ]

    class FakeCatalog2(BooksCatalogService):
        def __init__(self):
            super().__init__(db_path=tmp_path / "jobs2.db")
        def listar_livros(self, query="", page=1, page_size=2):
            start = (page - 1) * page_size
            return {
                "items": catalog_items[start : start + page_size],
                "total": len(catalog_items),
                "page": page,
                "page_size": page_size,
                "total_pages": 3,
            }

        def obter_livro(self, book_id):
            return next((b for b in catalog_items if b["book_id"] == book_id), None)

    monkeypatch.setattr("src.web.BooksCatalogService", FakeCatalog2)
    client = TestClient(app)
    p1 = client.get("/api/books?page=1&page_size=2").json()
    p2 = client.get("/api/books?page=2&page_size=2").json()
    p3 = client.get("/api/books?page=3&page_size=2").json()
    ids = [b["book_id"] for b in p1["items"] + p2["items"] + p3["items"]]
    assert ids == [f"id-{i}" for i in range(5)]

    bad_upload = client.post(
        "/api/books/upload",
        files={"arquivo": ("falso.pdf", b"NOT_A_PDF", "application/pdf")},
        data={"titulo": "Teste", "autor": "Autor"},
    )
    assert bad_upload.status_code == 422


def test_cited_book_appears_in_abnt_references():
    from src.export_renderers.markdown_utils import gerar_referencias_tematicas

    state = DocumentoAcademicoState(
        titulo="Artigo Teste",
        tema="Execução Penal",
        capitulos={
            "2. Marco Teórico": "A progressão de regime segue a doutrina [LIVRO-nucci123-C10]."
        },
        evidencias_livro=[
            BookEvidenceSchema(
                evidence_id="LIVRO-nucci123-C10",
                book_id="nucci123",
                title="Curso de Execução Penal",
                author="Guilherme de Souza Nucci",
                edition="3ª edição",
                chunk_index=10,
                trecho="Trecho relevante.",
                secao_contribuicao="2. Marco Teórico",
            )
        ],
    )
    refs = gerar_referencias_tematicas(state)
    assert any("NUCCI, Guilherme de Souza. *Curso de Execução Penal*. 3ª edição." in r for r in refs)


def test_supabase_write_client_headers_for_new_and_legacy_keys(tmp_path):
    from src.books_catalog import BooksCatalogService

    db_file = tmp_path / "books_headers.db"

    svc_secret = BooksCatalogService(
        db_path=db_file,
        supabase_url="https://example.supabase.co",
        supabase_write_key="sb_secret_test_key_123",
    )
    with svc_secret._supabase_write_client() as client_secret:
        assert client_secret.headers.get("apikey") == "sb_secret_test_key_123"
        assert "authorization" not in {k.lower() for k in client_secret.headers.keys()}

    svc_pub = BooksCatalogService(
        db_path=db_file,
        supabase_url="https://example.supabase.co",
        supabase_write_key="sb_publishable_test_key_123",
    )
    with svc_pub._supabase_write_client() as client_pub:
        assert client_pub.headers.get("apikey") == "sb_publishable_test_key_123"
        assert "authorization" not in {k.lower() for k in client_pub.headers.keys()}

    svc_legacy = BooksCatalogService(
        db_path=db_file,
        supabase_url="https://example.supabase.co",
        supabase_write_key="eyJhbGciOiJIUzI1NiJ9.legacy.jwt",
    )
    with svc_legacy._supabase_write_client() as client_legacy:
        assert client_legacy.headers.get("apikey") == "eyJhbGciOiJIUzI1NiJ9.legacy.jwt"
        assert client_legacy.headers.get("authorization") == "Bearer eyJhbGciOiJIUzI1NiJ9.legacy.jwt"
