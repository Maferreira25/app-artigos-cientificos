# Data Delta: Evolução Pós-Revisão

> Identificador: `001-evolucao-pos-revisao`
> Base: `_reversa_sdd/erd-complete.md` e `_reversa_sdd/data-dictionary.md`

## 1. Alterações em Schemas Pydantic (`src/schemas.py`)

| Modelo | Campo | Tipo | Padrão | Descrição |
|---|---|---|---|---|
| `DocumentoAcademicoState` | `idioma` | `Literal["pt", "es"]` | `"pt"` | Idioma alvo da geração, revisão e exportação |
| `DocumentoAcademicoState` | `ciclos_refinamento` | `int` | `0` | Contador de ciclos incrementais executados (`0..3`) |

## 2. Alterações em Configuração (`src/config.py` e `.env`)

| Variável | Uso | Obrigatória |
|---|---|---|
| `SUPABASE_URL` | URL base do projeto Supabase Storage | Sim (para acervo remoto) |
| `SUPABASE_SERVICE_ROLE_KEY` | Chave de serviço para leitura/escrita no bucket RAG | Sim (para acervo remoto) |
| `SUPABASE_BUCKET` | Nome do bucket no Supabase Storage (padrão `corpus-rag`) | Não |
| `QDRANT_URL` | URL do cluster Qdrant Cloud | Sim (para busca vetorial) |
| `QDRANT_API_KEY` | Chave de API do Qdrant Cloud | Sim (para busca vetorial) |
| `QDRANT_COLLECTION` | Nome da coleção vetorial (padrão `jurisprudencia_rag`) | Não |
| `MAX_JOB_HISTORY` | Limite de retenção de jobs no SQLite (padrão `50`) | Não |

## 3. Novo Armazenamento Local de Jobs (SQLite)

- **Arquivo:** `jobs.db` (em diretório local configurável, ex.: `output/jobs.db` ou `data/jobs.db`).
- **Tabela `jobs`:**
  - `job_id TEXT PRIMARY KEY`
  - `status TEXT NOT NULL` (`QUEUED`, `RUNNING`, `COMPLETED`, `FAILED`)
  - `created_at TEXT NOT NULL` (ISO 8601)
  - `updated_at TEXT NOT NULL` (ISO 8601)
  - `payload_json TEXT NOT NULL` (serialização completa de `gates`, `logs`, `result`, `error`, `idioma`)
- **Política de limpeza:** Após cada inserção/atualização, manter apenas os `50` registros mais recentes ordenados por `created_at DESC`.

## 4. Armazenamento Remoto RAG (Supabase + Qdrant)

- **Supabase Storage:** Armazena os documentos `.md` sanitizados por `doc_id` (sem persistência em `corpus/` local).
- **Qdrant Cloud:** Armazena pontos por `doc_id` com payload (`doc_id`, `tema`, `processo`, `tribunal`, `conteudo_resumo`) e vetor para busca semântica/textual.
