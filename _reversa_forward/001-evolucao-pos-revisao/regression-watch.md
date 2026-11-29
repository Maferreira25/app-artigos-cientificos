# Regression Watch: 001-evolucao-pos-revisao

> Monitoramento de invariantes para futuras re-extrações (`/reversa`).

| ID | Origem (arquivo, seção) | Regra esperada após mudança | Tipo de verificação | Sinal de violação |
|---|---|---|---|---|
| W001 | `_reversa_sdd/domain.md#rn-02` | `ChiefAcademicReviewer` calcula notas contínuas `0.0–100.0` e `AcademicPipelineOrchestrator` executa até 3 ciclos incrementais se `< 85.0` | `redação` | Retorno de notas fixas binárias ou ausência de loop de refinamento |
| W002 | `_reversa_sdd/pipeline-core/design.md` | `AcademicPaperImprover` não injeta `REsp 1.845.234/SP` quando o MCP retorna precedentes reais | `ausência` | Presença de hardcode `REsp 1.845.234/SP` fora de fallbacks offline |
| W003 | `_reversa_sdd/clients-and-rag/design.md` | `RagStore` em modo padrão opera via Supabase Storage + Qdrant Cloud sem criar banco local | `presença` | Criação/leitura obrigatória de `corpus/` local em modo padrão |
| W004 | `_reversa_sdd/web-and-cli/design.md` | `JobRepository` persiste jobs em SQLite local mantendo apenas os últimos 50 registros | `presença` | `JOBS_STORE` puramente em memória ou ausência de poda para 50 jobs |
| W005 | `_reversa_sdd/export-and-import/design.md` | Sistema suporta idioma `pt` e `es` nos prompts, pré-textuais ABNT e endpoint `/api/translate` | `presença` | Ausência de parâmetro `idioma` ou rota `/api/translate` |

## Histórico de re-extrações

<!-- Preenchido automaticamente pelo /reversa em re-extrações futuras -->

## Arquivadas

<!-- Itens arquivados após 3 vereditos verdes consecutivos -->
