# `web-and-cli`, Design Técnico

> Design técnico da unit `web-and-cli`. Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Interface

| Método | Caminho | Entrada | Saída | Status codes |
|---|---|---|---|---|
| GET | `/` | — | `HTMLResponse` (`index.html`) | 200, 404 |
| GET | `/api/config` | — | JSON com `mcp_url`, `models`, `gates` | 200 |
| POST | `/api/generate` | `GeneratePaperRequest` | `{"job_id", "status": "QUEUED"}` | 200, 422 |
| POST | `/api/improve` | `multipart/form-data` | `{"job_id", "status": "QUEUED"}` | 200, 400, 413 |
| GET | `/api/jobs/{job_id}` | `job_id: str` | Estado completo do job | 200, 404 |
| GET | `/api/history` | — | `{"items": [...]}` | 200 |
| GET | `/api/preview/{filename}` | `filename: str` | `{"filename", "content"}` | 200, 400, 404 |
| GET | `/api/download/{filename}` | `filename: str` | `FileResponse` (`.md`/`.docx`/`.pdf`) | 200, 400, 404 |

## Fluxo Principal
1. `_lifespan` garante `config.ensure_directories()` e `STATIC_DIR.mkdir(...)` na inicialização da aplicação FastAPI. (`src/web.py:34-37`) 🟢
2. `/api/generate` e `/api/improve` criam registro em `JOBS_STORE` via `criar_job(...)` e agendam `BackgroundTasks` (`executar_job_geracao` / `executar_job_melhoria`). (`src/web.py:72-135`, `src/web_jobs.py`) 🟢
3. A SPA faz polling em `/api/jobs/{job_id}` e exibe histórico via `/api/history`. (`src/static/index.html`) 🟢

## Fluxos Alternativos
- **Download de `.pdf`/`.docx` ausente:** `/api/download/{filename}` compila sob demanda a partir do `.md` correspondente. (`src/web.py:165-173`) 🟢

## Dependências
- `fastapi`, `uvicorn`, `typer`, `rich`, `src/orchestrator.py`, `src/improver.py`, `src/exporter.py`, `src/rag_store.py`.

## Decisões de Design Identificadas

| Decisão | Evidência no código | Confiança |
|---|---|---|
| Separação de rotas (`web.py`), estado/execução (`web_jobs.py`) e histórico/segurança (`web_history.py`) | `src/web.py`, `src/web_jobs.py`, `src/web_history.py` | 🟢 |
| Execução assíncrona via `BackgroundTasks` + polling em vez de broker externo | `src/web.py:83,126` | 🟢 |

## Estado Interno
- `JOBS_STORE: Dict[str, Dict[str, Any]]` em memória (`src/web_jobs.py:17`). 🟢

## Observabilidade
- `web_jobs.py` e `web_history.py` usam `logger = logging.getLogger(__name__)` (`logger.exception`, `logger.warning`) além do array `job["logs"]`. 🟢

## Decisões de Arquitetura Confirmadas na Revisão
- 🟢 **Persistência de Jobs:** Como o sistema roda localmente, `JOBS_STORE` deve evoluir para persistência em disco (ex.: SQLite/arquivo) com limpeza automática de jobs antigos. (`questions.md#pergunta-5`)
- 🟢 **Escopo de Autenticação:** Uso estritamente pessoal e local (`127.0.0.1`); ausência de autenticação HTTP é intencional e aceita. (`questions.md#pergunta-6`)
