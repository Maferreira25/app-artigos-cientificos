# Legacy Impact: Evolução Pós-Revisão

> Identificador: `001-evolucao-pos-revisao`
> Data: `2026-11-28`
> Política de edição do legado: `allowLegacyEdits: true`, `allowedPaths: ["pyproject.toml", "src/**", "tests/**"]`

## 1. Arquivos Afetados

| Arquivo afetado | Componente | Tipo | Severidade | Justificativa |
|---|---|---|---|---|
| `src/schemas.py` | `pipeline-core` | `delta-de-dados` | MEDIUM | Adição de `idioma` (`pt` \| `es`) e `ciclos_refinamento` em `DocumentoAcademicoState` |
| `src/config.py` | `pipeline-core` | `delta-de-dados` | MEDIUM | Variáveis `SUPABASE_*`, `QDRANT_*`, `JOBS_DB_PATH` e `MAX_JOB_HISTORY=50` |
| `src/rag_store.py` | `clients-and-rag` | `delta-de-contrato-externo` | HIGH | Migração do armazenamento padrão para Supabase Storage + Qdrant Cloud sem banco local |
| `src/agents/chief_academic_reviewer.py` | `agents` | `regra-alterada` | HIGH | Rubrica contínua `0.0–100.0` nos Gates 1–6 |
| `src/orchestrator.py` | `pipeline-core` | `regra-alterada` | HIGH | Loop de melhoria incremental (máx. 3 ciclos) quando score `< 85.0` |
| `src/improver.py` | `pipeline-core` | `regra-alterada` | MEDIUM | Remoção do precedente fixo `REsp 1.845.234/SP` quando MCP retornar precedentes reais |
| `src/agents/sectional_writer_agent.py` | `agents` | `regra-nova` | MEDIUM | Suporte a `idioma` (`pt`/`es`) e método `traduzir_manuscrito` |
| `src/export_renderers/markdown_utils.py`, `__init__.py`, `src/exporter.py` | `export-and-import` | `regra-nova` | MEDIUM | Rótulos e ordenação canônica bilíngues PT/ES |
| `src/web_jobs.py` | `web-and-cli` | `regra-nova` | HIGH | Persistência SQLite (`JobRepository`) com retenção dos últimos 50 jobs |
| `src/web.py`, `src/static/index.html` | `web-and-cli` | `delta-de-contrato-externo` | MEDIUM | Seletor de idioma PT/ES, endpoint `POST /api/translate` e resiliência em `/api/config` |

## 2. Diff Conceitual por Componente

- **`pipeline-core`:** O estado central passou a carregar `idioma` e `ciclos_refinamento`. O orquestrador agora devolve o manuscrito para melhoria incremental (até 3 ciclos) caso o score final fique abaixo de `85.0`, e o `AcademicPaperImprover` consome precedentes reais do MCP sem injetar `REsp 1.845.234/SP`.
- **`agents`:** `ChiefAcademicReviewer` substituiu notas binárias por cálculo contínuo proporcional à densidade e higiene do texto; `SectionalWriterAgent` passou a gerar em PT ou ES e traduzir entre ambos.
- **`clients-and-rag`:** `RagStore` opera por padrão contra Supabase Storage + Qdrant Cloud via `httpx`, sem criar banco de dados local.
- **`export-and-import`:** `AcademicExporter` e `markdown_utils.py` parametrizam títulos e pré-textuais para PT e ES.
- **`web-and-cli`:** `JobRepository` persiste jobs em SQLite local podando para os 50 mais recentes; a API e a SPA expõem seleção de idioma e tradução.

## 3. Regras Preservadas (🟢 de `_reversa_sdd/domain.md`)

- **RN-01:** `autorizacao_avanco` continua bloqueado quando `status_decisao == REJEITADO_EXIGE_REFATORACAO` ou `score_global < 85.0` sem aprovação formal.
- **RN-03:** Exigência de `>= 150` chars por seção, zero vazamentos, `<= 15%` bullets e início pela Introdução (agora aceitando também *Introducción* em ES).
- **RN-04:** Auditoria estrita de citações de processos contra `RagStore` e `state.precedentes_mcp`.
- **RN-05:** Gate 6 só homologa com Gates 1–5 aprovados e texto limpo.
- **RN-06 a RN-12:** Fallbacks MCP/OpenRouter (`402`), ordenação ABNT, proteção contra path traversal e limites de upload preservados.

## 4. Regras Modificadas

- **RN-02 (`_reversa_sdd/domain.md`):** Pontuação dos Gates passa de notas fixas binárias para rubrica contínua `0.0–100.0`, com devolução incremental (até 3 ciclos) abaixo de `85.0`.
- **Acervo RAG (`_reversa_sdd/clients-and-rag/`):** Substituição do armazenamento local em disco (`corpus/`) por Supabase Storage + Qdrant Cloud.
- **Persistência Web (`_reversa_sdd/web-and-cli/`):** `JOBS_STORE` passa a persistir em SQLite local com retenção automática dos últimos 50 jobs.
- **Suporte Bilíngue (`_reversa_sdd/export-and-import/`):** Geração, pré-textuais e tradução em Português e Espanhol.
