# Adendo: Evolução Pós-Revisão (Qualidade Contínua, Acervo em Nuvem, Bilíngue PT/ES e Persistência Local)

> Identificador: `001-evolucao-pos-revisao`
> Data: `2026-11-28`
> Cenário: `legado`

## Vigência

Vigente desde 2026-11-28.

## Resumo da entrega

Feature entregue em ciclo forward (`16` de `16` ações concluídas) para evoluir o pipeline acadêmico local: substituição de notas fixas por rubrica contínua com ciclo incremental de até `3` iterações abaixo de `85.0`, remoção do precedente fixo `REsp 1.845.234/SP` quando o MCP retorna precedentes reais, migração do `RagStore` para **Supabase Storage + Qdrant Cloud** (sem banco local), suporte bilíngue **Português e Espanhol** com tradução via `POST /api/translate` e persistência de jobs em SQLite local (últimos `50` registros).

## Impacto por artefato da extração

| Artefato | Seção | Tipo de impacto | Delta |
|---|---|---|---|
| `_reversa_sdd/domain.md` | `rn-02` | `regra-alterada` | A avaliação dos Quality Gates agora usa pontuação contínua `0.0–100.0` e devolve o manuscrito para até 3 ciclos incrementais se `< 85.0` (ver `legacy-impact.md` da feature). |
| `_reversa_sdd/architecture.md` | `1-visão-geral` / `clients-and-rag` | `delta-de-contrato-externo` | `RagStore` (`src/rag_store.py`) passou a operar contra Supabase Storage e Qdrant Cloud via `httpx`, sem banco local em modo padrão. |
| `_reversa_sdd/architecture.md` | `pipeline-core` (`improver.py`) | `regra-alterada` | `AcademicPaperImprover` extrai precedentes reais do MCP e não injeta mais o protótipo `REsp 1.845.234/SP`. |
| `_reversa_sdd/architecture.md` | `export-and-import` / `agents` | `regra-nova` | Adicionado campo `idioma` (`pt` \| `es`), pré-textuais bilíngues e tradução PT↔ES (`SectionalWriterAgent.traduzir_manuscrito`). |
| `_reversa_sdd/architecture.md` | `web-and-cli` (`web_jobs.py`, `web.py`) | `delta-de-contrato-externo` | `JobRepository` persiste jobs em SQLite local (máx. 50) e `web.py` expõe `POST /api/translate` e `idioma` na SPA. |

## Regras sob vigilância

- `W001`, `W002`, `W003`, `W004`, `W005` — definidas em `_reversa_forward/001-evolucao-pos-revisao/regression-watch.md`.

## Fontes

- `_reversa_forward/001-evolucao-pos-revisao/legacy-impact.md`
- `_reversa_forward/001-evolucao-pos-revisao/regression-watch.md`
- `_reversa_forward/001-evolucao-pos-revisao/requirements.md`
- `_reversa_forward/001-evolucao-pos-revisao/progress.jsonl`
