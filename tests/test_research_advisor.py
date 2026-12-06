import json

import httpx
import pytest

from src.config import config
from src.llm import LlmClient
from src.web import app


@pytest.fixture(autouse=True)
def isolate_model_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "jobs_db_path", tmp_path / "jobs.db")


async def consult(question, history=()):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
        return await client.post("/api/research-advisor", json={
            "pergunta": question, "historico": list(history), "idioma": "es",
            "tipo_documento": "PROJETO_TESE",
        })


@pytest.mark.asyncio
async def test_interview_then_proposal(monkeypatch):
    monkeypatch.setattr(config, "openrouter_api_key", "test")
    proposal = {"titulo": "Decisiones sobre tutela", "tema": "¿Cómo se justifica la tutela?",
                "recorte": "Comparar las razones dadas en decisiones de un tribunal."}

    async def generate(self, model, prompt, **kwargs):
        assert self.provider == "openrouter" and model == config.model_research_advisor
        data = json.loads(prompt)
        assert data["idioma"] == "es" and data["tipo_documento"] == "PROJETO_TESE"
        if data["historico"]:
            assert data["historico"][0]["orientador"]["mensagem"] == "Quais decisões você pode ler?"
            return json.dumps({"mensagem": "Podemos comparar as justificativas.", "proposta": proposal})
        return json.dumps({"mensagem": "Quais decisões você pode ler?", "proposta": None})

    monkeypatch.setattr(LlmClient, "generate", generate)
    first = await consult("Quero pesquisar tutela.")
    assert first.status_code == 200 and first.json()["proposta"] is None
    final = await consult("Tenho decisões de um tribunal. Pode sintetizar.",
                          [{"aluno": "Quero pesquisar tutela.", "orientador": first.json()}])
    assert final.status_code == 200 and final.json()["proposta"] == proposal


@pytest.mark.asyncio
async def test_invalid_input_and_provider_errors(monkeypatch):
    assert (await consult("   ")).status_code == 422
    assert (await consult("a" * 3001)).status_code == 422
    monkeypatch.setattr(config, "openrouter_api_key", "")
    assert (await consult("Uma ideia")).status_code == 503
    monkeypatch.setattr(config, "openrouter_api_key", "test")

    async def incomplete(self, **kwargs):
        return '{"mensagem":"Proposta","proposta":{"titulo":"Teste"}}'

    monkeypatch.setattr(LlmClient, "generate", incomplete)
    assert (await consult("Uma ideia")).status_code == 502
