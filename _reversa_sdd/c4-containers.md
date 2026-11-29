# Diagrama C4 — Containers (Nível 2)

```mermaid
flowchart TB
    USER["Pesquisador"] --> CLI["CLI Container\nsrc/cli.py (Typer + Rich)"]
    USER --> SPA["SPA Web\nsrc/static/index.html"]
    SPA -->|"HTTP/JSON"| API["Web API Container\nsrc/web.py (FastAPI + Uvicorn)"]
    CLI --> CORE["Pipeline & Improver\nsrc/orchestrator.py, src/improver.py"]
    API --> JOBS["Job Runner\nsrc/web_jobs.py, src/web_history.py"]
    JOBS --> CORE
    CORE --> AGENTS["Agentes Especialistas\nsrc/agents/*"]
    CORE --> EXP["Export & Import\nsrc/exporter.py, src/importer.py,\nsrc/export_renderers/*"]
    AGENTS --> CLIENTS["Clientes & RAG\nsrc/mcp_client.py, src/llm.py,\nsrc/web_researcher.py, src/rag_store.py"]
    CLIENTS --> FS[("Arquivos Locais\ncorpus/, drafts/, output/")]
    EXP --> FS
```
