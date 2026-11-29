from fastapi.testclient import TestClient

from src.export_renderers.markdown_utils import obter_rotulos_idioma
from src.web import app
from src.web_jobs import JobRepository, criar_job, obter_job, listar_jobs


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
