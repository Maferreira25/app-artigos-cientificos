import json
import socket
import threading
import time

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect, sync_playwright
from uvicorn import Config, Server

from src.web import app


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.mark.e2e
def test_batch_panel_submits_and_renders_aggregated_progress():
    port = _free_port()
    server = Server(Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="on"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started

    batch_id = "batch-e2e"

    try:
        with sync_playwright() as playwright_context:
            browser = playwright_context.chromium.launch(headless=True)
            page = browser.new_page()
            settings = {"writer": "modelo-anterior"}

            def mock_api(route):
                url = route.request.url
                if url.endswith("/api/config"):
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"corpus_count": 0}))
                elif url.endswith("/api/config/models"):
                    if route.request.method == "PUT":
                        assert route.request.post_data_json == {"models": {"writer": "modelo-teste"}}
                        settings.update(route.request.post_data_json["models"])
                        route.fulfill(json={"saved": settings})
                    else:
                        route.fulfill(json={"roles": {"writer": "Redação"}, "current": settings,
                                            "provider": "openrouter", "options": {"modelo-teste": {
                                                "name": "Modelo de teste", "quality": "Revisão de documentos."}}})
                elif url.endswith("/api/history"):
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": []}))
                elif url.endswith("/api/generate/batch"):
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({
                        "batch_id": batch_id,
                        "job_ids": ["job-e2e-1", "job-e2e-2"],
                        "status": "QUEUED",
                    }))
                elif f"/api/batches/{batch_id}" in url:
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({
                        "batch_id": batch_id,
                        "status": "COMPLETED",
                        "total": 2,
                        "completed": 2,
                        "failed": 0,
                        "running": 0,
                        "progress_percent": 100.0,
                        "jobs": [
                            {"job_id": "job-e2e-1", "titulo": "Primeiro artigo", "status": "COMPLETED"},
                            {"job_id": "job-e2e-2", "titulo": "Segundo projeto", "status": "COMPLETED"},
                        ],
                    }))
                else:
                    route.continue_()

            page.route("**/api/**", mock_api)
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            assert page.evaluate("typeof handleBatchSubmit") == "function"
            advisor = page.get_by_role("dialog", name="Orientação de pesquisa")
            advisor_button = page.get_by_role("button", name="Peça ajuda a IA")
            original = page.locator("#gen-titulo").input_value()
            proposal = {"titulo": "Título sugerido", "tema": "Questão de pesquisa", "recorte": "Fontes e limites"}
            replies = [
                (502, {"detail": "Tente novamente."}),
                (200, {"mensagem": "Que fontes você tem?", "proposta": None}),
                (200, {"mensagem": "Confira a proposta.", "proposta": proposal}),
            ]

            def advise(route):
                body = route.request.post_data_json
                assert len(body["historico"]) == int(len(replies) == 1)
                status, reply = replies.pop(0)
                route.fulfill(status=status, json=reply)

            page.route("**/api/research-advisor", advise)
            advisor_button.click()
            expect(advisor.get_by_role("term").filter(has_text="Recorte epistemológico")).to_be_visible()
            question = advisor.get_by_label("Sua mensagem")
            question.fill("Quero estudar decisões judiciais.")
            advisor.get_by_text("Enviar", exact=True).click()
            expect(advisor.get_by_role("status")).to_have_text("Tente novamente.")
            expect(question).to_have_value("Quero estudar decisões judiciais.")
            advisor.get_by_text("Enviar", exact=True).click()
            expect(advisor.get_by_role("log")).to_contain_text("Que fontes você tem?")
            page.keyboard.press("Escape")
            advisor_button.click()
            expect(advisor.get_by_role("log")).to_contain_text("Que fontes você tem?")
            question.fill("Tenho decisões do STJ. Pode elaborar a proposta.")
            advisor.get_by_text("Enviar", exact=True).click()
            expect(advisor.get_by_text(proposal["titulo"], exact=True)).to_be_visible()
            expect(page.locator("#gen-titulo")).to_have_value(original)
            advisor.get_by_role("button", name="Aplicar os três campos").click()
            expect(advisor).to_be_hidden()
            for field, value in proposal.items():
                expect(page.locator("#gen-" + field)).to_have_value(value)
            page.locator("#side-btn-monitor").click()
            expect(page.locator("#quality-modal")).to_have_class("modal-backdrop open")
            expect(page.locator("#quality-modal-gates .modal-gate-row")).to_have_count(6)
            page.locator("#quality-modal").get_by_role("button", name="Fechar").click()
            page.locator("#side-btn-settings").click()
            expect(page.locator("#settings-modal")).to_have_class("modal-backdrop open")
            settings_dialog = page.locator("#settings-modal")
            writer = settings_dialog.get_by_label("Redação", exact=True)
            expect(writer).to_have_value("modelo-anterior")
            writer.select_option("modelo-teste")
            expect(settings_dialog.get_by_text("Revisão de documentos.")).to_be_visible()
            settings_dialog.get_by_role("button", name="Salvar modelos").click()
            expect(settings_dialog.get_by_role("status")).to_contain_text("Modelos salvos")
            settings_dialog.get_by_role("button", name="Fechar").click()
            page.locator("#side-btn-settings").click()
            expect(writer).to_have_value("modelo-teste")
            settings_dialog.get_by_role("button", name="Fechar").click()
            page.locator("#side-btn-help").click()
            expect(page.locator("#help-heading")).to_be_visible()
            expect(page.locator("#main-workbench-grid")).to_be_hidden()
            page.locator("#tab-btn-new").click()
            expect(page.locator("#main-workbench-grid")).to_be_visible()
            accessibility = page.evaluate("""
                () => {
                  const visible = (element) => !!(element.offsetWidth || element.offsetHeight || element.getClientRects().length);
                  const name = (element) => {
                    const labelledBy = element.getAttribute('aria-labelledby');
                    if (labelledBy && document.getElementById(labelledBy)) return document.getElementById(labelledBy).textContent.trim();
                    if (element.getAttribute('aria-label')) return element.getAttribute('aria-label').trim();
                    if (element.getAttribute('title')) return element.getAttribute('title').trim();
                    if (element.labels && element.labels.length) return Array.from(element.labels).map(label => label.textContent).join(' ').trim();
                    return (element.innerText || element.getAttribute('alt') || '').trim();
                  };
                  const interactive = Array.from(document.querySelectorAll('button, a[href], input:not([type="hidden"]), select, textarea'))
                    .filter(visible)
                    .filter(element => !name(element))
                    .map(element => `${element.tagName.toLowerCase()}#${element.id || ''}`);
                  return {lang: document.documentElement.lang, interactive};
                }
            """)
            assert accessibility["lang"] == "pt-BR"
            assert accessibility["interactive"] == []
            page.locator("#tab-btn-history").click()
            assert page.locator("#batch-panel").is_visible()
            assert page.locator("[data-batch-item]").count() == 2

            page.locator(".batch-title").nth(0).fill("Primeiro artigo")
            page.locator(".batch-topic").nth(0).fill("Tema do primeiro artigo")
            page.locator(".batch-title").nth(1).fill("Segundo projeto")
            page.locator(".batch-topic").nth(1).fill("Tema do segundo projeto")
            page.locator(".batch-type").nth(1).select_option("PROJETO_TESE")
            assert page.locator("#batch-form").evaluate("form => form.checkValidity()")
            page.locator("#btn-submit-batch").click()

            expect(page.locator("#batch-status")).to_have_text("Concluído", timeout=5000)
            expect(page.locator("#batch-progress-label")).to_contain_text("2 concluídos", timeout=5000)
            expect(page.locator("#batch-progress-value")).to_have_text("100.0%", timeout=5000)
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
