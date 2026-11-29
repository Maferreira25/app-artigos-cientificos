# Dependências — `app-artigos-cientificos`

> Extraído de `pyproject.toml` pelo **Scout** (Reversa).

## Runtime (`dependencies`)
| Pacote | Restrição de Versão | Uso Principal |
|---|---|---|
| `beautifulsoup4` | `>=4.12.0` | Parsing HTML em buscas acadêmicas (`src/web_researcher.py`) |
| `fastapi` | `>=0.110.0` | API REST e entrega da interface web (`src/web.py`) |
| `httpx` | `>=0.27.0` | Cliente HTTP assíncrono para MCP, OpenRouter e APIs web |
| `pydantic` | `>=2.6.0` | Schemas de domínio e validação (`src/schemas.py`, `src/web_jobs.py`) |
| `python-dotenv` | `>=1.0.0` | Carregamento de `.env` (`src/config.py`) |
| `python-multipart` | `>=0.0.9` | Upload de arquivos na rota `/api/improve` |
| `pyyaml` | `>=6.0` | Leitura e escrita de YAML Frontmatter (`src/rag_store.py`) |
| `rich` | `>=13.0.0` | Tabelas e painéis no terminal (`src/cli.py`) |
| `typer` | `>=0.9.0` | Interface CLI (`src/cli.py`) |
| `uvicorn` | `>=0.29.0` | Servidor ASGI para FastAPI |

## Opcionais — Documentos (`[project.optional-dependencies.documents]`)
| Pacote | Restrição | Uso Principal |
|---|---|---|
| `pymupdf` | `>=1.24.0` | Extração de texto de PDF (`src/importer.py`) |
| `pypdf` | `>=4.0.0` | Fallback de leitura de PDF (`src/importer.py`) |
| `python-docx` | `>=1.1.0` | Leitura e geração nativa de `.docx` ABNT |
| `reportlab` | `>=4.1.0` | Geração de `.pdf` ABNT com texto justificado |

## Desenvolvimento (`[project.optional-dependencies.dev]`)
| Pacote | Restrição | Uso Principal |
|---|---|---|
| `pytest` | `>=8.0.0` | Executor da suíte de testes (`pythonpath = ["."]`) |
| `pytest-asyncio` | `>=0.23.0` | Suporte a testes assíncronos |
