import json

import httpx
import pytest

from src.llm import LlmClient, usage_reporter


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
@pytest.mark.parametrize("primario,alternativo", [
    ("openai/gpt-6.3-astra", "outro/modelo"),
    ("outro/modelo", "openai/gpt-6.3-astra"),
    ("anthropic/claude-opus-5.5", "outro/modelo"),
    ("openai/gpt-6.3-astra", "anthropic/claude-opus-5.5"),
])
async def test_temperatura_respeita_modelo_efetivo_em_cada_tentativa(monkeypatch, primario, alternativo):
    from unittest.mock import AsyncMock

    monkeypatch.setattr("src.llm.asyncio.sleep", AsyncMock())
    chamadas = []

    def responder(request):
        chamadas.append(json.loads(request.content))
        if len(chamadas) == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    client = LlmClient(provider="openrouter", api_key="teste", transport=httpx.MockTransport(responder))
    assert await client.generate(primario, "Teste", fallback_model=alternativo, temperature=0.2,
                                 cache_prefix="Tes") == "ok"
    assert [c["model"] for c in chamadas] == [primario, alternativo]
    for chamada in chamadas:
        if chamada["model"] == "openai/gpt-6.3-astra":
            assert "temperature" not in chamada
            assert "prompt_cache_key" in chamada
        else:
            assert "prompt_cache_key" not in chamada and "prompt_cache_options" not in chamada
            assert chamada["messages"][-1]["content"] == "Teste"
            if chamada["model"] == "anthropic/claude-opus-5.5":
                assert "temperature" not in chamada
            else:
                assert chamada["temperature"] == 0.2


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
        assert "key" not in request.url.params
        assert request.headers["x-goog-api-key"] == "AIza-test"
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
            chamadas.append(("gemini", request.headers["x-goog-api-key"]))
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


@pytest.mark.asyncio
async def test_claude_garante_minimo_64000_tokens():
    capturado = {}

    def handler(request: httpx.Request) -> httpx.Response:
        capturado.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]})

    client = LlmClient(api_key="fixture", provider="openrouter", transport=httpx.MockTransport(handler))
    assert await client.generate(model="anthropic/claude-opus-5.5", prompt="oi", max_tokens=3600) == "ok"
    assert capturado["max_tokens"] == 64000
    assert "temperature" not in capturado


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["openrouter", "gemini"])
async def test_descarta_resposta_truncada_e_usa_texto_final(provider):
    chamadas = []

    def handler(request):
        chamadas.append(request.method)
        parcial = len(chamadas) == 1
        texto = "fragmento" if parcial else "texto final"
        if provider == "gemini":
            return httpx.Response(200, json={"candidates": [{
                "finishReason": "MAX_TOKENS" if parcial else "STOP",
                "content": {"parts": [{"thought": True, "text": "interno"}, {"text": texto}]},
            }]})
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "length" if parcial else "stop", "message": {"content": texto},
        }]})

    client = LlmClient(api_key="fixture", transport=httpx.MockTransport(handler), provider=provider)
    assert await client.generate(model="fixture", prompt="Teste") == "texto final"
    assert len(chamadas) == 2


@pytest.mark.asyncio
async def test_402_com_reducao_preserva_tentativa_do_modelo_alternativo():
    chamadas = []

    def handler(request):
        payload = json.loads(request.content)
        chamadas.append((payload["model"], payload.get("max_tokens")))
        if payload["model"] == "principal":
            return httpx.Response(402, text="can only afford 2200")
        return httpx.Response(200, json={"choices": [{"message": {"content": "Resultado"}}]})

    client = LlmClient(api_key="fixture", provider="openrouter", transport=httpx.MockTransport(handler))
    resultado = await client.generate(model="principal", prompt="Teste", max_tokens=2800,
                                      fallback_model="alternativo")
    assert resultado == "Resultado"
    assert chamadas == [("principal", 2800), ("principal", 1760), ("alternativo", 1760)]


@pytest.mark.asyncio
async def test_402_recorrente_nao_retorna_saida_vazia():
    chamadas = []

    def handler(request):
        chamadas.append(json.loads(request.content))
        return httpx.Response(402, text=f"can only afford {4000 // len(chamadas)}")

    client = LlmClient(api_key="fixture", provider="openrouter", transport=httpx.MockTransport(handler))
    with pytest.raises(RuntimeError, match="402"):
        await client.generate(model="principal", prompt="Teste")
    assert len(chamadas) == 3


@pytest.mark.asyncio
async def test_roteamento_hibrido_isola_destinos_e_credenciais(monkeypatch):
    from src.config import config

    monkeypatch.setattr(config, "llm_provider", "openrouter")
    monkeypatch.setattr(config, "openrouter_api_key", "fixture-router")
    monkeypatch.setattr(config, "gemini_base_url", "https://gemini.test/v1beta")
    monkeypatch.setattr(config, "gemini_api_key", "fixture-gemini")
    monkeypatch.setattr(config, "gemini_api_keys_raw", "")
    chamadas = []

    def handler(request):
        chamadas.append(request)
        if request.url.host == "gemini.test":
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "direto"}]}}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "roteador"}}]})

    transport = httpx.MockTransport(handler)
    client = LlmClient(transport=transport)
    assert await client.generate("gemini-teste", "a") == "direto"
    assert await client.generate("exemplo/modelo", "b") == "roteador"
    fixo = LlmClient(api_key="fixture-explicita", transport=transport)
    assert await fixo.generate("modelo", "c") == "roteador"
    direto, roteador, explicito = chamadas
    assert direto.headers["x-goog-api-key"] == "fixture-gemini"
    assert "authorization" not in direto.headers
    assert not any(r.url.query for r in chamadas)
    assert all(r.url.host == "openrouter.ai" and "x-goog-api-key" not in r.headers for r in (roteador, explicito))
    assert roteador.headers["authorization"] == "Bearer fixture-router"
    assert explicito.headers["authorization"] == "Bearer fixture-explicita"


@pytest.mark.asyncio
@pytest.mark.parametrize("modelo", ["openai/gpt-6.2-astra", "openai/gpt-6.3-astra"])
async def test_cache_explicito_nao_reaproveita_respostas_nem_grava_avulsas(modelo, monkeypatch):
    from src import web_jobs

    requests = []
    job = {"logs": [], "mode": "banca"}
    monkeypatch.setitem(web_jobs.JOBS_STORE, "teste-cache", job)

    def responder(request):
        requests.append(json.loads(request.content))
        i = len(requests)
        usage = dict(prompt_tokens=1385, total_tokens=1390, cost=0.00083,
                     prompt_tokens_details=dict(cached_tokens=1375 if i == 2 else 0,
                                                cache_write_tokens=1375 if i == 1 else 0))
        return httpx.Response(200, json={"usage": usage, "choices": [{"message": {"content": str(i)}}]})

    client = LlmClient(provider="openrouter", api_key="teste", transport=httpx.MockTransport(responder))
    prefix = "Evidência reservada. " * 300

    @web_jobs.registrar_consumo
    async def executar(job_id):
        for i, contexto in enumerate([prefix, prefix, prefix + "nova", None], 1):
            result = await client.generate(modelo, (contexto or "") + str(i), cache_prefix=contexto)
            assert result == str(i)

    await executar("teste-cache")
    primeiro, segundo, novo, avulso = requests
    assert all(r["prompt_cache_options"] == {"mode": "explicit"} for r in requests)
    assert primeiro["prompt_cache_key"] == segundo["prompt_cache_key"] != novo["prompt_cache_key"]
    assert "reservada" not in primeiro["prompt_cache_key"]
    assert segundo["messages"][-1]["content"] == [
        {"type": "text", "text": prefix, "prompt_cache_breakpoint": {"mode": "explicit"}},
        {"type": "text", "text": "2"},
    ]
    assert "prompt_cache_key" not in avulso and avulso["messages"][-1]["content"] == "4"
    assert job["llm_usage"][0]["cache_write_tokens"] == 1375
    assert job["llm_usage"][0]["cached_tokens"] == 0
    assert "cache lido: 1375/1385" in job["logs"][1] and "US$ 0.00083000" in job["logs"][1]
    assert "reservada" not in str(job) and primeiro["prompt_cache_key"] not in str(job)


@pytest.mark.asyncio
@pytest.mark.parametrize("prefixo", ["", " ", "diferente", "texto", 1])
async def test_cache_invalido_recusado_antes_do_envio(prefixo):
    client = LlmClient(api_key="teste", provider="openrouter",
                       transport=httpx.MockTransport(lambda request: pytest.fail("envio indevido")))
    with pytest.raises(ValueError, match="prefixo"):
        await client.generate("openai/gpt-6.3-astra", "texto", cache_prefix=prefixo)


@pytest.mark.asyncio
@pytest.mark.parametrize("usage", [None, [], {"prompt_tokens": 10, "cost": -1,
    "prompt_tokens_details": {"cached_tokens": 11, "cache_write_tokens": True}},
    {"prompt_tokens": 100, "prompt_tokens_details": "erro", "cost": "indisponível"}])
async def test_telemetria_ausente_ou_invalida_nao_simula_economia(usage):
    def responder(request):
        return httpx.Response(200, json={"usage": usage, "choices": [{"message": {"content": "ok"}}]})

    client = LlmClient(provider="openrouter", api_key="teste", transport=httpx.MockTransport(responder))
    assert await client.generate("openai/gpt-6.3-astra", "teste") == "ok"
    assert not {"cached_tokens", "cache_write_tokens", "cost_usd"} & client.last_usage.keys()


@pytest.mark.asyncio
async def test_cache_de_chamadas_concorrentes_mantem_custos_separados():
    import asyncio

    class Transporte(httpx.MockTransport):
        async def aclose(self):
            await asyncio.sleep(0)

    def responder(request):
        indice = int(json.loads(request.content)["messages"][-1]["content"])
        usage = dict(prompt_tokens=2000, total_tokens=2100, cost=indice / 100,
                     prompt_tokens_details={"cached_tokens": indice * 1000})
        return httpx.Response(200, json={"usage": usage, "choices": [{"message": {"content": "ok"}}]})

    client = LlmClient(api_key="teste", provider="openrouter", transport=Transporte(responder))
    reports = []
    token = usage_reporter.set(reports.append)
    try:
        await asyncio.gather(*(client.generate("openai/gpt-6.3-astra", str(i)) for i in (1, 2)))
    finally:
        usage_reporter.reset(token)
    assert sorted((r["cost_usd"], r["cached_tokens"]) for r in reports) == [(0.01, 1000), (0.02, 2000)]
