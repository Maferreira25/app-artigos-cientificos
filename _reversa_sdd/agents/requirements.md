# `agents`

> Contrato de requisitos da unit `agents` (`src/agents/`). Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Visão Geral
Agrupa o Agente Revisor Geral (`ChiefAcademicReviewer`) e os 5 agentes especialistas (`EpistemicAgent`, `LiteratureReviewAgent`, `MethodologyAgent`, `SectionalWriterAgent`, `DefenseValidatorAgent`) responsáveis por produzir, auditar e aprovar cada fase do manuscrito acadêmico nos Quality Gates 1 a 6.

## Responsabilidades
- Formular problema de pesquisa, hipótese e marco teórico preliminar (`EpistemicAgent`). 🟢
- Conduzir revisão sistemática (RSL/PRISMA), pesquisa web acadêmica e indexação de precedentes no corpus (`LiteratureReviewAgent`). 🟢
- Estruturar desenho metodológico e converter dados jurimétricos em prosa contínua (`MethodologyAgent`). 🟢
- Redigir seções modulares em ordem canônica ABNT com sanitização de texto (`SectionalWriterAgent`). 🟢
- Auditar citações contra o corpus RAG e simular banca examinadora adversarial (`DefenseValidatorAgent`). 🟢
- Avaliar os Quality Gates 1 a 6 segundo a matriz multidimensional de 4 critérios e limiar eliminatório (`ChiefAcademicReviewer`). 🟢

## Regras de Negócio
- `APROVADO` exige `score_global >= 90.0` e zero diretrizes de refatoração; `score_global >= threshold` (padrão `85.0`) resulta em `APROVADO_COM_RESSALVAS_MENORES`; abaixo do limiar, `REJEITADO_EXIGE_REFATORACAO` (`autorizacao_avanco = False`). (`src/agents/chief_academic_reviewer.py:36-44`) 🟢
- Gate 1 exige `problema_pesquisa` e `hipotese` com pelo menos 30 caracteres cada. (`src/agents/chief_academic_reviewer.py:62-75`) 🟢
- Gate 2 exige `marco_teorico >= 100` caracteres e ao menos 1 precedente em `state.precedentes_mcp`. (`src/agents/chief_academic_reviewer.py:101-113`) 🟢
- Gate 3 exige `desenho_metodologico >= 80` caracteres. (`src/agents/chief_academic_reviewer.py:138-143`) 🟢
- Gate 4 exige capítulos não vazios (`>= 150` chars cada), ausência de vazamentos (`verificar_vazamentos`), proporção de bullets `<= 0.15` (`calcular_proporcao_bullets`) e primeira seção iniciando por `"1."` ou `"introdução"`. (`src/agents/chief_academic_reviewer.py:168-209`) 🟢
- Gate 5 reprova se `auditar_citacoes_contra_corpus` detectar processo citado não localizado no `RagStore` nem em `state.precedentes_mcp`. (`src/agents/defense_validator_agent.py:22-47`, `chief_academic_reviewer.py:230-258`) 🟢
- Gate 6 só homologa se os Gates 1–5 tiverem `autorizacao_avanco == True` e o texto consolidado estiver livre de vazamentos. (`src/agents/chief_academic_reviewer.py:260-291`) 🟢

## Requisitos Funcionais

| ID | Requisito | Prioridade | Critério de Aceite |
|---|---|---|---|
| RF-01 | Avaliar qualquer etapa (Gates 1 a 6) gerando `ParecerRevisaoGeralSchema` | Must | `score_global` igual à média dos 4 critérios e `autorizacao_avanco` consistente |
| RF-02 | Extrair `PROBLEMA`, `HIPÓTESE` e `MARCO TEÓRICO` da resposta do LLM no Gate 1 | Must | `EpistemicAgent` preserva texto do LLM quando `>= 30` chars ou aciona fallback |
| RF-03 | Integrar pesquisa web e precedentes MCP no `RagStore` no Gate 2 | Should | Documentos salvos em `corpus/` e adicionados a `state.precedentes_mcp` |
| RF-04 | Auditar citações de processos contra `RagStore` e `state.precedentes_mcp` | Must | Retorna lista de erros para qualquer processo ausente do acervo |

## Requisitos Não Funcionais

| Tipo | Requisito inferido | Evidência no código | Confiança |
|---|---|---|---|
| Disponibilidade | Fallback determinístico quando MCP ou LLM falham/estão offline | `src/agents/epistemic_agent.py:70-89`, `literature_review_agent.py:92-106`, `methodology_agent.py:64-77` | 🟢 |
| Qualidade / Higiene | Bloqueio de vazamento de logs de ferramentas e excesso de bullets (`> 15%`) | `src/agents/chief_academic_reviewer.py:184-199` | 🟢 |

## Critérios de Aceitação

```gherkin
Dado um estado com capítulos sem vazamentos, <= 15% de bullets e Seção 1 como Introdução
Quando ChiefAcademicReviewer.avaliar_gate_4_redacao_seccional for executado
Então o parecer deve retornar status APROVADO e autorizacao_avanco igual a True

Dado um capítulo citando um processo inexistente no RagStore e em state.precedentes_mcp
Quando DefenseValidatorAgent.auditar_citacoes_contra_corpus e avaliar_gate_5_citacoes_banca forem executados
Então o Gate 5 deve retornar REJEITADO_EXIGE_REFATORACAO com autorizacao_avanco igual a False
```

## Prioridade (MoSCoW)

| Requisito | MoSCoW | Justificativa |
|---|---|---|
| Avaliação dos Gates 1 a 6 (`ChiefAcademicReviewer`) | Must | Núcleo de governança de todo o pipeline |
| Auditoria anti-alucinação (`DefenseValidatorAgent`) | Must | Garante o princípio de zero alucinação jurisprudencial |
| Geração com LLM + fallback determinístico | Should | Permite operação mesmo sem chave de API |

## Rastreabilidade de Código

| Arquivo | Função / Classe | Cobertura |
|---|---|---|
| `src/agents/chief_academic_reviewer.py` | `ChiefAcademicReviewer` | 🟢 |
| `src/agents/epistemic_agent.py` | `EpistemicAgent` | 🟢 |
| `src/agents/literature_review_agent.py` | `LiteratureReviewAgent` | 🟢 |
| `src/agents/methodology_agent.py` | `MethodologyAgent` | 🟢 |
| `src/agents/sectional_writer_agent.py` | `SectionalWriterAgent` | 🟢 |
| `src/agents/defense_validator_agent.py` | `DefenseValidatorAgent` | 🟢 |
