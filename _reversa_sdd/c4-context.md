# Diagrama C4 — Contexto (Nível 1)

```mermaid
flowchart LR
    USER["Pesquisador / Doutorando"] -->|"CLI (Typer) ou Browser (HTTP)"| SYS["app-artigos-cientificos\n(Pipeline Acadêmico Local)"]
    SYS -->|"JSON-RPC 2.0 (HTTPS)"| MCP["JurisprudenciaIA MCP\n(Precedentes STF/STJ)"]
    SYS -->|"REST Chat Completions (HTTPS)"| LLM["OpenRouter API\n(Modelos LLM)"]
    SYS -->|"REST / HTML (HTTPS)"| WEB["OpenAlex, Crossref,\nBDJur/STJ e SciELO"]
    SYS -->|"Leitura/Escrita Local"| FS["Sistema de Arquivos\n(corpus/, drafts/, output/)"]
```
