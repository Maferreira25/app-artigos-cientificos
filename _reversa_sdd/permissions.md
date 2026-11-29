# Permissões, Papéis e Segurança — `app-artigos-cientificos`

> Gerado pelo **Detective** (Reversa) | 🟢 CONFIRMADO / 🔴 LACUNA

## 1. Modelo de Controle de Acesso
- **RBAC / Multiusuário:** Ausente (`🔴 LACUNA` caso seja exposto fora de `127.0.0.1`). O sistema foi projetado para **execução local single-user** (`src/cli.py` e `src/web.py` com host padrão `127.0.0.1`).

## 2. Controles de Segurança Implementados (🟢 CONFIRMADO)
| Controle | Implementação | Local |
|---|---|---|
| **Path Traversal (RAG)** | Isolamento via `Path(doc_id).name`, regex `[^a-zA-Z0-9_\-]` e verificação de prefixo `resolve()` | `src/rag_store.py:27-39` |
| **Path Traversal (Download/Preview)** | `resolver_caminho_seguro_output` valida `target.relative_to(out_root)` | `src/web_history.py:13-24` |
| **Upload Seguro** | Whitelist de extensões (`.md`, `.txt`, `.markdown`, `.docx`, `.pdf`) e limite de `25 MB` | `src/web.py:92-110` |
| **Credenciais** | Chaves (`OPENROUTER_API_KEY`, `MCP_BEARER_TOKEN`) carregadas exclusivamente via `.env`/ambiente | `src/config.py:14,29` |
| **Subprocessos** | `subprocess.run` com lista de argumentos (sem `shell=True`) e `timeout` explícito (30s–90s) | `src/importer.py:22`, `src/export_renderers/` |
