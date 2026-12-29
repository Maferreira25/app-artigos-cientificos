from pathlib import Path

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from src.agents.sectional_writer_agent import SectionalWriterAgent
from src.config import config
from src.exporter import AcademicExporter
from src.importer import AcademicPaperImporter
from src.schemas import DocumentoAcademicoState, TipoDocumentoEnum
from src.web import _resolver_caminho_seguro_output, app, obter_job


def test_exporter_pdf_latex_e_importer_pdf_docx(tmp_path):
    """Testa compilação real PDF (Pandoc+LaTeX), DOCX e a reimportação de ambos pelo AcademicPaperImporter."""
    exporter = AcademicExporter(output_dir=str(tmp_path))
    md_file = tmp_path / "Artigo_Teste_ABNT.md"
    md_file.write_text(
        "# A Eficácia Vinculante dos Precedentes Judiciais\n\n"
        "**Data de Homologação:** 11/11/2026\n\n"
        "## 1. Introdução\n\n"
        "A jurisdição constitucional contemporânea exige observância estrita à segurança jurídica e à isonomia.\n\n"
        "> Citação longa com recuo de 4cm segundo as diretrizes da ABNT NBR 10520, preservando acentuação gráfica: ç, ã, õ, é, ê, á, í, ó, ú.\n\n"
        "- Item de lista com **negrito** e *itálico*\n"
        "---\n"
        "## Referências Bibliográficas\n\n"
        "- BRASIL. Supremo Tribunal Federal. Tema 987. Brasília, DF, 2024.\n",
        encoding="utf-8",
    )

    pdf_path = exporter.compilar_pdf(md_file)
    assert pdf_path is not None
    pdf_path = Path(pdf_path)
    assert pdf_path.exists()
    content_bytes = pdf_path.read_bytes()
    assert content_bytes.startswith(b"%PDF-1.")
    assert b"%%EOF" in content_bytes
    assert len(content_bytes) > 500

    docx_path = exporter.compilar_docx(md_file)
    assert docx_path is not None
    assert Path(docx_path).exists()

    # Testa a extração de PDF e DOCX pelo AcademicPaperImporter
    importer = AcademicPaperImporter()
    extracted_pdf = importer.carregar_arquivo(pdf_path)
    assert "Precedentes" in extracted_pdf or "Introdução" in extracted_pdf

    extracted_docx = importer.carregar_arquivo(docx_path)
    assert "Precedentes" in extracted_docx and "Introdução" in extracted_docx


def test_exporter_pdf_fallback_nativo_direto(tmp_path, monkeypatch):
    """Garante que o gerador PDF ABNT nativo funciona como fallback mesmo quando Pandoc/LaTeX estão ausentes."""
    monkeypatch.setattr("shutil.which", lambda *args, **kwargs: None)
    exporter = AcademicExporter(output_dir=tmp_path)
    md_file = tmp_path / "Fallback_Nativo.md"
    md_file.write_text(
        "# Título Principal em Caixa Alta\n\n"
        "## Subseção Secundária\n\n"
        "### Subseção Terciária\n\n"
        "> Bloco de citação longa com acentuação: ç, ã, õ, é, ú — e caracteres especiais (parênteses) e \\barra\\.\n\n"
        "**Parágrafo em destaque negrito** com texto complementar.\n\n"
        "Parágrafo regular de desenvolvimento.\n",
        encoding="utf-8",
    )

    pdf_path = exporter.compilar_pdf(md_file)
    assert pdf_path is not None
    assert pdf_path.exists()
    raw = pdf_path.read_bytes()
    assert raw.startswith(b"%PDF-1.4")
    assert b"/BaseFont /Times-Roman" in raw
    assert b"%%EOF" in raw


@pytest.mark.asyncio
async def test_web_index_and_config():
    """Testa se a interface HTML principal (Impeccable UI, zero serif) e o endpoint de configuração carregam corretamente."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res_index = await client.get("/")
        assert res_index.status_code == 200
        html = res_index.text
        assert "Stricto" in html
        assert "Gerar Novo Paper" in html
        assert "Revisar & Elevar Paper Existente" in html
        assert "escapeHtml" in html
        assert "batch-panel" in html
        assert "/api/generate/batch" in html
        assert "startBatchPolling" in html
        assert "resumeBatchJob" in html
        assert "PROJETO_TESE" in html
        assert "gen-figure" in html
        assert "Baixar Diagrama SVG" in html
        assert "Outfit" in html
        assert "IBM Plex Mono" in html
        assert "/static/logo_emblem.png" in html
        assert "Cormorant Garamond" not in html

        res_logo = await client.get("/static/logo_emblem.png")
        assert res_logo.status_code == 200
        assert res_logo.headers["content-type"].startswith("image/png")
        assert "align-items: stretch;" in html
        assert "min-height: 9.5rem;" in html
        assert 'role="dialog"' in html
        assert 'aria-modal="true"' in html

        res_cfg = await client.get("/api/config")
        assert res_cfg.status_code == 200
        data = res_cfg.json()
        assert "models" in data
        assert "mcp_url" in data
        assert "corpus_count" in data
        assert len(data["gates"]) == 6


@pytest.mark.asyncio
async def test_web_history_preview_and_on_demand_pdf(tmp_path, monkeypatch):
    """Testa a listagem do acervo, visualização de Markdown, compilação PDF sob demanda e proteção contra Path Traversal."""
    monkeypatch.setattr(config, "output_dir", tmp_path)
    sample_md = tmp_path / "Paper_Doutorado_Teste.md"
    sample_md.write_text("# Tese de Doutorado em Direito Constitucional\n\nConteúdo acadêmico rigoroso.", encoding="utf-8")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Histórico lista o arquivo
        res_hist = await client.get("/api/history")
        assert res_hist.status_code == 200
        items = res_hist.json()["items"]
        assert len(items) == 1
        assert items[0]["id"] == "Paper_Doutorado_Teste"
        assert items[0]["files"]["pdf"] == "Paper_Doutorado_Teste.pdf"

        # 2. Preview retorna o texto Markdown
        res_prev = await client.get("/api/preview/Paper_Doutorado_Teste.md")
        assert res_prev.status_code == 200
        assert "Tese de Doutorado em Direito Constitucional" in res_prev.json()["content"]

        # 3. Download do PDF gera automaticamente o arquivo PDF sob demanda a partir do .md
        res_pdf = await client.get("/api/download/Paper_Doutorado_Teste.pdf")
        assert res_pdf.status_code == 200
        assert res_pdf.content.startswith(b"%PDF-1.")
        assert (tmp_path / "Paper_Doutorado_Teste.pdf").exists()

        # 4. Proteção contra Path Traversal / extensão inválida / arquivo inexistente
        res_bad = await client.get("/api/download/secret.env")
        assert res_bad.status_code == 400

        res_not_found = await client.get("/api/download/Nao_Existe.pdf")
        assert res_not_found.status_code == 404

        with pytest.raises(HTTPException) as exc_info:
            _resolver_caminho_seguro_output("..")
        assert exc_info.value.status_code == 400

@pytest.mark.asyncio
async def test_web_job_steps_endpoint_returns_404_for_unknown_job():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/jobs/nao-existe/steps")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_web_generate_batch_creates_independent_traceable_jobs(monkeypatch):
    async def noop_executor(*_args, **_kwargs):
        return None

    monkeypatch.setattr("src.web.executar_job_geracao", noop_executor)
    payload = {
        "items": [
            {"titulo": "Titulo do primeiro artigo", "tema": "Tema do primeiro artigo", "gerar_pdf": False, "gerar_docx": False},
            {"titulo": "Titulo do segundo artigo", "tema": "Tema do segundo artigo", "gerar_pdf": False, "gerar_docx": False},
        ]
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/generate/batch", json=payload)
        batch_status = await client.get(f"/api/batches/{response.json().get('batch_id', '')}")
        invalid_empty = await client.post("/api/generate/batch", json={"items": []})
        invalid_large = await client.post("/api/generate/batch", json={"items": payload["items"] * 6})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "QUEUED"
    assert len(body["job_ids"]) == 2
    assert body["batch_id"]
    assert body["parent_job_id"]
    assert batch_status.status_code == 200
    assert batch_status.json()["total"] == 2
    assert batch_status.json()["status"] == "RUNNING"
    assert batch_status.json()["parent_job_id"] == body["parent_job_id"]
    parent_job = obter_job(body["parent_job_id"])
    assert parent_job["mode"] == "BATCH"
    assert parent_job["batch_size"] == 2
    for index, job_id in enumerate(body["job_ids"]):
        job = obter_job(job_id)
        assert job["batch_id"] == body["batch_id"]
        assert job["batch_index"] == index
        assert job["batch_size"] == 2
    assert invalid_empty.status_code == 422
    assert invalid_large.status_code == 422


@pytest.mark.asyncio
async def test_web_improve_validation_and_negative_cases():
    """Verifica validações negativas de upload, arquivo vazio, extensão inválida e job inexistente."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Sem arquivo nem texto
        res = await client.post("/api/improve", data={"threshold": "85.0"})
        assert res.status_code == 400
        assert "Envie um arquivo" in res.json()["detail"]

        # Extensão inválida (.exe)
        res_ext = await client.post(
            "/api/improve",
            data={"threshold": "85.0"},
            files={"arquivo": ("malware.exe", b"MZ...", "application/octet-stream")},
        )
        assert res_ext.status_code == 400
        assert "não suportada" in res_ext.json()["detail"]

        # Arquivo vazio
        res_empty = await client.post(
            "/api/improve",
            data={"threshold": "85.0"},
            files={"arquivo": ("vazio.md", b"", "text/markdown")},
        )
        assert res_empty.status_code == 400
        assert "vazio" in res_empty.json()["detail"]

        # Job inexistente
        res_job = await client.get("/api/jobs/job-id-inexistente")
        assert res_job.status_code == 404


@pytest.mark.asyncio
async def test_tipo_documento_artigo_vs_projeto_tese(tmp_path, monkeypatch):
    """Garante que o seletor Artigo Científico vs Projeto de Tese orienta a estrutura de capítulos, exportação, histórico e validação de API."""
    monkeypatch.setattr(config, "output_dir", tmp_path)
    exporter = AcademicExporter(output_dir=tmp_path)

    # Mockar clientes externos para teste determinístico e instantâneo
    class DummyMcp:
        async def pesquisar_ementas(self, *a, **kw):
            return "Ementa oficial simulada via MCP."

    class DummyLlm:
        async def generate(self, *a, **kw):
            raise RuntimeError("Offline fallback test")

    writer = SectionalWriterAgent(mcp_client=DummyMcp(), llm_client=DummyLlm())

    # 1. Artigo Científico (ABNT NBR 6022)
    state_artigo = DocumentoAcademicoState(
        titulo="Artigo sobre Precedentes",
        tema="Segurança Jurídica",
        tipo_documento=TipoDocumentoEnum.ARTIGO_CIENTIFICO,
        problema_pesquisa="Qual o limite do overruling?",
        hipotese="Exige modulação temporal estrita.",
    )
    state_artigo = await writer.redigir_secoes(state_artigo)
    md_artigo = exporter.gerar_markdown_consolidado(state_artigo).read_text(encoding="utf-8")
    assert "Artigo Científico (ABNT NBR 6022)" in md_artigo
    assert "Qualis A" not in md_artigo
    assert "1. Introdução e Problematização Epistemológica" in md_artigo

    # 2. Projeto de Tese de Final de Curso (ABNT NBR 15287 / 14724)
    state_tese = DocumentoAcademicoState(
        titulo="Projeto de Tese sobre Precedentes",
        tema="Segurança Jurídica",
        tipo_documento=TipoDocumentoEnum.PROJETO_TESE,
        problema_pesquisa="Qual o limite do overruling?",
        hipotese="Exige modulação temporal estrita.",
    )
    state_tese = await writer.redigir_secoes(state_tese)
    md_tese = exporter.gerar_markdown_consolidado(state_tese).read_text(encoding="utf-8")
    assert "Projeto de Tese / Trabalho de Conclusão de Curso (ABNT NBR 15287 / 14724)" in md_tese
    assert "1. Introdução, Justificativa de Ineditismo e Objetivos da Tese" in md_tese
    assert "Estrutura Capitular Proposta e Cronograma de Execução" in md_tese

    # 3. Verificação da listagem do histórico (badges específicos) e validação de API (422 para tipo_documento inválido)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res_hist = await client.get("/api/history")
        assert res_hist.status_code == 200
        tipos_listados = {item["id"]: item["tipo"] for item in res_hist.json()["items"]}
        assert tipos_listados.get("Artigo_sobre_Precedentes") == "ARTIGO CIENTÍFICO"
        assert tipos_listados.get("Projeto_de_Tese_sobre_Precedentes") == "PROJETO DE TESE"

        # Caso negativo: tipo_documento inválido em /api/generate deve retornar HTTP 422
        res_invalid_gen = await client.post(
            "/api/generate",
            json={
                "titulo": "Título Válido de Teste",
                "tema": "Tema Válido de Teste",
                "tipo_documento": "FORMATO_INEXISTENTE",
            },
        )
        assert res_invalid_gen.status_code == 422

        # Caso negativo: tipo_documento inválido em /api/improve deve retornar HTTP 422
        res_invalid_imp = await client.post(
            "/api/improve",
            data={
                "texto_colado": "Texto longo suficiente para passar na validação de tamanho mínimo de trinta caracteres.",
                "tipo_documento": "FORMATO_INEXISTENTE",
            },
        )
        assert res_invalid_imp.status_code == 422


@pytest.mark.asyncio
async def test_web_config_providers_masks_and_persists_keys(tmp_path, monkeypatch):
    from src.config import config

    monkeypatch.setattr(config, "base_dir", tmp_path)
    monkeypatch.setattr(config, "gemini_api_key", "AIza-secret-1234")
    monkeypatch.setattr(config, "gemini_api_keys_raw", "AIza-extra-5678")
    monkeypatch.setattr(config, "openrouter_api_key", "sk-or-secret-9999")
    monkeypatch.setattr(config, "llm_provider", "gemini")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res_get = await client.get("/api/config/providers")
        assert res_get.status_code == 200
        body = res_get.json()
        assert body["gemini_api_key_masked"] == "****1234"
        assert body["gemini_extra_keys_masked"] == ["****5678"]
        assert body["openrouter_api_key_masked"] == "****9999"
        assert "AIza-secret-1234" not in res_get.text

        res_put = await client.put(
            "/api/config/providers",
            json={
                "llm_provider": "gemini",
                "gemini_api_key": "AIza-nova-4321",
                "gemini_api_keys": "AIza-e1-0001, AIza-e2-0002",
                "fallback_gpt_model": "openai/gpt-4o",
            },
        )
        assert res_put.status_code == 200
        updated = res_put.json()
        assert updated["gemini_api_key_masked"] == "****4321"
        assert updated["gemini_extra_keys_count"] == 2
        assert updated["fallback_gpt_model"] == "openai/gpt-4o"

    env_text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "GEMINI_API_KEY=AIza-nova-4321" in env_text
    assert "GEMINI_API_KEYS=AIza-e1-0001,AIza-e2-0002" in env_text
    assert "FALLBACK_GPT_MODEL=openai/gpt-4o" in env_text

