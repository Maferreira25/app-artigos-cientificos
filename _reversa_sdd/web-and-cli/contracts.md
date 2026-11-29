# `web-and-cli`, Contratos HTTP e CLI

> Contratos expostos pela unit `web-and-cli`. Escala: 🟢 CONFIRMADO.

## 1. Contratos HTTP (`src/web.py`)
Especificação completa em `_reversa_sdd/openapi/web-api.yaml`.

## 2. Contratos CLI (`src/cli.py`)
- `python -m src.cli run --titulo "..." --tema "..." --threshold 85.0` 🟢
- `python -m src.cli improve --arquivo <path> [--titulo "..."] [--threshold 85.0]` 🟢
- `python -m src.cli web [--host 127.0.0.1] [--port 8000]` 🟢
- `python -m src.cli corpus` 🟢
- `python -m src.cli test-mcp [--url ...] [--token ...] [--tema "..."]` 🟢
