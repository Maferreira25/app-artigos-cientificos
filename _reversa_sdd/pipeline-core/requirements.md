# `pipeline-core`

> Contrato de requisitos da unit `pipeline-core` (`src/orchestrator.py`, `src/improver.py`, `src/schemas.py`, `src/config.py`, `src/domain_fallbacks.py`). Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Visão Geral
Define os contratos de dados (`DocumentoAcademicoState`, `ParecerRevisaoGeralSchema`), a configuração por ambiente (`PipelineConfig`), o catálogo de fallbacks temáticos e os dois fluxos principais de orquestração: geração completa (`AcademicPipelineOrchestrator`) e elevação de papers existentes (`AcademicPaperImprover`).

## Responsabilidades
- Manter os schemas Pydantic v2, enums de domínio e invariantes de validação (`src/schemas.py`). 🟢
- Carregar variáveis de `.env`/ambiente sem efeitos colaterais no `import` e prover `ensure_directories()` (`src/config.py`). 🟢
- Orquestrar os Gates 1 a 6 com retentativa guiada por diretrizes (`AcademicPipelineOrchestrator`). 🟢
- Diagnosticar, enriquecer via MCP/RAG, refatorar seções e gerar dossiê da banca para manuscritos existentes (`AcademicPaperImprover`). 🟢
- Isolar precedentes e referências de fallback por tema (`src/domain_fallbacks.py`). 🟢

## Regras de Negócio
- `ParecerRevisaoGeralSchema` impede `autorizacao_avanco = True` quando `status_decisao == REJEITADO_EXIGE_REFATORACAO` ou `score_global < 85.0` sem aprovação formal. (`src/schemas.py:65-74`) 🟢
- Gates 1–5 executam até `max_gate_retries` (padrão `1`) retentativa guiada por `diretrizes_refatoracao`; se persistir reprovação, o pipeline encerra com `REPROVADO_GATE_N` e `refatoracao_pendente = True`. (`src/orchestrator.py:55-96`) 🟢
- No fluxo `improve`, seções `< 50` caracteres são mantidas sem chamada LLM; seções `>= 50` caracteres são refatoradas e o resultado gera o artigo consolidado e o Dossiê da Banca. (`src/improver.py:169-337`) 🟢
- Fallbacks da *Lei Maria da Penha* só são retornados quando o tema contém palavras-chave de violência/gênero. (`src/domain_fallbacks.py:8-42`) 🟢

## Requisitos Funcionais

| ID | Requisito | Prioridade | Critério de Aceite |
|---|---|---|---|
| RF-01 | Executar pipeline completo pelos Gates 1 a 6 com callback de progresso | Must | Retorna `DocumentoAcademicoState` com `HOMOLOGADO_SUCESSO` ou `REPROVADO_GATE_N` |
| RF-02 | Tentar correção automática guiada quando um Gate (1–5) reprova | Should | Emite evento `RETRYING` e reexecuta o Gate até `max_gate_retries` vezes |
| RF-03 | Aprimorar paper existente gerando artigo ABNT e dossiê comparativo | Must | Retorna `(state, relatorio)` com `artigo_md_path` e `dossie_path` existentes |
| RF-04 | Instanciar `PipelineConfig` sem criar diretórios automaticamente no `import` | Should | Diretórios só são criados após `config.ensure_directories()` |

## Requisitos Não Funcionais

| Tipo | Requisito inferido | Evidência no código | Confiança |
|---|---|---|---|
| Disponibilidade | Retentativa automática em Gates reprovados (`max_gate_retries=1`) | `src/orchestrator.py:30,55-96` | 🟢 |
| Observabilidade | Logging estruturado com nome real do modelo configurado | `src/orchestrator.py:51-53`, `src/improver.py:162-179` | 🟢 |

## Critérios de Aceitação

```gherkin
Dado um tema válido e max_gate_retries igual a 1
Quando o Gate 1 reprovar na primeira tentativa e passar na segunda
Então o orquestrador deve emitir status RETRYING e concluir com HOMOLOGADO_SUCESSO

Dado um tema de Direito Tributário passado para obter_precedentes_fallback_por_tema
Quando o catálogo de fallbacks for consultado
Então nenhum precedente específico da Lei Maria da Penha deve ser incluído
```

## Prioridade (MoSCoW)

| Requisito | MoSCoW | Justificativa |
|---|---|---|
| Schemas e invariantes de `ParecerRevisaoGeralSchema` | Must | Contrato central compartilhado por todos os módulos |
| Orquestração dos 6 Gates (`AcademicPipelineOrchestrator`) | Must | Fluxo principal de geração |
| Elevação de papers (`AcademicPaperImprover`) | Must | Segundo fluxo principal do produto |
| Retentativa guiada nos Gates | Should | Aumenta resiliência antes de abortar |

## Rastreabilidade de Código

| Arquivo | Função / Classe | Cobertura |
|---|---|---|
| `src/schemas.py` | `DocumentoAcademicoState`, `ParecerRevisaoGeralSchema` | 🟢 |
| `src/config.py` | `PipelineConfig` | 🟢 |
| `src/orchestrator.py` | `AcademicPipelineOrchestrator` | 🟢 |
| `src/improver.py` | `AcademicPaperImprover` | 🟢 |
| `src/domain_fallbacks.py` | `obter_precedentes_fallback_por_tema`, `obter_referencias_base_por_tema` | 🟢 |
