import json
import socket
import threading
import time

import pytest
import uvicorn

from src.config import config
from src.llm import LlmClient
from src.web import app


@pytest.mark.e2e
def test_author_checks_passage_revises_restores_and_exports(tmp_path, monkeypatch):
    browser_api = pytest.importorskip("playwright.sync_api")
    pdf = pytest.importorskip("pymupdf")
    monkeypatch.setattr(config, "jobs_db_path", tmp_path / "work.db")
    monkeypatch.setattr(config, "output_dir", tmp_path)
    monkeypatch.setattr(config, "openrouter_api_key", "test")
    monkeypatch.setattr(config, "llm_provider", "openrouter")
    (tmp_path / "artigo.md").write_text("# Artigo\n## Método\nAnálise original.", encoding="utf-8")
    path = tmp_path / "fonte.pdf"
    with pdf.open() as document:
        document.new_page().insert_text((50, 50), "Vinte registros foram avaliados.")
        document.save(path)

    async def respond(self, prompt, **kwargs):
        return json.dumps({"items":[{**json.loads(prompt)["passagens"][0],"label":"Método",
                                     "text":"A análise abrange vinte registros."}], "pending":"Conferir o universo."})

    monkeypatch.setattr(LlmClient, "generate", respond)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1",port=port,log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        end = time.monotonic() + 5
        while not server.started and time.monotonic() < end:
            time.sleep(.05)
        with browser_api.sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{port}/oficina")
            page.get_by_label("Tema do trabalho").fill("Revisão documental")
            page.get_by_label("Fontes em PDF").set_input_files(path)
            page.locator("#history").select_option("artigo.md")
            page.get_by_text("Iniciar com estes documentos").click()
            page.get_by_text("Comparar fontes", exact=True).click()
            page.locator("#matrix-content button").click()
            assert page.locator("#passage mark").text_content() == "Vinte registros foram avaliados."
            page.get_by_label("Orientação para esta seção").fill("Explicite a amostra")
            page.get_by_text("Gerar nova versão desta seção").click()
            browser_api.expect(page.locator("#new-body")).to_have_text("A análise abrange vinte registros.")
            assert page.locator("#old-body").text_content() == "Análise original."
            page.get_by_text("Restaurar a versão selecionada").click()
            browser_api.expect(page.locator("#new-body")).to_have_text("Análise original.")
            with page.expect_download() as download:
                page.get_by_text("Aprovar e baixar manuscrito em Markdown").click()
            assert "Análise original." in download.value.path().read_text(encoding="utf-8")
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)
