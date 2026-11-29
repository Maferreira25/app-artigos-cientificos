# Inventário do Projeto — `app-artigos-cientificos`

> Gerado pelo **Scout** (Reversa) em 2026-11-27.

## 1. Resumo Geral
- **Nome do pacote:** `pipeline-artigos-doutorado` (`1.2.0`)
- **Linguagem principal:** Python (`>=3.11`)
- **Total de arquivos analisados (fora pastas ignoradas):** 73 arquivos (38 `.py`, 20 `.md`, 3 `.docx`, 2 `.pdf`, 1 `.latex`, 1 `.html`, 1 `.png`, 1 `.toml`, além de configs)
- **Gerenciador de pacotes:** `pip` / `setuptools` (`pyproject.toml`)
- **Testes:** `pytest` + `pytest-asyncio` — **11 arquivos de teste** em `tests/` (52 testes passando)

## 2. Estrutura de Pastas
```text
app-artigos-cientificos/
├── corpus/                 # Base RAG local em Markdown + YAML frontmatter
├── docs/                   # Documentação técnica e memória de design
├── drafts/                 # Rascunhos e uploads recebidos pela interface web
├── output/                 # Artigos, projetos de tese e dossiês gerados (.md/.docx/.pdf)
├── specs/                  # Especificações Spec-Kit (001-phd-articles-pipeline)
├── src/                    # Código-fonte principal
│   ├── agents/             # 6 agentes acadêmicos especializados + Revisor Geral
│   ├── export_renderers/   # Renderizadores DOCX/PDF e utilitários Markdown/ABNT
│   ├── static/             # SPA HTML/JS e logo da interface web
│   └── utils/              # Utilitários compartilhados (ambiente TeX/Pandoc)
├── templates/              # Template LaTeX ABNT (abnt_article.latex)
└── tests/                  # Suíte de testes unitários e de integração
```

## 3. Pontos de Entrada e Configurações
- **CLI:** `src/cli.py` (Typer + Rich: `run`, `improve`, `web`, `corpus`, `test-mcp`)
- **Web API / UI:** `src/web.py` (FastAPI + Uvicorn + `src/static/index.html`)
- **Configurações:** `src/config.py`, `pyproject.toml`, `.env.example`, `.envexemplo`, `.cursorrules`, `AGENTS.md`
- **CI/CD e Containers:** Nenhum arquivo de CI/CD (`.github/workflows`) ou `Dockerfile`/`docker-compose.yml` identificado
- **Banco de Dados:** Ausente (persistência baseada em arquivos Markdown + YAML em `corpus/` e estado em memória `JOBS_STORE` na camada web)

## 4. Módulos Identificados
1. `agents` (`src/agents/`): Revisor Geral e 5 agentes especialistas (Epistemologia, Literatura, Metodologia, Redação Seccional, Defesa/Anti-alucinação).
2. `pipeline-core` (`src/orchestrator.py`, `src/improver.py`, `src/schemas.py`, `src/config.py`, `src/domain_fallbacks.py`): Máquinas de estado, contratos Pydantic e catálogo de fallbacks.
3. `clients-and-rag` (`src/mcp_client.py`, `src/llm.py`, `src/web_researcher.py`, `src/rag_store.py`, `src/sanitizer.py`): Integrações externas (MCP, OpenRouter, OpenAlex/Crossref/DDG) e corpus local.
4. `export-and-import` (`src/exporter.py`, `src/importer.py`, `src/export_renderers/`, `src/utils/tex_env.py`): Ingestão de `.md`/`.txt`/`.docx`/`.pdf` e compilação ABNT.
5. `web-and-cli` (`src/web.py`, `src/web_jobs.py`, `src/web_history.py`, `src/cli.py`): Interfaces HTTP e linha de comando.
