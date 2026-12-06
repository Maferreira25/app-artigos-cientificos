import pytest
from fastapi.testclient import TestClient

from src.export_renderers.markdown_utils import obter_rotulos_idioma
from src.web import app
from src import web_jobs
from src.web_jobs import GeneratePaperRequest, JobRepository, criar_job, obter_job, listar_jobs


def test_job_repository_persists_in_sqlite_and_keeps_last_50(tmp_path):
    db_path = tmp_path / "jobs.db"
    repo = JobRepository(db_path=db_path, max_jobs=50)

    for i in range(60):
        repo.save_job(
            {
                "job_id": f"job-{i:03d}",
                "tipo": "GENERATE",
                "titulo": f"Artigo {i}",
                "status": "COMPLETED",
                "created_at": f"2026-11-28T10:{i:02d}:00",
                "gates": [],
                "logs": [],
                "result": None,
                "error": None,
            }
        )

    # Nova instância simulando reinício do servidor
    repo_reloaded = JobRepository(db_path=db_path, max_jobs=50)
    all_jobs = repo_reloaded.list_jobs()
    assert len(all_jobs) == 50
    assert repo_reloaded.get_job("job-000") is None
    assert repo_reloaded.get_job("job-059") is not None

def test_job_repository_persists_steps_and_attempts(tmp_path):
    repo = JobRepository(db_path=tmp_path / "steps.db")
    repo.save_job({"job_id": "job-steps", "status": "RUNNING", "created_at": "2026-11-29T10:00:00", "gates": [], "logs": [], "result": None, "error": None})
    repo.set_step("job-steps", "PDF_EXPORT", "RUNNING")
    repo.set_step("job-steps", "PDF_EXPORT", "FAILED", error="renderer indisponivel")
    repo.set_step("job-steps", "PDF_EXPORT", "RUNNING")
    steps = repo.list_steps("job-steps")
    assert len(steps) == 1
    assert steps[0]["status"] == "RUNNING"
    assert steps[0]["attempt"] == 2
    assert steps[0]["error"] is None

def test_job_repository_claim_resume_is_atomic_and_validates_status(tmp_path):
    repo = JobRepository(db_path=tmp_path / "resume.db")
    repo.save_job({
        "job_id": "job-resume",
        "status": "FAILED",
        "created_at": "2026-11-29T10:00:00",
        "gates": [], "logs": [], "result": None, "error": "falhou",
        "request_payload": {"x": 1}, "resume_count": 0,
    })
    claimed = repo.claim_resume("job-resume")
    second_claim = repo.claim_resume("job-resume")
    assert claimed is not None
    assert claimed["status"] == "QUEUED"
    assert claimed["resume_count"] == 1
    assert second_claim is None


@pytest.mark.asyncio
async def test_generation_resume_reuses_completed_markdown_checkpoint(tmp_path, monkeypatch):
    repo = JobRepository(db_path=tmp_path / "resume-stage.db")
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    markdown_path = output_dir / "artigo.md"
    markdown_path.write_text("# Artigo persistido\n", encoding="utf-8")
    figure_path = output_dir / "metodologia.svg"
    figure_path.write_text("<svg></svg>\n", encoding="utf-8")

    job_id = "job-stage-resume"
    job = {
        "job_id": job_id,
        "mode": "GENERATE",
        "status": "FAILED",
        "created_at": "2026-11-29T10:00:00",
        "updated_at": "2026-11-29T10:00:00",
        "gates": {},
        "logs": [],
        "result": None,
        "error": "falha na exportacao PDF",
    }
    repo.save_job(job)
    repo.set_step(
        job_id,
        "PIPELINE",
        "COMPLETED",
        payload={
            "titulo": "Titulo persistido",
            "tema": "Tema persistido",
            "status_geral": "HOMOLOGADO_SUCESSO",
            "score_medio": 91.5,
            "figure_path": str(figure_path),
        },
    )
    repo.set_step(
        job_id,
        "MARKDOWN_EXPORT",
        "COMPLETED",
        payload={"md_path": str(markdown_path)},
    )

    class ExporterMustNotRun:
        def __init__(self):
            pass

        def gerar_markdown_consolidado(self, _state):
            raise AssertionError("o Markdown concluido deveria ser reutilizado")

        def compilar_docx(self, _path):
            raise AssertionError("a exportacao DOCX nao deveria ser executada")

        def compilar_pdf(self, _path):
            raise AssertionError("a exportacao PDF nao deveria ser executada")

    async def orchestrator_must_not_run(**_kwargs):
        raise AssertionError("o pipeline academico concluido deveria ser reutilizado")

    monkeypatch.setattr(web_jobs, "_job_repo", repo)
    monkeypatch.setattr(web_jobs, "JOBS_STORE", {job_id: job})
    monkeypatch.setattr(web_jobs, "AcademicExporter", ExporterMustNotRun)
    monkeypatch.setattr(web_jobs, "AcademicPipelineOrchestrator", orchestrator_must_not_run)
    monkeypatch.setattr(web_jobs.config, "output_dir", output_dir)
    monkeypatch.setattr(web_jobs.config, "export_validation_enabled", False)

    await web_jobs.executar_job_geracao(
        job_id,
        GeneratePaperRequest(
            titulo="Titulo da solicitacao",
            tema="Tema da solicitacao",
            gerar_pdf=False,
            gerar_docx=False,
            gerar_figura_metodologica=True,
        ),
    )

    result = web_jobs.JOBS_STORE[job_id]["result"]
    assert web_jobs.JOBS_STORE[job_id]["status"] == "COMPLETED"
    assert result["titulo"] == "Titulo persistido"
    assert result["score_medio"] == 91.5
    assert result["files"]["md"] == markdown_path.name
    assert result["files"]["figura_metodologia"] == figure_path.name


@pytest.mark.asyncio
async def test_improvement_resume_skips_completed_ai_stage(tmp_path, monkeypatch):
    repo = JobRepository(db_path=tmp_path / "improve-stage.db")
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    markdown_path = output_dir / "melhoria.md"
    markdown_path.write_text("# Paper melhorado\n", encoding="utf-8")
    job_id = "job-improve-stage"
    job = {
        "job_id": job_id, "mode": "IMPROVE", "status": "FAILED",
        "created_at": "2026-11-29T10:00:00", "updated_at": "2026-11-29T10:00:00",
        "gates": {}, "logs": [], "result": None, "error": "falha na exportacao",
    }
    repo.save_job(job)
    repo.set_step(job_id, "IMPROVEMENT_PIPELINE", "COMPLETED", payload={
        "titulo": "Paper persistido", "tema": "Tema persistido",
        "status_geral": "HOMOLOGADO_SUCESSO", "score_inicial": 80.0,
        "score_medio": 90.0, "homologado": True, "md_path": str(markdown_path),
        "inconsistencias_antes": 2, "inconsistencias_depois": 0,
        "parecer_banca": "Aprovado", "intervencoes": [], "iteracoes_refinamento": [],
    })

    class ExporterMustNotRun:
        def __init__(self):
            pass

        def compilar_pdf(self, _path):
            raise AssertionError("a exportacao PDF nao deveria ser repetida")

        def compilar_docx(self, _path):
            raise AssertionError("a exportacao DOCX nao deveria ser repetida")

    class ImproverMustNotRun:
        def __init__(self, **_kwargs):
            raise AssertionError("a etapa de IA concluida nao deveria ser repetida")

    monkeypatch.setattr(web_jobs, "_job_repo", repo)
    monkeypatch.setattr(web_jobs, "JOBS_STORE", {job_id: job})
    monkeypatch.setattr(web_jobs, "AcademicExporter", ExporterMustNotRun)
    monkeypatch.setattr(web_jobs, "AcademicPaperImprover", ImproverMustNotRun)
    monkeypatch.setattr(web_jobs.config, "output_dir", output_dir)

    await web_jobs.executar_job_melhoria(
        job_id, tmp_path / "origem.md", None, 85.0, False, False
    )

    assert web_jobs.JOBS_STORE[job_id]["status"] == "COMPLETED"
    assert web_jobs.JOBS_STORE[job_id]["result"]["titulo"] == "Paper persistido"
    assert web_jobs.JOBS_STORE[job_id]["result"]["files"]["md"] == markdown_path.name


@pytest.mark.asyncio
async def test_translation_resume_skips_completed_translation_stage(tmp_path, monkeypatch):
    repo = JobRepository(db_path=tmp_path / "translation-stage.db")
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    markdown_path = output_dir / "artigo_es.md"
    markdown_path.write_text("# Manuscrito traducido\n", encoding="utf-8")
    job_id = "job-translation-stage"
    job = {
        "job_id": job_id, "mode": "TRANSLATE", "status": "FAILED",
        "created_at": "2026-11-29T10:00:00", "updated_at": "2026-11-29T10:00:00",
        "gates": {}, "logs": [], "result": None, "error": "falha na exportacao",
    }
    repo.save_job(job)
    repo.set_step(job_id, "TRANSLATION", "COMPLETED", payload={
        "titulo": "artigo (ES)", "tema": "Traducao para ES", "md_path": str(markdown_path),
    })

    class ExporterMustNotRun:
        def __init__(self):
            pass

        def compilar_pdf(self, _path):
            raise AssertionError("a exportacao PDF nao deveria ser repetida")

        def compilar_docx(self, _path):
            raise AssertionError("a exportacao DOCX nao deveria ser repetida")

    async def translation_must_not_run(*_args):
        raise AssertionError("a traducao concluida nao deveria ser repetida")

    monkeypatch.setattr(web_jobs, "_job_repo", repo)
    monkeypatch.setattr(web_jobs, "JOBS_STORE", {job_id: job})
    monkeypatch.setattr(web_jobs, "AcademicExporter", ExporterMustNotRun)
    monkeypatch.setattr(web_jobs, "_traduzir_manuscrito", translation_must_not_run)
    monkeypatch.setattr(web_jobs.config, "output_dir", output_dir)

    await web_jobs.executar_job_traducao(
        job_id,
        web_jobs.TranslatePaperRequest(filename="artigo.md", idioma_destino="es", gerar_pdf=False, gerar_docx=False),
        tmp_path / "origem.md",
    )

    assert web_jobs.JOBS_STORE[job_id]["status"] == "COMPLETED"
    assert web_jobs.JOBS_STORE[job_id]["result"]["titulo"] == "artigo (ES)"
    assert web_jobs.JOBS_STORE[job_id]["result"]["files"]["md"] == markdown_path.name


def test_bilingual_labels_pt_and_es():
    pt = obter_rotulos_idioma("pt")
    es = obter_rotulos_idioma("es")
    assert pt["resumo"] == "Resumo"
    assert pt["palavras_chave"] == "Palavras-chave"
    assert es["resumo"] == "Resumen"
    assert es["palavras_chave"] == "Palabras clave"
    assert es["referencias"] == "Referencias"


def test_web_translate_endpoint_validates_missing_file_and_invalid_language():
    client = TestClient(app)
    resp_lang = client.post(
        "/api/translate",
        json={"filename": "inexistente.md", "idioma_destino": "fr"},
    )
    assert resp_lang.status_code == 400

    resp_missing = client.post(
        "/api/translate",
        json={"filename": "inexistente.md", "idioma_destino": "es"},
    )
    assert resp_missing.status_code == 404
