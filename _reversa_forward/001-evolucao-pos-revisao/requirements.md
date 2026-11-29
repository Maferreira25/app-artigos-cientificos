# Requirements: Evolução Pós-Revisão (Qualidade Contínua, Acervo em Nuvem, Bilíngue PT/ES e Persistência Local)

> Identificador: `001-evolucao-pos-revisao`
> Data: `2026-11-28`
> Pasta da extração reversa: `_reversa_sdd/`
> Confidência: 🟢 CONFIRMADO, 🟡 INFERIDO, 🔴 LACUNA / DÚVIDA

## 1. Resumo executivo

Esta evolução consolida as decisões validadas pelo usuário ao final da revisão da extração reversa para o sistema local de geração e aprimoramento de artigos científicos. Ela substitui a pontuação binária por avaliação contínua com ciclo de melhoria incremental, remove o precedente fixo de protótipo do fluxo de aprimoramento, migra o acervo de recuperação aumentada por geração (RAG) para armazenamento e índice vetorial remotos em nuvem, adiciona suporte completo ao idioma espanhol (além do português) em ambiente portátil local e persiste o histórico de tarefas em disco com limpeza automática.

## 2. Contexto a partir do legado

| Fonte | Trecho relevante | Confidência |
|-------|------------------|-------------|
| `_reversa_sdd/architecture.md#1-visão-geral` | Aplicação local para geração e aprimoramento de artigos científicos (ABNT NBR 6022) e teses (ABNT NBR 15287) com 6 Quality Gates e grounding via Model Context Protocol (MCP) | 🟢 |
| `_reversa_sdd/domain.md#2-regras-de-negócio-extraídas` | Regras RN-01 a RN-12 definem limiar `85.0`, validação anti-alucinação no Gate 5, fallback MCP e ordenação canônica ABNT | 🟢 |
| `_reversa_sdd/domain.md#3-decisões-de-validação-humana` | Decisões registradas na revisão sobre persistência local de jobs e uso estritamente pessoal e local | 🟢 |
| `_reversa_sdd/agents/design.md#riscos-e-lacunas` | Rubrica atual em `ChiefAcademicReviewer` atribui notas fixas binárias em vez de graduação contínua | 🟢 |
| `_reversa_sdd/pipeline-core/design.md#riscos-e-lacunas` | `AcademicPaperImprover` registra o precedente fixo `REsp 1.845.234/SP` mesmo quando há consulta MCP | 🟢 |
| `_reversa_sdd/clients-and-rag/tasks.md#decisões-confirmadas-para-evolução` | Migração do acervo local para armazenamento remoto em nuvem e índice vetorial remoto (sem banco local) | 🟢 |
| `_reversa_sdd/export-and-import/tasks.md#decisões-confirmadas-para-evolução` | Execução portátil local com geração de artigos em Português e Espanhol | 🟢 |

## 3. Personas e cenários de uso

| Persona | Objetivo | Cenário-chave |
|---------|----------|---------------|
| Pesquisador / Autor (uso pessoal local) | Gerar ou aprimorar artigos científicos em Português ou Espanhol com alta qualidade acadêmica | Executa o sistema em seu notebook local (ou copia a pasta para outro notebook), acompanha jobs persistidos em disco e obtém manuscrito aprovado com nota >= 85,0 |

## 4. Regras de negócio novas ou alteradas

1. **RN-01 (Alterada):** A avaliação dos Quality Gates (etapas 1 a 6) deve atribuir pontuação contínua de `0.0` a `100.0` baseada na qualidade do conteúdo. Caso a nota final ou de etapa fique abaixo de `85.0`, o fluxo deve retornar o manuscrito para melhoria incremental nas 6 etapas (preservando o trabalho já produzido, sem refazer do zero). 🟢
   - Origem no legado: `_reversa_sdd/domain.md#rn-02` e `_reversa_sdd/agents/design.md`
   - Tipo: alterada
2. **RN-02 (Alterada):** O fluxo de aprimoramento de manuscritos (`improve`) deve remover o registro fixo do precedente `REsp 1.845.234/SP` sempre que o servidor MCP responder com precedentes reais para o tema. 🟢
   - Origem no legado: `_reversa_sdd/pipeline-core/design.md#riscos-e-lacunas`
   - Tipo: alterada
3. **RN-03 (Nova):** Todo armazenamento e consulta do acervo RAG (documentos e vetores semânticos) deve operar exclusivamente contra os serviços remotos em nuvem configurados via variáveis de ambiente, sem manter banco de dados local na máquina do usuário. 🟢
   - Origem no legado: `_reversa_sdd/clients-and-rag/tasks.md`
   - Tipo: nova
4. **RN-04 (Nova):** O pipeline de geração, revisão, tradução e exportação deve suportar explicitamente os idiomas Português (`pt`) e Espanhol (`es`), com seletor de idioma e opção de tradução na interface, mantendo portabilidade local entre máquinas sem dependência de servidor web externo. 🟢
   - Origem no legado: `_reversa_sdd/export-and-import/tasks.md`
   - Tipo: nova
5. **RN-05 (Nova):** O registro de tarefas assíncronas (`jobs`) da interface local deve ser persistido em disco e passar por limpeza automática de registros antigos. 🟢
   - Origem no legado: `_reversa_sdd/domain.md#3-decisões-de-validação-humana`
   - Tipo: nova
6. **RN-06 (Confirmada):** O sistema opera em modo estritamente pessoal e local (`127.0.0.1`), sem necessidade de autenticação de usuários. 🟢
   - Origem no legado: `_reversa_sdd/domain.md#3-decisões-de-validação-humana`
   - Tipo: mantida

## 5. Requisitos Funcionais

| ID | Requisito | Prioridade | Critério de aceite | Confidência |
|----|-----------|------------|--------------------|-------------|
| RF-01 | Avaliar os Quality Gates 1–6 com pontuação contínua e acionar ciclo de melhoria incremental quando a nota for inferior a `85.0` | Must | Notas variam continuamente entre `0.0` e `100.0`; nota `< 85.0` reexecuta refinamento incremental preservando o estado anterior | 🟢 |
| RF-02 | Remover o precedente fixo `REsp 1.845.234/SP` no fluxo de aprimoramento quando o servidor MCP retornar precedentes reais | Must | Quando o MCP retorna precedentes reais, `state.precedentes_mcp` e o Dossiê não contêm `REsp 1.845.234/SP` | 🟢 |
| RF-03 | Persistir e consultar o acervo RAG em armazenamento de objetos e índice vetorial remotos configurados por ambiente | Must | Documentos e consultas de citação utilizam os serviços remotos configurados, sem criar banco local | 🟢 |
| RF-04 | Disponibilizar seletor de idioma (`pt`/`es`) na interface e opção de tradução, gerando e exportando artigos em Markdown, DOCX e PDF | Must | Seletor altera idioma de geração/aprimoramento; opção de tradução converte manuscrito entre PT e ES mantendo acentuação e exportação íntegros | 🟢 |
| RF-05 | Persistir estado e histórico de `jobs` em disco mantendo apenas os últimos 50 jobs | Must | Reiniciar a aplicação local preserva o histórico em disco e remove automaticamente registros excedentes além dos 50 mais recentes | 🟢 |

## 6. Requisitos Não Funcionais

| Tipo | Requisito | Evidência ou justificativa | Confidência |
|------|-----------|----------------------------|-------------|
| Portabilidade | Todas as dependências necessárias à execução e exportação devem poder ser instaladas localmente para cópia entre notebooks | Decisão validada na revisão (`questions.md#pergunta-4`) | 🟢 |
| Segurança | Credenciais dos serviços remotos de armazenamento e busca vetorial devem residir apenas em arquivo de ambiente local (`.env`), nunca em código-fonte ou specs | Prática de segurança para chaves de serviço | 🟢 |
| Confiabilidade | O ciclo de melhoria incremental abaixo de `85.0` deve executar no máximo `3` ciclos antes de encerrar com ressalvas | Definido pelo usuário em `/reversa-clarify` (2026-11-28) | 🟢 |
| Retenção | A limpeza automática de `jobs` persistidos em disco deve manter apenas os últimos `50` jobs mais recentes, independente da data | Definido pelo usuário em `/reversa-clarify` (2026-11-28) | 🟢 |

## 7. Critérios de Aceitação

```gherkin
Cenário: Melhoria incremental quando a pontuação contínua fica abaixo de 85.0
  Dado um manuscrito em avaliação nos Quality Gates 1 a 6
  Quando a pontuação contínua calculada for 78.5 (inferior a 85.0)
  Então o sistema deve devolver o manuscrito para melhoria incremental nas 6 etapas preservando o conteúdo existente

Cenário: Remoção do precedente fixo com MCP ativo
  Dado um artigo submetido ao fluxo de aprimoramento com servidor MCP retornando precedentes reais
  Quando o aprimoramento for concluído
  Então o precedente fixo REsp 1.845.234/SP não deve constar no acervo nem no Dossiê da Banca

Cenário: Persistência de jobs após reinício local
  Dado um job criado e concluído na interface local
  Quando o servidor local for reiniciado
  Então o histórico do job deve permanecer disponível para consulta em disco

Cenário: Falha de conexão com acervo remoto sem credenciais válidas
  Dado um ambiente sem credenciais válidas configuradas no .env para o acervo remoto
  Quando o sistema tentar indexar ou auditar citações no acervo RAG
  Então o sistema deve reportar erro claro de configuração/conexão sem criar banco de dados local
```

## 8. Prioridade MoSCoW

| Item | MoSCoW | Justificativa |
|------|--------|---------------|
| RF-01 (Notas contínuas + melhoria incremental `< 85.0`) | Must | Núcleo de governança de qualidade pedido pelo usuário |
| RF-02 (Remoção do precedente fixo `REsp 1.845.234/SP`) | Must | Elimina dado artificial de protótipo na auditoria jurídica |
| RF-03 (Acervo remoto em nuvem sem banco local) | Must | Requisito explícito de arquitetura de dados do usuário |
| RF-04 (Suporte bilíngue PT/ES e portabilidade local) | Must | Necessidade direta de idioma e uso entre notebooks |
| RF-05 (Persistência de jobs em disco + limpeza automática) | Must | Evita perda de histórico em uso local contínuo |

## 9. Esclarecimentos

### Sessão 2026-11-28

- **Q:** Qual deve ser o limite máximo de ciclos de melhoria incremental quando a pontuação contínua ficar abaixo de `85.0`?
  **R:** Máximo de `3` ciclos de melhoria incremental.
- **Q:** Qual regra deve ser usada para a limpeza automática de jobs antigos persistidos em disco?
  **R:** Manter apenas os últimos `50` jobs (independente da data), removendo os excedentes automaticamente.
- **Q:** Qual o escopo do suporte a Espanhol além do Português?
  **R:** Seletor de idioma (`pt` / `es`) na interface e opção de tradução entre Português e Espanhol.

## 10. Lacunas

> Nenhuma lacuna pendente. Todas as dúvidas foram resolvidas na sessão de esclarecimentos.

## 11. Histórico de alterações

| Data | Alteração | Autor |
|------|-----------|-------|
| 2026-11-28 | Versão inicial gerada por `/reversa-requirements` | reversa |
| 2026-11-28 | Esclarecimentos integrados e lacunas zeradas por `/reversa-clarify` | reversa |
