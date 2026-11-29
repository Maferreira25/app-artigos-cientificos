# `agents`, Design Técnico

> Design técnico da unit `agents` (`src/agents/`). Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Interface

| Símbolo | Assinatura | Retorno | Observação |
|---|---|---|---|
| `ChiefAcademicReviewer.__init__` | `(threshold: float = 85.0)` | `None` | Limiar eliminatório configurável 🟢 |
| `ChiefAcademicReviewer.avaliar_gate_1_epistemico` | `(state: DocumentoAcademicoState)` | `ParecerRevisaoGeralSchema` | Valida problema e hipótese (`>= 30` chars) 🟢 |
| `ChiefAcademicReviewer.avaliar_gate_2_bibliografico` | `(state: DocumentoAcademicoState)` | `ParecerRevisaoGeralSchema` | Valida marco teórico (`>= 100`) e `precedentes_mcp` 🟢 |
| `ChiefAcademicReviewer.avaliar_gate_3_metodologico` | `(state: DocumentoAcademicoState)` | `ParecerRevisaoGeralSchema` | Valida `desenho_metodologico` (`>= 80`) 🟢 |
| `ChiefAcademicReviewer.avaliar_gate_4_redacao_seccional` | `(state: DocumentoAcademicoState)` | `ParecerRevisaoGeralSchema` | Valida capítulos, vazamentos, bullets e ordem 🟢 |
| `ChiefAcademicReviewer.avaliar_gate_5_citacoes_banca` | `(state: DocumentoAcademicoState, audit_erros: List[str] = None)` | `ParecerRevisaoGeralSchema` | Valida lista de erros anti-alucinação 🟢 |
| `ChiefAcademicReviewer.avaliar_gate_6_homologacao_final` | `(state: DocumentoAcademicoState)` | `ParecerRevisaoGeralSchema` | Confirma Gates 1–5 e higiene global 🟢 |
| `EpistemicAgent.formular_problema_e_hipotese` | `(state: DocumentoAcademicoState, tema: str, recorte_tematico: Optional[str] = None)` | `Coroutine[DocumentoAcademicoState]` | Consulta `mapear_overruling` e sintetiza via LLM 🟢 |
| `LiteratureReviewAgent.conduzir_revisao_bibliografica` | `(state: DocumentoAcademicoState)` | `Coroutine[DocumentoAcademicoState]` | Pesquisa web + MCP + indexação `RagStore` 🟢 |
| `MethodologyAgent.definir_metodologia` | `(state: DocumentoAcademicoState)` | `Coroutine[DocumentoAcademicoState]` | Consulta jurimetria MCP + prosa contínua 🟢 |
| `SectionalWriterAgent.redigir_secoes` | `(state: DocumentoAcademicoState)` | `Coroutine[DocumentoAcademicoState]` | Redige seções 1..4 em ordem canônica 🟢 |
| `DefenseValidatorAgent.auditar_citacoes_contra_corpus` | `(state: DocumentoAcademicoState)` | `List[str]` | Regex de processos vs. `RagStore` e `precedentes_mcp` 🟢 |
| `DefenseValidatorAgent.submeter_a_banca_sintetica` | `(state: DocumentoAcademicoState)` | `Coroutine[Tuple[List[str], str]]` | Auditoria + `analisar_tese_juridica` + LLM 🟢 |

## Fluxo Principal
1. Cada agente especialista recebe `DocumentoAcademicoState`, consulta fontes externas (`JurisprudenciaMcpClient`, `AcademicWebResearcher`) e/ou `LlmClient`, e devolve o `state` enriquecido. (`src/agents/*.py`) 🟢
2. `ChiefAcademicReviewer` inspeciona o `state` após cada etapa via `avaliar_gate_N_*`, calcula os 4 sub-scores e emite `ParecerRevisaoGeralSchema`. (`src/agents/chief_academic_reviewer.py`) 🟢
3. O resultado determina se o pipeline avança, retenta com diretrizes ou interrompe. (`src/orchestrator.py`) 🟢

## Fluxos Alternativos
- **Modo offline ou falha de LLM:** Todos os 5 agentes especialistas capturam exceções na chamada `self.llm_client.generate(...)`, registram warning via `logging` e preenchem conteúdo determinístico mínimo válido para o Gate correspondente. 🟢
- **Falha parcial no MCP ou Web:** `LiteratureReviewAgent`, `EpistemicAgent`, `MethodologyAgent` e `DefenseValidatorAgent` degradam graciosamente usando `src/domain_fallbacks.py` ou mensagens de contingência. 🟢

## Dependências
- `src/schemas.py` — contratos `DocumentoAcademicoState` e `ParecerRevisaoGeralSchema`.
- `src/mcp_client.py` — consultas JSON-RPC 2.0 de precedentes, overruling, linha do tempo e jurimetria.
- `src/llm.py` — geração de texto via OpenRouter.
- `src/rag_store.py` — persistência e consulta de precedentes indexados em `corpus/`.
- `src/sanitizer.py` — `verificar_vazamentos`, `calcular_proporcao_bullets`, `sanitizar_texto_academico`.
- `src/domain_fallbacks.py` — precedentes de fallback contextualizados por tema.

## Decisões de Design Identificadas

| Decisão | Evidência no código | Confiança |
|---|---|---|
| Avaliação determinística baseada em regras objetivas nos Gates 1–6 (sem custo extra de LLM) | `src/agents/chief_academic_reviewer.py:57-309` | 🟢 |
| Extração estruturada por regex (`_extrair_secao_epistemica`) com fallback se `< 30` chars | `src/agents/epistemic_agent.py:11-20,70-79` | 🟢 |
| Auditoria anti-alucinação estrita contra `RagStore` e `state.precedentes_mcp` (sem whitelist fixa) | `src/agents/defense_validator_agent.py:36-45` | 🟢 |

## Estado Interno
Os agentes são **stateless** entre execuções; todo o estado mutável da tese/artigo trafega exclusivamente em `DocumentoAcademicoState`. (`src/schemas.py:80-112`) 🟢

## Observabilidade
- `EpistemicAgent` emite `logger.warning(...)` quando o fallback determinístico é acionado (`src/agents/epistemic_agent.py:81`). 🟢
- Os pareceres de cada Gate carregam `diagnostico_critico` e `diretrizes_refatoracao` estruturados. 🟢

## Riscos e Lacunas
- 🟢 `SectionalWriterAgent` mantém blocos extensos de prosa de fallback temático para *Lei Maria da Penha* quando offline (`src/agents/sectional_writer_agent.py:66-188`). [Revisão: confirmado no código]
- 🟢 **Decisão do Stakeholder [Revisão]:** As rubricas de pontuação em `ChiefAcademicReviewer` devem evoluir de notas fixas binárias para **graduação contínua**; quando a nota ficar abaixo de `85.0` (8,5), o fluxo deve devolver o manuscrito para **melhoria incremental** nas 6 etapas (sem refazer do zero). (`questions.md#pergunta-1`)
