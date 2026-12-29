import asyncio

import httpx
import pytest
from fastapi import HTTPException

from src import model_selection, web, web_jobs
from src.config import config, model_for
from src.llm import LlmClient

ASTRA = "openai/gpt-6.2-astra"
NEON = "google/gemini-4-neon"


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "jobs_db_path", tmp_path / "jobs.db")
    monkeypatch.setattr(config, "llm_provider", "openrouter")
    options = {key: {"name": key, "quality": model_selection.QUALITIES[key]} for key in (ASTRA, NEON)}

    async def available():
        return options

    monkeypatch.setattr(model_selection, "available_models", available)
    return options


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=web.app), base_url="http://local")


@pytest.mark.asyncio
async def test_save_and_effective_model_in_concurrent_jobs(catalog, monkeypatch):
    started, resume = asyncio.Event(), asyncio.Event()
    used = []
    monkeypatch.setattr(web, "criar_job", lambda **kwargs: "job")

    async def generate(job_id, req):
        used.append(model_for("writer"))
        started.set()
        await resume.wait()
        used.append(web_jobs.criar_estado_inicial_gates()["GATE_4_REDACAO_SECCIONAL"]["modelo"])

    monkeypatch.setattr(web, "executar_job_geracao", generate)
    async with client() as api:
        assert (await api.put("/api/config/models", json={"models": {"writer": ASTRA}})).is_success
        task = asyncio.create_task(api.post("/api/generate", json={"titulo": "Pesquisa", "tema": "Educação"}))
        try:
            await asyncio.wait_for(started.wait(), 5)
            assert (await api.put("/api/config/models", json={"models": {"writer": NEON}})).is_success
        finally:
            resume.set()
            assert (await task).is_success
        assert (await api.post("/api/generate", json={"titulo": "Pesquisa", "tema": "Educação"})).is_success
    assert used == [ASTRA, ASTRA, NEON, NEON]


@pytest.mark.asyncio
async def test_validate_changes_and_keep_previous_preferences(catalog, monkeypatch):
    async with client() as api:
        path = "/api/config/models"
        assert (await api.put(path, json={"models": {"research_advisor": NEON}})).is_success
        del catalog[ASTRA]
        for changes, expected in [({}, 422), ({"wrong": NEON}, 422), ({"writer": "unknown"}, 422),
                                  ({"research_advisor": ASTRA, "writer": NEON}, 409)]:
            assert (await api.put(path, json={"models": changes})).status_code == expected
        monkeypatch.setattr(config, "llm_provider", "gemini")
        assert (await api.put(path, json={"models": {"writer": NEON}})).status_code == 409
        data = (await api.get(path)).json()
        assert data["current"]["research_advisor"] == NEON and data["current"]["writer"] == config.model_writer
        assert data["options"] == catalog
        monkeypatch.setattr(config, "openrouter_api_key", "test")

        async def respond(self, model, **kwargs):
            assert self.provider == "openrouter" and model == NEON
            return '{"mensagem":"Que questão pretende investigar?", "proposta":null}'

        monkeypatch.setattr(LlmClient, "generate", respond)
        response = await api.post("/api/research-advisor", json={
            "pergunta": "Tenho uma ideia.", "idioma": "pt", "tipo_documento": "ARTIGO_CIENTIFICO"})
        assert response.is_success


@pytest.mark.asyncio
async def test_catalog_filters_and_handles_provider_failure(monkeypatch):
    real_client = httpx.AsyncClient
    entries = [{"id": key, "name": key, "architecture": {"output_modalities": modalities}}
               for key, modalities in [(ASTRA, ["text"]), (NEON, ["image"]), ("other", ["text"])]]
    response = httpx.Response(200, json={"data": entries})
    monkeypatch.setattr(model_selection.httpx, "AsyncClient", lambda **kwargs: real_client(
        transport=httpx.MockTransport(lambda req: response), **kwargs))
    assert set(await model_selection.available_models()) == {ASTRA}
    response = httpx.Response(503)
    with pytest.raises(HTTPException) as failure:
        await model_selection.available_models()
    assert failure.value.status_code == 503



@pytest.mark.asyncio
async def test_model_profiles_applied_per_request_in_generate_and_improve(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "jobs_db_path", tmp_path / "jobs.db")
    monkeypatch.setattr(config, "drafts_dir", tmp_path / "drafts")
    monkeypatch.setattr(web, "criar_job", lambda **kwargs: "job-perfil")
    captured = []

    async def fake_gen(job_id, req):
        captured.append(("gen", model_for("writer"), model_for("defense"), model_for("supervisor")))

    async def fake_imp(job_id, *args, **kwargs):
        captured.append(("imp", model_for("writer"), model_for("defense"), model_for("supervisor")))

    monkeypatch.setattr(web, "executar_job_geracao", fake_gen)
    monkeypatch.setattr(web, "executar_job_melhoria", fake_imp)
    async with client() as api:
        r1 = await api.post("/api/generate", json={"titulo": "Pesquisa X", "tema": "Direito Digital", "perfil_modelos": "maximo"})
        assert r1.is_success
        r2 = await api.post(
            "/api/improve",
            data={"texto_colado": "Texto suficientemente longo para passar na validação mínima do endpoint.", "perfil_modelos": "economico"},
        )
        assert r2.is_success
        r3 = await api.post("/api/generate", json={"titulo": "Pesquisa X", "tema": "Direito Digital", "perfil_modelos": "equilibrado"})
        assert r3.is_success
    assert captured[2] == ("gen", "anthropic/claude-opus-5.5", "openai/gpt-6.3-astra", "deepseek/deepseek-v4-pro")
    assert model_selection.MODEL_PROFILES["equilibrado"]["counter_review"] == "google/gemini-3.5-flash"
    assert model_selection.MODEL_PROFILES["equilibrado"]["arbiter"] == "deepseek/deepseek-v4-pro"
    assert "openai/gpt-6.3-astra" in model_selection.QUALITIES
    assert captured[0] == ("gen", "anthropic/claude-fable-5.2", "openai/gpt-5.4", "anthropic/claude-opus-5.5")
    assert captured[1] == ("imp", "deepseek/deepseek-v4-pro", "openai/gpt-5-mini", "deepseek/deepseek-v4-pro")


@pytest.mark.asyncio
async def test_banca_opcional_salva_em_conjunto_e_valida_a_selecao_final(catalog, monkeypatch):
    claude = "anthropic/claude-opus-5.5"
    catalog[claude] = {"name": claude, "quality": "Teste"}
    path = "/api/config/models"
    monkeypatch.setattr(config, "model_counter_review", "")
    monkeypatch.setattr(config, "model_arbiter", "")
    monkeypatch.setattr(config, "model_defense", ASTRA)
    async with client() as api:
        dados = (await api.get(path)).json()
        assert dados["roles"]["counter_review"] == "Contraparecerista"
        assert dados["current"]["arbiter"] == dados["current"]["counter_review"] == ""
        response = await api.put(path, json={"models": {"counter_review": claude}})
        assert response.status_code == 422
        par = {"counter_review": claude, "arbiter": NEON}
        assert (await api.put(path, json={"models": par})).is_success
        assert (await api.put(path, json={"models": par})).is_success
        for mudanca in [{"defense": NEON, "writer": NEON}, {"arbiter": claude}, {"arbiter": ""}]:
            assert (await api.put(path, json={"models": mudanca})).status_code == 422
        ativos = (await api.get(path)).json()["current"]
        assert ativos["defense"] == ASTRA and ativos["writer"] != NEON
        assert all(ativos[k] == v for k, v in par.items())
        monkeypatch.setattr(config, "model_counter_review", claude)
        monkeypatch.setattr(config, "model_arbiter", NEON)
        desativar = {"counter_review": "", "arbiter": ""}
        assert (await api.put(path, json={"models": desativar})).is_success
        atual = (await api.get(path)).json()["current"]
        assert all(atual[k] == "" for k in desativar)
        assert (await api.put(path, json={"models": {"writer": ""}})).status_code == 422


@pytest.mark.asyncio
async def test_alteracoes_concorrentes_nao_persistem_duas_funcoes_com_mesmo_desenvolvedor(catalog):
    terceira = "anthropic/claude-haiku-4.5"
    quarta = "deepseek/deepseek-v4-pro"
    catalog.update({nome: {"name": nome, "quality": "teste"} for nome in (terceira, quarta)})
    path = "/api/config/models"
    async with client() as api:
        inicial = {"defense": ASTRA, "counter_review": terceira, "arbiter": NEON}
        assert (await api.put(path, json={"models": inicial})).is_success
        respostas = await asyncio.gather(*(
            api.put(path, json={"models": {papel: quarta}}) for papel in ("counter_review", "arbiter")))
        assert sorted(r.status_code for r in respostas) == [200, 422]
        atual = (await api.get(path)).json()["current"]
        assert len({atual[k].split("/")[0] for k in inicial}) == 3
