# `clients-and-rag`, Tarefas de Implementação

> Sequência executável para a unit `clients-and-rag`. Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Pré-requisitos
- [ ] `httpx>=0.27.0`, `pyyaml>=6.0`, `beautifulsoup4>=4.12.0` instalados
- [ ] Variáveis `MCP_URL`, `MCP_BEARER_TOKEN` e `OPENROUTER_API_KEY` documentadas em `.env.example`

## Tarefas
- [ ] T-01, Implementar `JurisprudenciaMcpClient` com JSON-RPC 2.0 e fallback para `pesquisar_jurisprudencia` (`src/mcp_client.py:4-115`) 🟢
- [ ] T-02, Implementar `LlmClient` com retries, tratamento HTTP `402`, strip de `<think>` e modo offline (`src/llm.py:7-95`) 🟢
- [ ] T-03, Implementar `AcademicWebResearcher` com buscas paralelas em OpenAlex, Crossref e DDG (`src/web_researcher.py:11-245`) 🟢
- [ ] T-04, Implementar `RagStore` com YAML Frontmatter e confinamento contra path traversal (`src/rag_store.py:10-102`) 🟢
- [ ] T-05, Implementar `sanitizer.py` (`sanitizar_texto_academico`, `verificar_vazamentos`, `calcular_proporcao_bullets`) (`src/sanitizer.py:1-328`) 🟢

## Tarefas de Teste
- [ ] TT-01, Testar chamadas MCP e fallback `-32602` em `tests/test_mcp_client.py`
- [ ] TT-02, Testar `LlmClient` (HTTP 402, fallback e `<think>`) em `tests/test_llm.py`
- [ ] TT-03, Testar pesquisa web e deduplicação em `tests/test_web_researcher.py`
- [ ] TT-04, Testar sanitização e bullets em `tests/test_sanitizer_and_abnt_nbr6022.py`

## Ordem Sugerida
1. `T-04` (`RagStore`) e `T-05` (`sanitizer.py`) são independentes de rede.
2. `T-01`, `T-02` e `T-03` implementam os clientes HTTP assíncronos.

## Decisões Confirmadas para Evolução (🟢)
- 🟢 Migrar o acervo de `RagStore` do disco local (`corpus/`) para **Supabase Storage** (`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`) + **Qdrant Cloud** (`QDRANT_URL`, `QDRANT_API_KEY`) como vector store RAG remoto (sem banco de dados local). (`questions.md#pergunta-3`)
