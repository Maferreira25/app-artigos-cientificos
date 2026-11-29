# `agents`, Tarefas de Implementação

> Sequência executável para reimplementar ou evoluir a unit `agents` (`src/agents/`). Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Pré-requisitos
- [ ] Contratos `DocumentoAcademicoState`, `ParecerRevisaoGeralSchema` e enums disponíveis em `src/schemas.py`
- [ ] Clientes `JurisprudenciaMcpClient`, `LlmClient`, `AcademicWebResearcher` e `RagStore` disponíveis
- [ ] Variáveis de modelo (`MODEL_SUPERVISOR`, `MODEL_LITERATURE`, `MODEL_METHODOLOGY`, `MODEL_WRITER`, `MODEL_DEFENSE`) configuradas em `.env` ou com padrão em `src/config.py`

## Tarefas

- [ ] T-01, Implementar `ChiefAcademicReviewer` com cálculo de `score_global` e avaliadores para Gates 1 a 6
  - Origem no legado: `src/agents/chief_academic_reviewer.py:13-309`
  - Critério de pronto: Gates 1–6 retornam `ParecerRevisaoGeralSchema` válido com `autorizacao_avanco` consistente ao limiar
  - Confiança: 🟢

- [ ] T-02, Implementar `EpistemicAgent` com consulta `mapear_overruling` e extração estruturada de `PROBLEMA`, `HIPÓTESE` e `MARCO TEÓRICO`
  - Origem no legado: `src/agents/epistemic_agent.py:11-99`
  - Critério de pronto: Resposta do LLM populada em `state` quando `>= 30` chars; fallback determinístico acionado em falha
  - Confiança: 🟢

- [ ] T-03, Implementar `LiteratureReviewAgent` integrando `AcademicWebResearcher`, MCP (`obter_linha_do_tempo`, `buscar_teses_vinculantes`) e `RagStore`
  - Origem no legado: `src/agents/literature_review_agent.py:11-129`
  - Critério de pronto: `state.precedentes_mcp`, `state.artigos_pesquisados_web` e `corpus/` atualizados sem contaminação temática
  - Confiança: 🟢

- [ ] T-04, Implementar `MethodologyAgent` com coleta jurimétrica sanitizada e conversão em prosa contínua
  - Origem no legado: `src/agents/methodology_agent.py:8-79`
  - Critério de pronto: `state.desenho_metodologico >= 80` chars e `state.dados_jurimetria` preenchido
  - Confiança: 🟢

- [ ] T-05, Implementar `SectionalWriterAgent` com geração modular de seções 1..4 em ordem canônica ABNT
  - Origem no legado: `src/agents/sectional_writer_agent.py:9-378`
  - Critério de pronto: Capítulos gerados iniciando em `1. Introdução`, sem vazamentos e com `<= 15%` de bullets
  - Confiança: 🟢

- [ ] T-06, Implementar `DefenseValidatorAgent` com auditoria regex anti-alucinação contra `RagStore`/`state.precedentes_mcp` e banca sintética
  - Origem no legado: `src/agents/defense_validator_agent.py:9-102`
  - Critério de pronto: Qualquer processo citado ausente do corpus retorna erro na lista de auditoria
  - Confiança: 🟢

## Tarefas de Teste

- [ ] TT-01, Testar aprovação e rejeição dos Gates 1–6 em `tests/test_reviewer_gates.py`
- [ ] TT-02, Testar extração LLM e fallback do `EpistemicAgent` em `tests/test_epistemic_agent_and_config.py`
- [ ] TT-03, Testar rejeição de citação não indexada no `DefenseValidatorAgent` em `tests/test_p2_refactors.py`

## Ordem Sugerida
1. `T-01` (`ChiefAcademicReviewer`) define os critérios de aceite que os demais agentes precisam satisfazer.
2. `T-02` a `T-05` podem ser implementados em paralelo após `T-01`.
3. `T-06` (`DefenseValidatorAgent`) depende do formato de capítulos de `T-05` e da indexação de `T-03`.

## Decisões Confirmadas para Evolução (🟢)
- 🟢 Evoluir `ChiefAcademicReviewer` de notas fixas binárias para **rubrica contínua**; se `< 85.0`, devolver para melhoria incremental nas 6 etapas (sem refazer do zero). (`questions.md#pergunta-1`)
