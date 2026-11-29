# ADR-001: Integração MCP Remota JSON-RPC 2.0 com Fallback Automático

- **Data:** 2026-11-11 (commits `5dea051`, `2e3322d`)
- **Status:** Aceito (🟢 CONFIRMADO)

## Contexto
LLMs genéricos alucinam números de processos, relatores e ementas jurídicas. O pipeline precisava consultar jurisprudência brasileira real (STF/STJ) sem depender de scraping frágil em tempo de redação.

## Decisão
Adotar o cliente assíncrono `JurisprudenciaMcpClient` (`src/mcp_client.py`) comunicando via JSON-RPC 2.0 sobre HTTP/HTTPS com o servidor `JurisprudenciaIA MCP` (Cloudflare Workers ou local), com fallback automático para `pesquisar_jurisprudencia` em erros `-32602`/ferramenta ausente e indexação local em Markdown + YAML (`RagStore`).

## Alternativas consideradas
- **Busca direta apenas em APIs web genéricas:** rejeitada por baixa precisão em teses repetitivas e ementas oficiais do STF/STJ.
- **Banco vetorial dedicado (Chroma/FAISS):** rejeitada para manter armazenamento transparente, auditável em Markdown puro e sem dependências pesadas.

## Consequências
- **Positivas:** Rastreabilidade de precedentes em `corpus/*.md` e auditoria determinística anti-alucinação no Gate 5.
- **Negativas:** Dependência de disponibilidade do endpoint MCP externo para dados atualizados em tempo real (mitigada por fallbacks em `src/domain_fallbacks.py`).
