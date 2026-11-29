# `pipeline-core`, Design Técnico

> Design técnico da unit `pipeline-core` (`src/orchestrator.py`, `src/improver.py`, `src/schemas.py`, `src/config.py`, `src/domain_fallbacks.py`). Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Interface

| Símbolo | Assinatura | Retorno | Observação |
|---|---|---|---|
| `AcademicPipelineOrchestrator.__init__` | `(mcp_client=None, rag_store=None, llm_client=None, threshold=85.0, max_gate_retries=1)` | `None` | Permite injeção de mocks/clientes 🟢 |
| `AcademicPipelineOrchestrator.executar_pipeline_completo` | `(titulo: str, tema: str, progress_callback=None, tipo_documento=ARTIGO_CIENTIFICO)` | `Coroutine[DocumentoAcademicoState]` | Executa Gates 1..6 em sequência 🟢 |
| `AcademicPaperImprover.__init__` | `(mcp_client=None, rag_store=None, llm_client=None, threshold=85.0)` | `None` | Instancia `Importer` e `Exporter` 🟢 |
| `AcademicPaperImprover.aprimorar_paper` | `(caminho_arquivo, titulo_customizado=None, progress_callback=None, gerar_pdf=True, gerar_docx=True, tipo_documento=ARTIGO_CIENTIFICO)` | `Coroutine[Tuple[DocumentoAcademicoState, Dict]]` | Diagnóstico, refatoração e dossiê 🟢 |
| `PipelineConfig.ensure_directories` | `()` | `None` | Cria `corpus/`, `drafts/`, `output/`, `templates/` 🟢 |
| `obter_precedentes_fallback_por_tema` | `(tema: str)` | `List[PrecedenteJudicialSchema]` | Catálogo isolado por tema 🟢 |
| `obter_referencias_base_por_tema` | `(tema: str)` | `List[str]` | Referências ABNT base por tema 🟢 |

## Fluxo Principal
1. `AcademicPipelineOrchestrator.executar_pipeline_completo` inicializa `DocumentoAcademicoState` e percorre a lista `gates` (1 a 5) via `_executar_gate_com_retry`. (`src/orchestrator.py:55-157`) 🟢
2. Ao aprovar os Gates 1–5, executa o Gate 6 (`avaliar_gate_6_homologacao_final`) e define `status_geral = "HOMOLOGADO_SUCESSO"`. (`src/orchestrator.py:159-174`) 🟢
3. No fluxo alternativo `AcademicPaperImprover.aprimorar_paper`: ingere o arquivo via `AcademicPaperImporter`, audita Gates 1/4/5 iniciais, consulta `buscar_teses_vinculantes`, refatora seções `>= 50` chars via LLM, reavalia Gates 1–6 e exporta artigo + dossiê. (`src/improver.py:42-337`) 🟢

## Fluxos Alternativos
- **Reprovação em Gate (1 a 5):** `_executar_gate_com_retry` concatena `diretrizes_refatoracao`, notifica `RETRYING` e reexecuta o Gate até `max_gate_retries` vezes antes de marcar `REPROVADO_GATE_N`. (`src/orchestrator.py:72-96`) 🟢
- **Erro na refatoração de seção (`improver.py`):** Mantém o texto original da seção e registra warning no logger. (`src/improver.py:213-216`) 🟢

## Dependências
- `src/agents/*` — executores e `ChiefAcademicReviewer`.
- `src/mcp_client.py`, `src/rag_store.py`, `src/llm.py`, `src/web_researcher.py` — clientes e armazenamento.
- `src/importer.py`, `src/exporter.py` — usados diretamente por `AcademicPaperImprover`.

## Decisões de Design Identificadas

| Decisão | Evidência no código | Confiança |
|---|---|---|
| Máquina de estados em Python puro assíncrono com helper `_executar_gate_com_retry` (em vez de LangGraph) | `src/orchestrator.py:55-157` | 🟢 |
| Remoção de `ensure_directories()` do import de `config.py` para inicialização explícita na CLI/Web | `src/config.py:45`, `src/cli.py:19-21`, `src/web.py:34-37` | 🟢 |
| Catálogo `domain_fallbacks.py` separado dos agentes para evitar vazamento temático | `src/domain_fallbacks.py:1-82` | 🟢 |

## Estado Interno
- `DocumentoAcademicoState` concentra todo o estado do documento em execução. 🟢
- `PipelineConfig` é instanciado como singleton `config` em `src/config.py:45` sem I/O no import. 🟢

## Observabilidade
- `logger = logging.getLogger(__name__)` em `orchestrator.py` e `improver.py` emite eventos de início, retry e falhas, enquanto `_notify` envia payloads estruturados para `progress_callback` (usado pela interface web). 🟢

## Riscos e Lacunas
- 🟢 `AcademicPaperImprover` instancia `AcademicPaperImporter()` e `AcademicExporter()` internamente no `__init__` (`src/improver.py:40-41`), dificultando substituição via DI em testes unitários puros. [Revisão: confirmado no código]
- 🟢 **Decisão do Stakeholder [Revisão]:** O precedente fixo `REsp 1.845.234/SP` em `AcademicPaperImprover` (`src/improver.py:128-136`) é resquício de protótipo e deve ser removido quando o servidor MCP responder com precedentes reais. (`questions.md#pergunta-2`)
