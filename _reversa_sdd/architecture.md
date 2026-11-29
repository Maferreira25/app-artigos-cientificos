# Arquitetura do Sistema — `app-artigos-cientificos`

> Gerado pelo **Architect** (Reversa) | Nível: `detalhado` | Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA

## 1. Visão Geral
O **app-artigos-cientificos** (`pipeline-artigos-doutorado`) é uma aplicação local em Python (`>=3.11`) para geração autônoma e aprimoramento de artigos científicos (ABNT NBR 6022) e projetos de tese (ABNT NBR 15287 / 14724), com governança por 6 Quality Gates e grounding em jurisprudência real via MCP.

- **Diagramas C4:** [c4-context.md](c4-context.md) | [c4-containers.md](c4-containers.md) | [c4-components.md](c4-components.md)
- **Modelo de Dados:** [erd-complete.md](erd-complete.md)
- **Matriz de Impacto:** [spec-impact-matrix.md](traceability/spec-impact-matrix.md)

## 2. Integrações Externas (🟢 CONFIRMADO)
| Sistema Externo | Protocolo / Formato | Cliente | Fallback |
|---|---|---|---|
| **JurisprudenciaIA MCP** | HTTPS/HTTP JSON-RPC 2.0 (`tools/call`) | `src/mcp_client.py` | Redireciona `-32602`/ferramenta ausente para `pesquisar_jurisprudencia`; fallback offline em `src/domain_fallbacks.py` |
| **OpenRouter API** | HTTPS REST (`POST /chat/completions`) | `src/llm.py` | `fallback_model` na tentativa 0; redução automática de `max_tokens` em HTTP `402`; modo offline determinístico |
| **OpenAlex / Crossref / DDG (BDJur, SciELO)** | HTTPS REST / HTML POST | `src/web_researcher.py` | Ignora fonte com falha e segue com resultados das demais |
| **Pandoc / TeX / Typst** | Subprocesso local (`shutil.which`) | `src/export_renderers/` e `src/importer.py` | Fallback para ReportLab, `python-docx` e gerador PDF 1.4 nativo |

## 3. Dívidas Técnicas Remanescentes (🟢 CONFIRMADO)
1. **`JOBS_STORE` em memória (`src/web_jobs.py`):** sem persistência ou política de expiração (TTL).
2. **Fallbacks textuais extensos em `src/agents/sectional_writer_agent.py` e regras em `src/sanitizer.py`:** ainda contêm blocos específicos de Direito que podem ser externalizados em arquivos de configuração.
3. **Ausência de CI/CD automatizado:** sem workflow `.github/workflows/` para rodar `pytest` automaticamente em PRs.
