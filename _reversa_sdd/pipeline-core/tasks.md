# `pipeline-core`, Tarefas de Implementação

> Sequência executável para reimplementar ou evoluir a unit `pipeline-core`. Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Pré-requisitos
- [ ] Python `>=3.11`, `pydantic>=2.6.0` e `python-dotenv>=1.0.0` instalados
- [ ] Unit `agents` e `clients-and-rag` disponíveis
- [ ] Variáveis de ambiente documentadas em `.env.example`

## Tarefas

- [ ] T-01, Definir enums e schemas Pydantic (`DocumentoAcademicoState`, `ParecerRevisaoGeralSchema`, `PrecedenteJudicialSchema`) com `@field_validator`
  - Origem no legado: `src/schemas.py:5-112`
  - Critério de pronto: `ParecerRevisaoGeralSchema` rejeita `autorizacao_avanco=True` quando `REJEITADO_EXIGE_REFATORACAO` ou `score < 85`
  - Confiança: 🟢

- [ ] T-02, Implementar `PipelineConfig` sem criação de diretórios no `import` e com `ensure_directories()` explícito
  - Origem no legado: `src/config.py:10-45`
  - Critério de pronto: Instanciar `PipelineConfig` em `tmp_path` não cria pastas até chamar `ensure_directories()`
  - Confiança: 🟢

- [ ] T-03, Implementar `domain_fallbacks.py` com isolamento de precedentes e referências por tema
  - Origem no legado: `src/domain_fallbacks.py:1-82`
  - Critério de pronto: Temas distintos não recebem precedentes da Lei Maria da Penha
  - Confiança: 🟢

- [ ] T-04, Implementar `AcademicPipelineOrchestrator` com `_executar_gate_com_retry` (Gates 1–5 + Gate 6)
  - Origem no legado: `src/orchestrator.py:22-174`
  - Critério de pronto: Gate reprovado executa retry guiado por diretrizes e notifica `RETRYING` antes de falhar
  - Confiança: 🟢

- [ ] T-05, Implementar `AcademicPaperImprover` com diagnóstico inicial, refatoração seccional e dossiê da banca
  - Origem no legado: `src/improver.py:23-337`
  - Critério de pronto: Gera `artigo_md_path` e `dossie_path` com comparativo de scores pré e pós-intervenção
  - Confiança: 🟢

## Tarefas de Teste

- [ ] TT-01, Validar schemas e regras de `ParecerRevisaoGeralSchema` em `tests/test_schemas.py`
- [ ] TT-02, Validar ausência de side-effect no `PipelineConfig` em `tests/test_epistemic_agent_and_config.py`
- [ ] TT-03, Validar fluxo completo e retry de Gate em `tests/test_orchestrator.py` e `tests/test_p2_refactors.py`
- [ ] TT-04, Validar fluxo completo de `AcademicPaperImprover` em `tests/test_improver.py`

## Ordem Sugerida
1. `T-01` e `T-02` formam a base de contratos e configuração.
2. `T-03` desacopla os fallbacks temáticos.
3. `T-04` e `T-05` integram agentes, clientes e exportação.

## Decisões Confirmadas para Evolução (🟢)
- 🟢 Remover o precedente fixo `REsp 1.845.234/SP` dentro de `AcademicPaperImprover` quando o servidor MCP responder com precedentes reais. (`questions.md#pergunta-2`)
