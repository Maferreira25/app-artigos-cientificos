# Dicionário de Dados — `app-artigos-cientificos`

> Gerado pelo **Archaeologist** (Reversa) | Fonte: `src/schemas.py`, `src/config.py`, `src/web_jobs.py` (🟢 CONFIRMADO).

## 1. Enums de Domínio (`src/schemas.py`)

### `GateAvaliadoEnum`
`GATE_1_EPISTEMICO`, `GATE_2_BIBLIOGRAFICO`, `GATE_3_METODOLOGICO`, `GATE_4_REDACAO_SECCIONAL`, `GATE_5_CITACOES_BANCA`, `GATE_6_HOMOLOGACAO_FINAL`

### `StatusDecisaoEnum`
`APROVADO`, `APROVADO_COM_RESSALVAS_MENORES`, `REJEITADO_EXIGE_REFATORACAO`, `BLOQUEIO_HUMAN_IN_THE_LOOP`

### `TipoDocumentoEnum`
`ARTIGO_CIENTIFICO`, `PROJETO_TESE`

---

## 2. Entidades e Schemas Pydantic

### `DocumentoAcademicoState` (`src/schemas.py`)
| Campo | Tipo | Obrigatório | Padrão |
|---|---|---|---|
| `titulo` | `str` | não | `""` |
| `tema` | `str` | não | `""` |
| `tipo_documento` | `TipoDocumentoEnum` | não | `ARTIGO_CIENTIFICO` |
| `autores` | `List[str]` | não | Lista padrão de 2 autores |
| `filiacoes` | `List[str]` | não | Lista padrão PUC |
| `resumo` | `str` | não | `""` |
| `palavras_chave` | `List[str]` | não | `[]` |
| `titulo_en` | `str` | não | `""` |
| `abstract` | `str` | não | `""` |
| `keywords` | `List[str]` | não | `[]` |
| `conclusao` | `str` | não | `""` |
| `problema_pesquisa` | `str` | não | `""` |
| `hipotese` | `str` | não | `""` |
| `marco_teorico` | `str` | não | `""` |
| `desenho_metodologico` | `str` | não | `""` |
| `dados_jurimetria` | `Dict[str, Any]` | não | `{}` |
| `precedentes_mcp` | `List[PrecedenteJudicialSchema]` | não | `[]` |
| `artigos_pesquisados_web` | `List[ArtigoCientificoPesquisadoSchema]` | não | `[]` |
| `estudos_empiricos_web` | `List[str]` | não | `[]` |
| `capitulos` | `Dict[str, str]` | não | `{}` |
| `pareceres_gates` | `Dict[str, ParecerRevisaoGeralSchema]` | não | `{}` |
| `gate_atual` | `GateAvaliadoEnum` | não | `GATE_1_EPISTEMICO` |
| `status_geral` | `str` | não | `"EM_ANDAMENTO"` |
| `refatoracao_pendente` | `bool` | não | `False` |

### `ParecerRevisaoGeralSchema` (`src/schemas.py`)
| Campo | Tipo | Obrigatório | Regra de Validação |
|---|---|---|---|
| `gate_avaliado` | `GateAvaliadoEnum` | sim | — |
| `agente_submetido` | `str` | sim | — |
| `status_decisao` | `StatusDecisaoEnum` | sim | — |
| `score_global` | `float` | sim | `0 <= score_global <= 100` |
| `scores_por_criterio` | `ScoresPorCriterioSchema` | sim | 4 sub-scores `0..100` |
| `diagnostico_critico` | `str` | sim | — |
| `diretrizes_refatoracao` | `List[DiretrizRefatoracaoSchema]` | não | `[]` |
| `autorizacao_avanco` | `bool` | sim | Proibido `True` se `REJEITADO_EXIGE_REFATORACAO` ou `score < 85` sem aprovação formal |

### `PrecedenteJudicialSchema` (`src/schemas.py`)
`tribunal` (`str`, obrig.), `processo` (`str`, obrig.), `relator` (`str`, obrig.), `data_julgamento` (`str`, obrig.), `ementa` (`str`, obrig.), `trecho_fundamentacao` (`Optional[str]`), `link_oficial` (`Optional[str]`).

### `ArtigoCientificoPesquisadoSchema` (`src/schemas.py`)
`titulo` (`str`, obrig.), `autores` (`str`, obrig.), `ano` (`Optional[str]`), `periodico_ou_repositorio` (`str`, obrig.), `doi_ou_url` (`Optional[str]`), `resumo_doutrinario` (`Optional[str]`), `fonte_pesquisa` (`str`, padrão `"openalex"`).

### `GeneratePaperRequest` (`src/web_jobs.py`)
`titulo` (`str`, `min_length=5`), `tema` (`str`, `min_length=5`), `tipo_documento` (`TipoDocumentoEnum`), `recorte_tematico` (`Optional[str]`), `threshold` (`float`, `50.0..100.0`, padrão `85.0`), `gerar_pdf` (`bool`, `True`), `gerar_docx` (`bool`, `True`).

---

## 3. Configuração por Ambiente (`src/config.py`)
`MCP_URL` / `MCP_SERVER_URL` / `JURISPRUDENCIA_MCP_URL`, `MCP_BEARER_TOKEN`, `MCP_TIMEOUT` (`10.0`), `APPROVAL_THRESHOLD` (`85.0`), `CORPUS_DIR` (`corpus`), `DRAFTS_DIR` (`drafts`), `OUTPUT_DIR` (`output`), `TEMPLATES_DIR` (`templates`), `LLM_PROVIDER` (`openrouter`), `OPENROUTER_API_KEY`, `MODEL_SUPERVISOR`, `MODEL_WRITER`, `MODEL_LITERATURE`, `MODEL_METHODOLOGY`, `MODEL_DEFENSE` (padrão `deepseek/deepseek-chat`).
