# `clients-and-rag`, Contratos Externos

> Contratos de integração externa da unit `clients-and-rag`. Escala: 🟢 CONFIRMADO | 🟡 INFERIDO.

## 1. JurisprudenciaIA MCP (`src/mcp_client.py`)
- **Protocolo:** JSON-RPC 2.0 sobre HTTPS/HTTP (`POST {mcp_url}/mcp`) 🟢
- **Autenticação:** `Authorization: Bearer <MCP_BEARER_TOKEN>` (opcional) 🟢
- **Tools invocadas:** `buscar_precedentes_qualificados`, `linha_do_tempo_precedentes`, `listar_overruling_tema`, `analisar_jurimetria`, `pesquisar_jurisprudencia`, `buscar_citacoes_dispositivo`, `analisar_tese_juridica`, `comparar_teses_juridicas`. 🟢

## 2. OpenRouter Chat Completions (`src/llm.py`)
- **Protocolo:** REST HTTPS (`POST https://openrouter.ai/api/v1/chat/completions`) 🟢
- **Autenticação:** `Authorization: Bearer <OPENROUTER_API_KEY>` 🟢
- **Headers:** `Content-Type: application/json`, `HTTP-Referer`, `X-Title` (ASCII) 🟢

## 3. APIs Acadêmicas Web (`src/web_researcher.py`)
- **OpenAlex:** `GET https://api.openalex.org/works?search=...&per-page=...` 🟢
- **Crossref:** `GET https://api.crossref.org/works?query=...&rows=...` 🟢
- **DuckDuckGo HTML:** `POST https://html.duckduckgo.com/html/` (`site:bdjur.stj.jus.br`, `site:scielo.br`) 🟢
