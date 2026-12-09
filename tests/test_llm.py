import json

import pytest
import httpx
from src.llm import LlmClient
from src.llm import usage_reporter


@pytest.mark.asyncio
async def test_usage_reports_returned_model_and_tokens_without_document_text():
    def handler(request):
        return httpx.Response(200,json={"model":"actual","usage":{"total_tokens":12},
                              "choices":[{"message":{"content":"ok"}}]})
    calls = []
    token = usage_reporter.set(calls.append)
    try:
        client = LlmClient(api_key="test", provider="openrouter", transport=httpx.MockTransport(handler))
        await client.generate("requested", "Conteúdo reservado")
    finally:
        usage_reporter.reset(token)
    assert calls[0]["model"] == "actual" and calls[0]["tokens"] == 12
    assert calls[0]["seconds"] >= 0 and "reservado" not in str(calls)

@pytest.mark.asyncio
async def test_llm_client_mock():
    def handler(request: httpx.Request):
        payload = {
            "choices": [
                {
                    "message": {
                        "content": "Análise acadêmica estruturada com rigor dogmático."
                    }
                }
            ]
        }
        return httpx.Response(200, json=payload)

    transport = httpx.MockTransport(handler)
    client = LlmClient(api_key="sk-mock-key", transport=transport, provider="openrouter")

    resp = await client.generate(
        model="anthropic/claude-fable-5.2",
        prompt="Escreva a seção teórica."
    )
    assert "Análise acadêmica estruturada" in resp

@pytest.mark.asyncio
async def test_llm_client_offline_fallback():
    # Sem chave de API (string vazia), deve retornar modo offline sem erro
    client = LlmClient(api_key="")
    resp = await client.generate(
        model="openai/gpt-6-astra",
        prompt="Problema de pesquisa"
    )
    assert "[Modo Offline Heurístico]" in resp

@pytest.mark.asyncio
async def test_llm_client_null_content_and_refusal():
    def handler(request: httpx.Request):
        payload = {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "refusal": "Solicitação acadêmica com conteúdo sensível recusada pelo filtro do modelo."
                    }
                }
            ]
        }
        return httpx.Response(200, json=payload)

    transport = httpx.MockTransport(handler)
    client = LlmClient(api_key="sk-mock-key", transport=transport, provider="openrouter")

    resp = await client.generate(
        model="deepseek/deepseek-chat",
        prompt="Auditoria adversarial"
    )
    assert "recusada pelo filtro" in resp

@pytest.mark.asyncio
async def test_llm_client_strip_thinking_tags():
    def handler(request: httpx.Request):
        payload = {
            "choices": [
                {
                    "message": {
                        "content": "<think>\nPlanejamento do texto aqui...\n</think>\nTexto acadêmico finalizado sem tags internas."
                    }
                }
            ]
        }
        return httpx.Response(200, json=payload)

    transport = httpx.MockTransport(handler)
    client = LlmClient(api_key="sk-mock-key", transport=transport, provider="openrouter")

    resp = await client.generate(
        model="deepseek/deepseek-r1-0528",
        prompt="Raciocínio com CoT"
    )
    assert "<think>" not in resp
    assert "</think>" not in resp
    assert resp == "Texto acadêmico finalizado sem tags internas."

@pytest.mark.asyncio
async def test_llm_client_fallback_model_retry():
    tentativas = []
    def handler(request: httpx.Request):
        import json
        body = json.loads(request.content.decode("utf-8"))
        modelo_chamado = body["model"]
        tentativas.append(modelo_chamado)
        
        if modelo_chamado == "openai/gpt-6-astra":
            # Primeira tentativa falha com erro 503
            return httpx.Response(503, json={"error": "Model overloaded"})
        else:
            # Segunda tentativa com modelo fallback tem sucesso
            return httpx.Response(200, json={
                "choices": [{"message": {"content": "Resposta bem-sucedida do modelo fallback."}}]
            })

    transport = httpx.MockTransport(handler)
    client = LlmClient(api_key="sk-mock-key", transport=transport, provider="openrouter")

    resp = await client.generate(
        model="openai/gpt-6-astra",
        prompt="Pergunta epistemológica",
        fallback_model="google/gemini-4-argon"
    )
    assert "Resposta bem-sucedida do modelo fallback." in resp
    assert tentativas == ["openai/gpt-6-astra", "google/gemini-4-argon"]


@pytest.mark.asyncio
async def test_llm_client_gemini_compatibilidade():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/models/gemini-test:generateContent")
        assert request.url.params["key"] == "AIza-test"
        body = json.loads(request.content)
        assert body["contents"][0]["parts"][0]["text"] == "Responda OK"
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "OK"}]}}]},
        )

    transport = httpx.MockTransport(handler)
    client = LlmClient(
        api_key="AIza-test",
        provider="gemini",
        base_url="https://gemini.test/v1beta",
        transport=transport,
    )
    result = await client.generate("gemini-test", "Responda OK", max_tokens=8)
    assert result == "OK"


@pytest.mark.asyncio
async def test_llm_client_gemini_rotates_keys_and_falls_back_to_gpt_then_deepseek(monkeypatch):
    from src.config import config

    monkeypatch.setattr(config, "gemini_api_key", "gem-k1")
    monkeypatch.setattr(config, "gemini_api_keys_raw", "gem-k2")
    monkeypatch.setattr(config, "openrouter_api_key", "or-key-test")
    monkeypatch.setattr(config, "fallback_gpt_model", "openai/gpt-4o-mini")
    monkeypatch.setattr(config, "fallback_deepseek_model", "deepseek/deepseek-chat")

    chamadas = []

    def handler(request: httpx.Request) -> httpx.Response:
        if "gemini.test" in str(request.url) or "generativelanguage.googleapis.com" in str(request.url):
            chamadas.append(("gemini", request.url.params["key"]))
            return httpx.Response(429, json={"error": {"code": 429, "message": "Quota exceeded"}})
        body = json.loads(request.content.decode("utf-8"))
        chamadas.append(("openrouter", body["model"]))
        if body["model"] == "openai/gpt-4o-mini":
            return httpx.Response(429, json={"error": "GPT quota exceeded"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "Resposta via DeepSeek fallback"}}]})

    client = LlmClient(provider="gemini", transport=httpx.MockTransport(handler))
    resp = await client.generate(model="gemini-2.0-flash", prompt="Teste rotação")
    assert resp == "Resposta via DeepSeek fallback"
    assert ("gemini", "gem-k1") in chamadas
    assert ("gemini", "gem-k2") in chamadas
    assert ("openrouter", "openai/gpt-4o-mini") in chamadas
    assert ("openrouter", "deepseek/deepseek-chat") in chamadas
    assert chamadas.index(("openrouter", "openai/gpt-4o-mini")) < chamadas.index(("openrouter", "deepseek/deepseek-chat"))


def test_books_embedding_rotates_gemini_keys_on_429(monkeypatch):
    from src.books_catalog import BooksCatalogService
    from src.config import config

    monkeypatch.setattr(config, "gemini_api_key", "gem-emb-1")
    monkeypatch.setattr(config, "gemini_api_keys_raw", "gem-emb-2")
    chaves_usadas = []

    def handler(request: httpx.Request) -> httpx.Response:
        key = request.url.params["key"]
        chaves_usadas.append(key)
        if key == "gem-emb-1":
            return httpx.Response(429, json={"error": "Quota"})
        return httpx.Response(200, json={"embedding": {"values": [0.25] * 768}})

    svc = BooksCatalogService(gemini_transport=httpx.MockTransport(handler))
    vec = svc._gerar_embedding_768("violência doméstica")
    assert vec is not None and len(vec) == 768
    assert chaves_usadas == ["gem-emb-1", "gem-emb-2"]



@pytest.mark.asyncio
async def test_llm_client_hybrid_routing_by_model_name(monkeypatch):
    from src.config import config

    monkeypatch.setattr(config, "llm_provider", "gemini")
    monkeypatch.setattr(config, "gemini_api_key", "gem-hyb")
    monkeypatch.setattr(config, "gemini_api_keys_raw", "")
    monkeypatch.setattr(config, "openrouter_api_key", "or-hyb")
    chamadas = []

    def handler(request: httpx.Request) -> httpx.Response:
        if "openrouter.ai" in str(request.url):
            body = json.loads(request.content.decode("utf-8"))
            chamadas.append(("openrouter", body["model"]))
            return httpx.Response(200, json={"choices": [{"message": {"content": "ok-or"}}]})
        chamadas.append(("gemini", request.url.path))
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok-gem"}]}}]})

    client = LlmClient(transport=httpx.MockTransport(handler))
    assert await client.generate(model="anthropic/claude-opus-5.5", prompt="oi") == "ok-or"
    assert await client.generate(model="gemini-4-carbon", prompt="oi") == "ok-gem"
    assert chamadas[0] == ("openrouter", "anthropic/claude-opus-5.5")
    assert chamadas[1][0] == "gemini" and chamadas[1][1].endswith("/models/gemini-4-carbon:generateContent")
