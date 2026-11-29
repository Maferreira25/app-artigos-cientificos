# Interface Delta: API Web Local (`src/web.py`)

> Base: `_reversa_sdd/openapi/web-api.yaml` e `_reversa_sdd/web-and-cli/contracts.md`

## 1. Alterações em Endpoints Existentes

### `POST /api/generate`
- **Novo campo no request JSON:**
  - `idioma`: `"pt" | "es"` (opcional, padrão `"pt"`)

### `POST /api/improve`
- **Novo campo no `multipart/form-data`:**
  - `idioma`: `"pt" | "es"` (opcional, padrão `"pt"`)

### `GET /api/jobs/{job_id}` e `GET /api/history`
- **Comportamento:** Passam a ler do repositório SQLite local persistido em disco (mantendo até os últimos `50` jobs), sobrevivendo a reinícios do servidor local.

## 2. Novo Endpoint

### `POST /api/translate`
- **Objetivo:** Traduzir um manuscrito já gerado (`.md` em `output/`) ou texto enviado entre Português e Espanhol (`pt` ↔ `es`), gerando novo artefato `.md`/`.docx`/`.pdf` no idioma alvo.
- **Request JSON:**
  ```json
  {
    "filename": "artigo_exemplo.md",
    "idioma_destino": "es",
    "gerar_pdf": true,
    "gerar_docx": true
  }
  ```
- **Response (`200`):** `{"job_id": "...", "status": "QUEUED"}`
- **Erros:** `400` (idioma ou caminho inválido), `404` (arquivo não encontrado).
