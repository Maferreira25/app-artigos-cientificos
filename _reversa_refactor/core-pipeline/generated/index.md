# Índice de Oportunidades — `core-pipeline`

> Gerado automaticamente pelo Reversa Refactor. Políticas: `control_mode=gated`, `safety_net_policy=require-characterization`.

| # | ID | Verbo | Confiança | Custo | Estado | Alvo | Título |
|---|---|---|---|---|---|---|---|
| 1 | `OPP-20261127-p0a1` | `standardize` | 🟢 green | low | `applied` | `pyproject.toml` | Configurar `pythonpath` do pytest e declarar dependências reais |
| 2 | `OPP-20261127-p0b2` | `decouple` | 🟢 green | low | `applied` | `src/config.py`, `src/web.py`, `src/cli.py` | Remover efeitos colaterais de criação de diretórios no import |
| 3 | `OPP-20261127-p0c3` | `restructure` | 🟢 green | low | `applied` | `src/agents/epistemic_agent.py` | Corrigir extração de problema e hipótese gerados pelo LLM |
| 4 | `OPP-20261127-p0d4` | `standardize` | 🟢 green | low | `applied` | `src/web_researcher.py`, `src/importer.py`, `src/rag_store.py`, `src/orchestrator.py`, `src/improver.py` | Substituir `except: pass` e `print` por `logging` estruturado |
| 5 | `OPP-20261127-p1a1` | `decouple` | 🟢 green | low | `applied` | `src/utils/tex_env.py`, `src/importer.py`, `src/exporter.py` | Extrair resolução de ambiente TeX/Pandoc para utilitário compartilhado |
| 6 | `OPP-20261127-p1b2` | `modularize` | 🟢 green | medium | `applied` | `src/exporter.py`, `src/export_renderers/*` | Modularizar `AcademicExporter` separando domínio ABNT e renderizadores |
| 7 | `OPP-20261127-p1c3` | `modularize` | 🟢 green | medium | `applied` | `src/web.py`, `src/web_jobs.py`, `src/web_history.py` | Extrair gerenciamento de jobs e histórico de `src/web.py` |
| 8 | `OPP-20261127-p2a1` | `decouple` | 🟢 green | low | `applied` | `src/domain_fallbacks.py`, `markdown_utils.py`, `literature_review_agent.py`, `defense_validator_agent.py` | Isolar fallbacks temáticos e remover whitelist fixa |
| 9 | `OPP-20261127-p2b2` | `restructure` | 🟢 green | low | `applied` | `src/orchestrator.py` | Implementar retentativa guiada nos Gates 1–5 |
| 10 | `OPP-20261127-p2c3` | `standardize` | 🟢 green | low | `applied` | `src/orchestrator.py`, `src/improver.py` | Usar nomes reais de `config.model_*` nos logs |
