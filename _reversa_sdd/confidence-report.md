# Relatório de Confiança — app-artigos-cientificos

> Gerado pelo Revisor em 2026-11-28

---

## Resumo Geral

| Nível | Quantidade | Percentual |
|-------|-----------|------------|
| 🟢 CONFIRMADO | 221 | 99.5% |
| 🟡 INFERIDO   | 1 | 0.5% |
| 🔴 LACUNA     | 0 | 0.0% |
| **Total**     | 222 | 100% |

**Confiança geral:** **99.8%** (soma de 🟢 + metade dos 🟡)

---

## Por Spec

| Spec | 🟢 | 🟡 | 🔴 | Confiança |
|------|----|----|-----|-----------|
| `agents/requirements.md` | 21 | 0 | 0 | 100% |
| `agents/design.md` | 26 | 0 | 0 | 100% |
| `agents/tasks.md` | 8 | 0 | 0 | 100% |
| `pipeline-core/requirements.md` | 16 | 0 | 0 | 100% |
| `pipeline-core/design.md` | 20 | 0 | 0 | 100% |
| `pipeline-core/tasks.md` | 7 | 0 | 0 | 100% |
| `clients-and-rag/requirements.md` | 17 | 0 | 0 | 100% |
| `clients-and-rag/design.md` | 17 | 1 | 0 | 97% |
| `clients-and-rag/tasks.md` | 7 | 0 | 0 | 100% |
| `clients-and-rag/contracts.md` | 9 | 0 | 0 | 100% |
| `export-and-import/requirements.md` | 16 | 0 | 0 | 100% |
| `export-and-import/design.md` | 16 | 0 | 0 | 100% |
| `export-and-import/tasks.md` | 7 | 0 | 0 | 100% |
| `web-and-cli/requirements.md` | 13 | 0 | 0 | 100% |
| `web-and-cli/design.md` | 10 | 0 | 0 | 100% |
| `web-and-cli/tasks.md` | 6 | 0 | 0 | 100% |
| `web-and-cli/contracts.md` | 5 | 0 | 0 | 100% |

---

## Lacunas Pendentes 🔴

Nenhuma lacuna 🔴 pendente — todas as 6 perguntas levantadas em `questions.md` foram respondidas e incorporadas às specs.

---

## Recomendações

- [ ] Iniciar ciclo forward (`/reversa-requirements` → `/reversa-plan` → `/reversa-coding`) para implementar as evoluções confirmadas pelo stakeholder:
  1. Rubrica contínua no `ChiefAcademicReviewer` com loop de melhoria incremental nas 6 etapas quando `< 85.0`.
  2. Remoção do precedente fixo `REsp 1.845.234/SP` em `src/improver.py` quando o MCP responder com precedentes reais.
  3. Migração do `RagStore` para **Supabase Storage** + **Qdrant Cloud** (com credenciais no `.env`).
  4. Suporte bilíngue **Português e Espanhol** na geração/exportação local.
  5. Persistência de `JOBS_STORE` em disco (SQLite/arquivo) com limpeza automática de jobs antigos.

---

## Histórico de Reclassificações

| De | Para | Afirmação | Evidência |
|----|------|-----------|-----------|
| 🟡 | 🟢 | `SectionalWriterAgent` mantém blocos de fallback temático para Lei Maria da Penha | `src/agents/sectional_writer_agent.py:66-188` |
| 🟡 | 🟢 | `AcademicPaperImprover` instancia `Importer` e `Exporter` no `__init__` | `src/improver.py:40-41` |
| 🟡 | 🟢 | `RagStore.verificar_citacao_no_corpus` lê `*.md` sequencialmente (O(N)) | `src/rag_store.py:98-102` |
| 🟡 | 🟢 | Fallback PDF 1.4 nativo usa `cp1252` / `WinAnsiEncoding` | `src/export_renderers/pdf_renderer.py:66,79,285-287` |
| 🟡 | 🟢 | `src/static/index.html` coberto em `code-spec-matrix.md` (`escapeHtml`, `role="dialog"`, polling) | `src/static/index.html:1637,1662,1900,1986` |
| 🔴 | 🟢 | Rubrica contínua com devolução incremental abaixo de `85.0` | `questions.md#pergunta-1` (validação stakeholder) |
| 🔴 | 🟢 | Remoção do precedente fixo `REsp 1.845.234/SP` quando MCP responder | `questions.md#pergunta-2` (validação stakeholder) |
| 🔴 | 🟢 | Migração do acervo para Supabase Storage + Qdrant Cloud | `questions.md#pergunta-3` (validação stakeholder) |
| 🔴 | 🟢 | Execução local portátil com suporte a Português e Espanhol | `questions.md#pergunta-4` (validação stakeholder) |
| 🔴 | 🟢 | Persistência de jobs em disco (SQLite/arquivo) com limpeza automática | `questions.md#pergunta-5` (validação stakeholder) |
| 🔴 | 🟢 | Ausência de autenticação HTTP aceita por uso estritamente pessoal e local | `questions.md#pergunta-6` (validação stakeholder) |
