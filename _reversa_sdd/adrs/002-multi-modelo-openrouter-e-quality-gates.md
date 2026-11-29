# ADR-002: Orquestração Multi-Modelo via OpenRouter e Quality Gates Eliminatórios

- **Data:** 2026-11-11 / 2026-11-27 (commits `5fba3c4`, `105c5ff`, `e7033e9`)
- **Status:** Aceito (🟢 CONFIRMADO)

## Contexto
Diferentes etapas acadêmicas (problematização, revisão sistemática, metodologia, redação dialética e banca crítica) demandam perfis distintos de raciocínio e custo, além de controle de qualidade rigoroso antes da compilação final.

## Decisão
Centralizar chamadas LLM em `LlmClient` (`src/llm.py`) via OpenRouter com seleção de modelo por papel (`MODEL_SUPERVISOR`, `MODEL_WRITER`, `MODEL_LITERATURE`, `MODEL_METHODOLOGY`, `MODEL_DEFENSE`), tratamento automático de HTTP `402`, modo offline determinístico e governança por 6 Quality Gates (`ChiefAcademicReviewer`, corte `85.0`) com retentativa guiada por diretrizes (`AcademicPipelineOrchestrator`).

## Alternativas consideradas
- **Uso de LangGraph completo com múltiplos SDKs proprietários:** previsto inicialmente em `plan.md`, mas substituído por orquestrador assíncrono leve em Python puro + cliente único OpenRouter para reduzir acoplamento e complexidade de dependências.

## Consequências
- **Positivas:** Baixo acoplamento com provedores específicos, facilidade de troca de modelos via `.env` e execução determinística offline para testes.
- **Negativas:** Divergência documental com `specs/001-phd-articles-pipeline/plan.md` quanto ao uso de `langgraph`.
