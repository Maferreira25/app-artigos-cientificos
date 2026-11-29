# `clients-and-rag`

> Contrato de requisitos da unit `clients-and-rag` (`src/mcp_client.py`, `src/llm.py`, `src/web_researcher.py`, `src/rag_store.py`, `src/sanitizer.py`). Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Visão Geral
Camada de integração com provedores externos (MCP de jurisprudência, OpenRouter LLM, OpenAlex, Crossref e busca web) combinada com armazenamento local em Markdown + YAML (`RagStore`) e higienização determinística contra vazamento de logs (`sanitizer.py`).

## Responsabilidades
- Executar chamadas JSON-RPC 2.0 ao servidor `JurisprudenciaIA MCP` com fallback automático (`src/mcp_client.py`). 🟢
- Enviar prompts de chat completions ao OpenRouter com retries, fallback de modelo, ajuste de HTTP `402` e remoção de tags `<think>` (`src/llm.py`). 🟢
- Pesquisar literatura científica em paralelo (OpenAlex, Crossref, DuckDuckGo/BDJur/SciELO) com deduplicação por título (`src/web_researcher.py`). 🟢
- Persistir e consultar documentos Markdown com YAML Frontmatter em `corpus/`, bloqueando path traversal (`src/rag_store.py`). 🟢
- Detectar vazamentos de ferramentas, calcular proporção de bullets e sanitizar texto acadêmico (`src/sanitizer.py`). 🟢

## Regras de Negócio
- `JurisprudenciaMcpClient.call_tool` redireciona erros `-32602`, `"Unknown tool"` ou `"not found"` para `pesquisar_jurisprudencia`. (`src/mcp_client.py:61-69`) 🟢
- `LlmClient.generate` retorna síntese offline determinística quando `api_key` está vazia e reduz `max_tokens` (piso `350`) em respostas HTTP `402`. (`src/llm.py:40-71`) 🟢
- `RagStore.salvar_documento` isola o nome base via `Path(doc_id).name` + regex `[^a-zA-Z0-9_\-]` e valida confinamento no `storage_dir`. (`src/rag_store.py:27-39`) 🟢
- `calcular_proporcao_bullets` exclui cabeçalhos Markdown (`#`) e títulos numéricos de seção ao medir listas. (`src/sanitizer.py:51-74`) 🟢

## Requisitos Funcionais

| ID | Requisito | Prioridade | Critério de Aceite |
|---|---|---|---|
| RF-01 | Invocar ferramentas MCP via JSON-RPC 2.0 com fallback automático | Must | Erro `-32602` redireciona para `pesquisar_jurisprudencia` |
| RF-02 | Gerar texto via OpenRouter com até 3 tentativas e fallback de modelo | Must | Retorna conteúdo limpo sem blocos `<think>` |
| RF-03 | Pesquisar artigos em OpenAlex, Crossref e BDJur/SciELO em paralelo | Should | Deduplica resultados por título normalizado até `max_total` |
| RF-04 | Persistir e verificar citações em Markdown + YAML no `RagStore` | Must | Rejeita path traversal e localiza termos no corpus |
| RF-05 | Higienizar texto e detectar vazamentos de API/MCP | Must | `verificar_vazamentos` retorna lista vazia após `sanitizar_texto_academico` |

## Requisitos Não Funcionais

| Tipo | Requisito inferido | Evidência no código | Confiança |
|---|---|---|---|
| Performance / Timeout | `connect=5.0s` e timeout configurável no MCP (`120s`), LLM (`120s`), Web (`15s`) | `src/mcp_client.py:11,48`, `src/llm.py:14`, `src/web_researcher.py:11` | 🟢 |
| Segurança | Confinamento de escrita em `corpus/` contra path traversal | `src/rag_store.py:27-39` | 🟢 |
| Disponibilidade | Retries automáticos no LLM (3x) e degradação graciosa por fonte no `AcademicWebResearcher` | `src/llm.py:58-91`, `src/web_researcher.py:196-201` | 🟢 |

## Critérios de Aceitação

```gherkin
Dado um servidor MCP retornando erro JSON-RPC -32602 para uma ferramenta específica
Quando JurisprudenciaMcpClient.call_tool for invocado com argumento tema
Então deve acionar automaticamente pesquisar_jurisprudencia com o texto do tema

Dado um doc_id malicioso contendo "../" passado para RagStore.salvar_documento
Quando o documento for gravado
Então o arquivo deve ser salvo exclusivamente dentro de storage_dir com nome sanitizado
```

## Prioridade (MoSCoW)

| Requisito | MoSCoW | Justificativa |
|---|---|---|
| Cliente MCP + fallback (`JurisprudenciaMcpClient`) | Must | Fonte primária anti-alucinação |
| Cliente LLM (`LlmClient`) | Must | Motor de geração e refatoração |
| Armazenamento RAG (`RagStore`) e sanitização (`sanitizer.py`) | Must | Garantia de higiene e auditoria do corpus |
| Pesquisa Web (`AcademicWebResearcher`) | Should | Enriquece doutrina, mas pipeline opera sem ela |

## Rastreabilidade de Código

| Arquivo | Função / Classe | Cobertura |
|---|---|---|
| `src/mcp_client.py` | `JurisprudenciaMcpClient` | 🟢 |
| `src/llm.py` | `LlmClient` | 🟢 |
| `src/web_researcher.py` | `AcademicWebResearcher` | 🟢 |
| `src/rag_store.py` | `RagStore` | 🟢 |
| `src/sanitizer.py` | `sanitizar_texto_academico`, `verificar_vazamentos`, `calcular_proporcao_bullets` | 🟢 |
