# Code-Spec Matrix — `app-artigos-cientificos`

> Rastreabilidade completa entre arquivos de código-fonte (`src/`) e units em `_reversa_sdd/`.

| Arquivo do legado | Unit correspondente | Cobertura |
|---|---|---|
| `src/agents/chief_academic_reviewer.py` | `agents/` | 🟢 |
| `src/agents/epistemic_agent.py` | `agents/` | 🟢 |
| `src/agents/literature_review_agent.py` | `agents/` | 🟢 |
| `src/agents/methodology_agent.py` | `agents/` | 🟢 |
| `src/agents/sectional_writer_agent.py` | `agents/` | 🟢 |
| `src/agents/defense_validator_agent.py` | `agents/` | 🟢 |
| `src/orchestrator.py` | `pipeline-core/` | 🟢 |
| `src/improver.py` | `pipeline-core/` | 🟢 |
| `src/schemas.py` | `pipeline-core/` | 🟢 |
| `src/config.py` | `pipeline-core/` | 🟢 |
| `src/domain_fallbacks.py` | `pipeline-core/` | 🟢 |
| `src/mcp_client.py` | `clients-and-rag/` | 🟢 |
| `src/llm.py` | `clients-and-rag/` | 🟢 |
| `src/web_researcher.py` | `clients-and-rag/` | 🟢 |
| `src/rag_store.py` | `clients-and-rag/` | 🟢 |
| `src/sanitizer.py` | `clients-and-rag/` | 🟢 |
| `src/exporter.py` | `export-and-import/` | 🟢 |
| `src/importer.py` | `export-and-import/` | 🟢 |
| `src/export_renderers/__init__.py` | `export-and-import/` | 🟢 |
| `src/export_renderers/markdown_utils.py` | `export-and-import/` | 🟢 |
| `src/export_renderers/docx_renderer.py` | `export-and-import/` | 🟢 |
| `src/export_renderers/pdf_renderer.py` | `export-and-import/` | 🟢 |
| `src/utils/tex_env.py` | `export-and-import/` | 🟢 |
| `src/web.py` | `web-and-cli/` | 🟢 |
| `src/web_jobs.py` | `web-and-cli/` | 🟢 |
| `src/web_history.py` | `web-and-cli/` | 🟢 |
| `src/cli.py` | `web-and-cli/` | 🟢 |
| `src/static/index.html` | `web-and-cli/` | 🟢 |

**Cobertura estimada:** **100%** dos 28 arquivos de código/UI em `src/` mapeados a uma unit em `_reversa_sdd/`.
