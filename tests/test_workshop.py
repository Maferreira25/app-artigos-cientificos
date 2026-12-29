import json
import os

import pymupdf
import pytest
from fastapi.testclient import TestClient

from src.config import config
from src.llm import LlmClient
from src.web import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "jobs_db_path", tmp_path / "test.db")
    return TestClient(app)


def create(client, paragraphs=None):
    with pymupdf.open() as pdf:
        for paragraph in paragraphs or ("Foram avaliados 20 estudos.", "Houve divergencia entre as fontes."):
            pdf.new_page().insert_textbox((50, 50, 540, 780), paragraph)
        content = pdf.tobytes()
    result = client.post("/api/oficina", data={"titulo": "Revisão"}, files=[
        ("arquivos", ("fonte.pdf", content)), ("arquivos", ("duplicado.pdf", content))])
    assert result.status_code == 200, result.text
    return "/api/oficina/" + result.json()["id"]


def test_pdf_pages_deduplication_authorization_and_bad_upload(client):
    path = create(client)
    sources = client.get(path).json()["sources"]
    assert len(sources) == 1 and "20 estudos" in sources[0]["pages"][0]
    pdf = path + "/pdf/" + sources[0]["id"]
    assert client.get(pdf).content.startswith(b"%PDF")
    assert TestClient(app).get(pdf).status_code == 404
    assert client.post("/api/oficina", data={"titulo":"X"}, files={"arquivos":("bad.pdf", b"bad")}).status_code == 422


def test_matrix_verifies_evidence_and_preserves_result(client, monkeypatch):
    path = create(client)
    monkeypatch.setattr(config, "llm_provider", "openrouter")
    monkeypatch.setattr(config, "openrouter_api_key", "test")
    content = {"evidence_id": "E999"}
    calls = []

    async def respond(self, prompt, **kwargs):
        passages = json.loads(prompt)["passagens"]
        calls.append(len(passages))
        return json.dumps({"items": [{**passages[0], **content, "label": "Amostra", "text": "20 estudos."}], "pending": ""})

    monkeypatch.setattr(LlmClient, "generate", respond)
    assert client.post(path + "/matriz").status_code == 502
    content["evidence_id"] = "E1"
    result = client.post(path + "/matriz")
    assert result.status_code == 200 and result.json()["items"][0]["page"] == 1
    assert client.post(path + "/matriz").json() == result.json()
    assert len(calls) == 2


def test_section_revision_conflict_restore_and_neighbor_isolation(client, monkeypatch):
    path = create(client)
    a, b = [client.post(path + "/secoes", json={"title": name, "body": name + " original"}).json()["id"]
            for name in ("Método", "Resultados")]
    monkeypatch.setattr(config, "llm_provider", "openrouter")
    monkeypatch.setattr(config, "openrouter_api_key", "test")

    async def respond(self, prompt, **kwargs):
        data = json.loads(prompt)
        assert "Resultados original" in data["contexto_do_autor"]
        return json.dumps({"items": [{**data["passagens"][0], "label":"Amostra", "text":"Análise da amostra."}],
                           "pending":"Verificar os critérios de inclusão."})

    monkeypatch.setattr(LlmClient, "generate", respond)
    url = path + "/secoes/" + a
    req = {"version": 1, "instruction": "Detalhe a amostra"}
    assert client.post(url + "/revisar", json=req).json()["version"] == 2
    assert client.post(url + "/revisar", json=req).status_code == 409
    assert client.post(url + "/restaurar", json={"version":2, "target":10}).status_code == 404
    assert client.post(url + "/restaurar", json={"version":2, "target":1}).json()["version"] == 3
    sections = {s["id"]: s["versions"] for s in client.get(path).json()["sections"]}
    assert [v["body"] for v in sections[a]] == ["Método original", "Análise da amostra.", "Método original"]
    assert len(sections[b]) == 1 and sections[b][0]["body"] == "Resultados original"


def test_planning_method_review_and_usage(client, monkeypatch):
    path = create(client)
    monkeypatch.setattr(config, "llm_provider", "openrouter")
    monkeypatch.setattr(config, "openrouter_api_key", "test")
    calls = []

    async def respond(self, prompt, model, **kwargs):
        passage = json.loads(prompt)["passagens"][0]
        calls.append(model)
        self.last_usage = {"model":"modelo-executado", "tokens":450}
        return json.dumps({"items":[{**passage,"label":"Método","text":"Examinar os critérios de seleção."}],
                           "pending":"Faltam critérios de exclusão."})
    monkeypatch.setattr(LlmClient, "generate", respond)
    assert client.post(path + "/avaliar").status_code == 422
    suggestion = client.post(path + "/plano").json()
    assert suggestion["model"] == "modelo-executado" and suggestion["tokens"] == 450
    assert client.get(path).json()["sections"] == []
    titles = {"titles":["Análise", "Conclusões"]}
    for _ in range(2):
        assert client.post(path + "/plano/aprovar", json=titles).is_success
    assert len(client.get(path).json()["sections"]) == 2
    assert client.post(path + "/plano/aprovar", json={"titles":["Outro plano"]}).status_code == 409
    client.post(path + "/secoes", json={"title":"Resumo", "body":"Examinamos 20 estudos."})
    assert client.post(path + "/avaliar").json()["items"]
    assert client.post(path + "/avaliar").json()["tokens"] == 450
    assert calls == [config.model_supervisor, config.model_defense]


@pytest.mark.integration
def test_live_workshop_matrix(client):
    if os.getenv("RUN_REAL_WORKSHOP_INTEGRATION") != "1":
        pytest.skip("Defina RUN_REAL_WORKSHOP_INTEGRATION=1 para analisar um PDF sintético com o modelo configurado.")
    path = create(client, ["Estudo documental de bibliotecas escolares. Objetivo: comparar o acesso ao acervo. "
                           "Amostra: vinte escolas municipais. Metodo: contagem dos emprestimos durante maio. "
                           "Resultado: doze escolas ofereceram emprestimo domiciliar. "
                           "Limitacao: as escolas foram selecionadas por conveniencia."])
    response = client.post(path + "/matriz")
    assert response.is_success, response.text
    result = response.json()
    assert result["items"] and result["model"] and result["seconds"] > 0, result["pending"]
    pages = client.get(path).json()["sources"][0]["pages"]
    assert all(item["quote"] in pages[item["page"]-1] for item in result["items"])
