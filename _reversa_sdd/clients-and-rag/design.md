# `clients-and-rag`, Design Técnico

> Design técnico da unit `clients-and-rag`. Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Interface

| Símbolo | Assinatura | Retorno | Observação |
|---|---|---|---|
| `JurisprudenciaMcpClient.call_tool` | `(tool_name: str, arguments: Dict[str, Any])` | `Coroutine[str]` | JSON-RPC 2.0 `tools/call` + fallback 🟢 |
| `LlmClient.generate` | `(model, prompt, system_prompt=None, temperature=0.3, max_tokens=4000, fallback_model=None)` | `Coroutine[str]` | Retries + HTTP 402 + strip `<think>` 🟢 |
| `AcademicWebResearcher.pesquisar_tudo` | `(tema: str, max_total: int = 12)` | `Coroutine[List[ArtigoCientificoPesquisadoSchema]]` | `asyncio.gather` + deduplicação 🟢 |
| `RagStore.salvar_documento` | `(doc_id: str, metadata: Dict[str, Any], content_markdown: str)` | `Path` | YAML Frontmatter + confinamento 🟢 |
| `RagStore.verificar_citacao_no_corpus` | `(identificador_ou_termo: str)` | `bool` | Busca textual case-insensitive em `*.md` 🟢 |
| `sanitizar_texto_academico` | `(texto: str)` | `str` | Remove logs/marcadores de API/MCP 🟢 |

## Fluxo Principal
1. Clientes HTTP assíncronos usam `httpx.AsyncClient` com suporte a `transport` injetável (`MockTransport` em testes) no `JurisprudenciaMcpClient` e `LlmClient`. (`src/mcp_client.py:12`, `src/llm.py:15`) 🟢
2. `AcademicWebResearcher` consulta OpenAlex, Crossref e DuckDuckGo em paralelo, reconstrói abstracts invertidos do OpenAlex e deduplica títulos. (`src/web_researcher.py:19-215`) 🟢
3. `RagStore` persiste resultados como Markdown com YAML Frontmatter em `corpus/` e `sanitizer.py` expurga metadados de depuração antes da exportação. (`src/rag_store.py`, `src/sanitizer.py`) 🟢

## Fluxos Alternativos
- **URL placeholder no MCP:** Se `"seu-dominio"` estiver no endpoint, `call_tool` levanta `RuntimeError` imediatamente. (`src/mcp_client.py:35-36`) 🟢
- **YAML corrompido no `RagStore`:** `extrair_frontmatter_e_conteudo` registra warning e retorna `{}` para os metadados preservando o corpo Markdown. (`src/rag_store.py:67-73`) 🟢

## Dependências
- `httpx`, `pyyaml`, `beautifulsoup4`, `src/config.py`, `src/schemas.py`.

## Decisões de Design Identificadas

| Decisão | Evidência no código | Confiança |
|---|---|---|
| Injeção de `httpx.AsyncBaseTransport` para testes unitários offline | `src/mcp_client.py:12`, `src/llm.py:15` | 🟢 |
| Armazenamento em arquivos `.md` legíveis em vez de banco vetorial | `src/rag_store.py:18-45` | 🟢 |
| Headers HTTP estritamente ASCII no `LlmClient` | `src/llm.py:21-26` | 🟢 |

## Estado Interno
`RagStore` gerencia arquivos em `storage_dir` (`corpus/` por padrão); os demais clientes são stateless por requisição. 🟢

## Observabilidade
- `web_researcher.py` e `rag_store.py` registram falhas via `logger.warning(...)` sem interromper o fluxo principal. 🟢

## Riscos e Lacunas
- 🟡 `AcademicWebResearcher.pesquisar_repositorios_juridicos_ddg` depende do HTML do `html.duckduckgo.com`, sujeito a quebras de layout ou rate-limit.
- 🟢 `RagStore.verificar_citacao_no_corpus` lê todos os `.md` sequencialmente a cada chamada (`src/rag_store.py:98-102`, escalabilidade linear O(N)). [Revisão: confirmado no código]
