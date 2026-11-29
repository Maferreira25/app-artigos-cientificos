# `web-and-cli`, Tarefas de Implementação

> Sequência executável para a unit `web-and-cli`. Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Pré-requisitos
- [ ] `fastapi>=0.110.0`, `uvicorn>=0.29.0`, `python-multipart>=0.0.9`, `typer>=0.9.0`, `rich>=13.0.0` instalados
- [ ] `pipeline-core` e `export-and-import` implementados

## Tarefas
- [ ] T-01, Implementar `src/web_jobs.py` com `JOBS_STORE`, `GeneratePaperRequest` e runners assíncronos (`src/web_jobs.py:1-212`) 🟢
- [ ] T-02, Implementar `src/web_history.py` com `resolver_caminho_seguro_output` e `listar_historico_output` (`src/web_history.py:1-74`) 🟢
- [ ] T-03, Implementar rotas FastAPI e `_lifespan` em `src/web.py` (`src/web.py:1-185`) 🟢
- [ ] T-04, Implementar comandos CLI (`run`, `improve`, `web`, `corpus`, `test-mcp`) em `src/cli.py` (`src/cli.py:1-231`) 🟢

## Tarefas de Teste
- [ ] TT-01, Testar endpoints `/`, `/api/config`, `/api/history`, `/api/preview`, `/api/download` e path traversal em `tests/test_web_and_pdf.py`

## Ordem Sugerida
1. `T-01` e `T-02` fornecem os serviços de jobs e histórico.
2. `T-03` e `T-04` expõem as interfaces Web e CLI.

## Decisões Confirmadas para Evolução (🟢)
- 🟢 Implementar persistência em disco (ex.: SQLite/arquivo) para `JOBS_STORE` com política de limpeza automática de jobs antigos. (`questions.md#pergunta-5`)
