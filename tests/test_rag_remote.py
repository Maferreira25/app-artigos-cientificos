import json
import httpx
import pytest

from src.rag_store import RagStore


def test_rag_store_remote_requires_credentials_when_no_storage_dir(monkeypatch):
    monkeypatch.setattr("src.config.config.supabase_url", None)
    monkeypatch.setattr("src.config.config.supabase_service_role_key", None)
    monkeypatch.setattr("src.config.config.qdrant_url", None)
    monkeypatch.setattr("src.config.config.qdrant_api_key", None)

    store = RagStore()
    with pytest.raises(RuntimeError, match=r"(?i)Supabase|Qdrant|credenciais"):
        store.salvar_documento("doc-1", {"tema": "tributario"}, "Conteúdo teste")


def test_rag_store_remote_save_list_and_verify_with_mock_transport():
    saved_objects = {}
    qdrant_points = []

    def supabase_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and "/storage/v1/object/" in request.url.path:
            key = request.url.path.split("/storage/v1/object/")[-1]
            saved_objects[key] = request.content.decode("utf-8")
            return httpx.Response(200, json={"Key": key})
        if request.method == "POST" and "/storage/v1/object/list/" in request.url.path:
            items = [{"name": k.split("/")[-1]} for k in saved_objects.keys()]
            return httpx.Response(200, json=items)
        if request.method == "GET" and "/storage/v1/object/" in request.url.path:
            key = request.url.path.split("/storage/v1/object/")[-1]
            if key in saved_objects:
                return httpx.Response(200, text=saved_objects[key])
            return httpx.Response(404, json={"error": "not found"})
        return httpx.Response(404)

    def qdrant_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "PUT" and "/collections/" in request.url.path and request.url.path.endswith("/points"):
            body = json.loads(request.content.decode("utf-8"))
            qdrant_points.extend(body.get("points", []))
            return httpx.Response(200, json={"status": "ok"})
        if request.method == "PUT" and "/collections/" in request.url.path:
            return httpx.Response(200, json={"result": True})
        if request.method == "POST" and request.url.path.endswith("/points/scroll"):
            return httpx.Response(200, json={"result": {"points": qdrant_points}})
        return httpx.Response(200, json={"status": "ok"})

    store = RagStore(
        supabase_url="https://example.supabase.co",
        supabase_key="service-role-key",
        qdrant_url="https://example.qdrant.io",
        qdrant_key="qdrant-key",
        supabase_transport=httpx.MockTransport(supabase_handler),
        qdrant_transport=httpx.MockTransport(qdrant_handler),
    )

    ref = store.salvar_documento(
        "stj-tema-123",
        {"tribunal": "STJ", "processo": "REsp 2.000.001/SP"},
        "Precedente real sobre responsabilidade civil.",
    )
    assert "stj-tema-123.md" in str(ref)
    assert len(saved_objects) == 1
    assert len(qdrant_points) == 1
    assert store.verificar_citacao_no_corpus("REsp 2.000.001/SP") is True
    assert store.verificar_citacao_no_corpus("REsp 9.999.999/XX") is False
