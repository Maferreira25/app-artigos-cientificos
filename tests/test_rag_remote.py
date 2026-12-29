import httpx
import pytest


def test_reader_checks_uid_and_preserves_path(monkeypatch):
    from src.config import config
    for name,value in {"supabase_url":"https://project.invalid", "supabase_reader_uid":"reader",
                       "supabase_reader_email":"reader@example.invalid","supabase_reader_password":"test"}.items():
        monkeypatch.setattr(config,name,value)
    uid = "other"
    def handler(request):
        if request.url.path == "/auth/v1/token":
            return httpx.Response(200,json={"user":{"id":uid},"access_token":"session","expires_in":3600})
        assert request.url.path.endswith("/authenticated/jurisprudencia-payloads/stj/2021/test.md")
        assert request.headers["authorization"] == "Bearer session"
        return httpx.Response(200,text="conteúdo")
    store = RagStore(supabase_key="sb_publishable_test",supabase_bucket="jurisprudencia-payloads",
                     supabase_transport=httpx.MockTransport(handler))
    with pytest.raises(RuntimeError,match="login"):
        store.carregar_documento("stj/2021/test.md")
    uid = "reader"
    assert store.carregar_documento("stj/2021/test.md")[1] == "conteúdo"
    with pytest.raises(ValueError):
        store.carregar_documento("stj/../test.md")

from src.rag_store import RagStore


def test_local_capture_with_remote_read_only(tmp_path, monkeypatch):
    from src.config import config
    monkeypatch.setattr(config, "corpus_dir", tmp_path)
    requests = []

    def read_only(request):
        requests.append((request.method, request.url.path))
        if request.url.path.endswith("/points/scroll"):
            return httpx.Response(200, json={"result": {"points": []}})
        raise AssertionError("A captura de fontes tentou acessar o acervo remoto")

    transport = httpx.MockTransport(read_only)
    store = RagStore(supabase_url="https://example.invalid", supabase_key="test",
                     qdrant_url="https://example.invalid", qdrant_key="test", qdrant_collection="unica",
                     supabase_transport=transport, qdrant_transport=transport)
    path = store.salvar_documento("julgado", {"tribunal": "STJ"}, "Trecho")
    assert path.is_relative_to(tmp_path) and path.read_text(encoding="utf-8").endswith("Trecho\n")
    assert requests == []
    assert not store.verificar_citacao_no_corpus("REsp 999")
    assert requests == [("POST", f"/collections/{store.qdrant_collection}/points/scroll")]


def test_collections_are_independent_and_books_do_not_confirm_cases(monkeypatch):
    from src.config import config
    monkeypatch.setattr(config, "qdrant_collection", "publica")
    monkeypatch.setattr(config, "qdrant_additional_judicial_collections", "gabinete, publica ,gabinete")
    monkeypatch.setattr(config, "qdrant_book_collection", "livros")
    monkeypatch.setattr(config, "supabase_service_role_key", None)
    calls = []

    def read(request):
        name = request.url.path.split("/")[2]
        calls.append((request.method,name))
        if name == "publica":
            return httpx.Response(403)
        if request.method == "GET":
            return httpx.Response(200,json={"result":{"points_count":17}})
        assert request.method == "POST" and request.url.path.endswith("/points/scroll")
        payload = {"metadata":{"tribunal":"STJ"}} if name == "gabinete" else {"content":"Trecho pesquisado"}
        return httpx.Response(200,json={"result":{"points":[{"payload":payload}]}})

    store = RagStore(qdrant_url="https://q.invalid", qdrant_key="test", qdrant_transport=httpx.MockTransport(read))
    assert [row["points"] for row in store.resumo_colecoes()] == [None, 17, 17]
    assert list(store.metadados_judiciais({"STJ"})) == [{"tribunal":"STJ"}]
    assert calls[-2:] == [("POST","publica"),("POST","gabinete")]
    assert store.verificar_citacao_no_corpus("trecho pesquisado")
    assert calls[-1] == ("POST","livros")


def test_buscar_jurisprudencia_semantica_cruza_qdrant_e_supabase(monkeypatch):
    import json

    from src.config import config

    monkeypatch.setattr(config, "qdrant_additional_judicial_collections", "")
    monkeypatch.setattr(config, "qdrant_collection", "public_ementas")
    monkeypatch.setattr("src.books_catalog.BooksCatalogService._gerar_embedding_768", lambda self, t: [0.1] * 768)

    def qdrant_handler(request):
        assert request.url.path == "/collections/public_ementas/points/search"
        body = json.loads(request.content.decode("utf-8"))
        assert body["filter"] == {"must": [{"key": "source", "match": {"any": ["stj"]}}]}
        return httpx.Response(200, json={"result": [{"id": 10, "score": 0.91}, {"id": 20, "score": 0.85}]})

    def supabase_handler(request):
        assert request.url.path == "/rest/v1/jurisprudence"
        assert request.url.params["id"] == "in.(10,20)"
        return httpx.Response(200, json=[
            {"id": 20, "source": "STJ", "process_class": "HC", "process_number": "222/SP", "legal_thesis": "Tese B"},
            {"id": 10, "source": "STJ", "process_class": "REsp", "process_number": "111/DF", "legal_thesis": "Tese A"},
        ])

    store = RagStore(
        supabase_url="https://sb.invalid",
        supabase_key="test",
        qdrant_url="https://qd.invalid",
        qdrant_key="test",
        supabase_transport=httpx.MockTransport(supabase_handler),
        qdrant_transport=httpx.MockTransport(qdrant_handler),
    )
    schemas = store.buscar_jurisprudencia_semantica_schemas("segurança jurídica", limit=2, source_filter=["stj"])
    assert len(schemas) == 2
    assert schemas[0].processo == "REsp 111/DF"
    assert schemas[1].processo == "HC 222/SP"


def test_rag_store_fallback_automatico_para_banco_local(tmp_path, monkeypatch):
    from src.config import config

    monkeypatch.setattr(config, "corpus_dir", tmp_path)
    monkeypatch.setattr(config, "supabase_url", None)
    monkeypatch.setattr(config, "supabase_service_role_key", None)
    monkeypatch.setattr(config, "qdrant_url", None)
    monkeypatch.setattr(config, "qdrant_api_key", None)

    (tmp_path / "stj-resp-123456.md").write_text(
        "---\ntipo: acordao_precedente\ntribunal: STJ\nprocesso: REsp 123.456/DF\n---\n\n"
        "Ementa: Precedentes vinculantes e segurança jurídica.",
        encoding="utf-8",
    )

    store = RagStore()
    docs = store.listar_documentos()
    assert len(docs) == 1
    assert store.verificar_citacao_no_corpus("123.456") is True

    schemas = store.buscar_jurisprudencia_semantica_schemas("segurança jurídica", limit=3)
    assert len(schemas) == 1
    assert schemas[0].tribunal == "STJ"
    assert schemas[0].processo == "REsp 123.456/DF"

