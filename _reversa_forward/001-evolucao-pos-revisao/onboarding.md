# Onboarding de Teste: Evolução Pós-Revisão

> Identificador: `001-evolucao-pos-revisao`
> Pré-requisitos: Python `>=3.11`, dependências instaladas localmente (`pip install -e ".[documents,dev]"`).

## 1. Configurar ambiente local (`.env`)

1. Copie `.env.example` para `.env` na raiz do projeto.
2. Preencha `OPENROUTER_API_KEY`, `MCP_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `QDRANT_URL` e `QDRANT_API_KEY`.

## 2. Validar via suíte automatizada

```bash
pytest -q
```

## 3. Testar na Interface Local (`127.0.0.1:8000`)

1. Inicie a interface local:
   ```bash
   python -m src.cli web
   ```
2. No navegador (`http://127.0.0.1:8000`):
   - Selecione o idioma **Português (`pt`)** ou **Espanhol (`es`)** e gere um artigo.
   - Verifique as notas contínuas nos Gates 1–6 e o ciclo incremental caso alguma etapa fique `< 85.0`.
   - Teste a opção **Traduzir** (`PT ↔ ES`) em um artigo gerado.
   - Reinicie o servidor (`Ctrl+C` e `python -m src.cli web` novamente) e confirme que o histórico de jobs permanece salvo (limitado aos últimos 50).
3. Verifique que nenhum banco de dados local foi criado para o acervo RAG (documentos consultados/salvos no Supabase + Qdrant).
