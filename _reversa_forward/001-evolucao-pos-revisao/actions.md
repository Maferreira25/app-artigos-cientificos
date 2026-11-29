# Actions: Evolução Pós-Revisão (Qualidade Contínua, Acervo em Nuvem, Bilíngue PT/ES e Persistência Local)

> Identificador: `001-evolucao-pos-revisao`
> Data: `2026-11-28`
> Roadmap: `_reversa_forward/001-evolucao-pos-revisao/roadmap.md`

## Resumo

| Métrica | Valor |
|---------|-------|
| Total de ações | 16 |
| Paralelizáveis (`[//]`) | 9 |
| Maior cadeia de dependência | 6 |

## Fase 1, Preparação

| ID | Descrição | Dependências | Paralelismo | Arquivo alvo | Confidência | Status |
|----|-----------|--------------|-------------|--------------|-------------|--------|
| T001 | Configurar `.env` com credenciais Supabase/Qdrant e atualizar `.env.example` sem segredos | - | `[//]` | `.env` | 🟢 | `[X]` |
| T002 | Adicionar campos `idioma` (`pt` \| `es`) e `ciclos_refinamento` em `DocumentoAcademicoState` | - | `[//]` | `src/schemas.py` | 🟢 | `[X]` |
| T003 | Carregar `SUPABASE_*`, `QDRANT_*` e `MAX_JOB_HISTORY=50` em `PipelineConfig` | - | `[//]` | `src/config.py` | 🟢 | `[X]` |

## Fase 2, Testes

| ID | Descrição | Dependências | Paralelismo | Arquivo alvo | Confidência | Status |
|----|-----------|--------------|-------------|--------------|-------------|--------|
| T004 | Criar testes para `RagStore` remoto (Supabase Storage + Qdrant Cloud) e erro sem credenciais | T003 | `[//]` | `tests/test_rag_remote.py` | 🟢 | `[X]` |
| T005 | Criar testes para pontuação contínua (`< 85.0` → até 3 ciclos incrementais) e remoção de `REsp 1.845.234/SP` | T002 | `[//]` | `tests/test_continuous_scoring_and_improver.py` | 🟢 | `[X]` |
| T006 | Criar testes para persistência SQLite de jobs (retenção de 50), suporte `pt`/`es` e `/api/translate` | T002, T003 | `[//]` | `tests/test_bilingual_and_jobs_db.py` | 🟢 | `[X]` |

## Fase 3, Núcleo

| ID | Descrição | Dependências | Paralelismo | Arquivo alvo | Confidência | Status |
|----|-----------|--------------|-------------|--------------|-------------|--------|
| T007 | Migrar `RagStore` para Supabase Storage + Qdrant Cloud via `httpx` sem banco local | T003, T004 | - | `src/rag_store.py` | 🟢 | `[X]` |
| T008 | Atualizar `ChiefAcademicReviewer` para calcular rubrica contínua `0.0–100.0` nos Gates 1–6 | T002, T005 | `[//]` | `src/agents/chief_academic_reviewer.py` | 🟢 | `[X]` |
| T009 | Atualizar `AcademicPipelineOrchestrator` com ciclo de melhoria incremental (máx. 3x) quando `< 85.0` | T008 | - | `src/orchestrator.py` | 🟢 | `[X]` |
| T010 | Remover precedente fixo `REsp 1.845.234/SP` em `AcademicPaperImprover` quando MCP retornar precedentes reais | T005, T007 | - | `src/improver.py` | 🟢 | `[X]` |
| T011 | Parametrizar `idioma` (`pt`/`es`) nos prompts dos agentes e implementar tradução PT↔ES | T002 | - | `src/agents/sectional_writer_agent.py` | 🟢 | `[X]` |
| T012 | Suportar cabeçalhos e pré-textuais ABNT em Português e Espanhol na exportação | T002 | `[//]` | `src/export_renderers/markdown_utils.py` | 🟢 | `[X]` |

## Fase 4, Integração

| ID | Descrição | Dependências | Paralelismo | Arquivo alvo | Confidência | Status |
|----|-----------|--------------|-------------|--------------|-------------|--------|
| T013 | Substituir `JOBS_STORE` em memória por repositório SQLite local com poda automática dos últimos 50 jobs | T003, T006 | - | `src/web_jobs.py` | 🟢 | `[X]` |
| T014 | Expor `idioma` em `/api/generate`, `/api/improve`, `src/cli.py` e criar endpoint `POST /api/translate` | T011, T012, T013 | - | `src/web.py` | 🟢 | `[X]` |
| T015 | Adicionar seletor de idioma (`pt`/`es`) e opção de tradução na interface SPA | T014 | - | `src/static/index.html` | 🟢 | `[X]` |

## Fase 5, Polimento

| ID | Descrição | Dependências | Paralelismo | Arquivo alvo | Confidência | Status |
|----|-----------|--------------|-------------|--------------|-------------|--------|
| T016 | Atualizar logs de configuração remota/idioma e documentação de uso local portátil | T014, T015 | `[//]` | `README.md` | 🟢 | `[X]` |

## Notas de execução

<!-- Reservado para /reversa-coding -->

## Histórico de alterações

| Data | Alteração | Autor |
|------|-----------|-------|
| 2026-11-28 | Versão inicial gerada por `/reversa-to-do` | reversa |
