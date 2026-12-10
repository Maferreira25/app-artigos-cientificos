# Guia de Instalação e Testes no Windows

Passo a passo para instalar, configurar, validar os testes automatizados e executar a plataforma **StrictoSensu** em outro computador com Windows.

---

## 1. Pré-requisitos

1. **Git para Windows:** [git-scm.com](https://git-scm.com/download/win)
2. **Python 3.11 ou superior** (testado em Python 3.13): [python.org](https://www.python.org/downloads/windows/)
   - Durante a instalação, **marque a opção "Add python.exe to PATH"**.
3. *(Opcional)* **MiKTeX ou TeX Live:** apenas se quiser compilação de PDF via LaTeX. Sem ele, o sistema gera o PDF ABNT normalmente pelo fallback nativo em Python (`reportlab` / `pymupdf`).

---

## 2. Clonar o Repositório

Abra o **PowerShell** na pasta onde deseja instalar o projeto e execute:

```powershell
git clone https://github.com/Maferreira25/app-artigos-cientificos.git
cd app-artigos-cientificos
```

---

## 3. Criar o Ambiente Virtual e Instalar Dependências

No PowerShell, dentro da pasta `app-artigos-cientificos`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

> **Se o PowerShell bloquear a ativação (`PSSecurityException`):** execute uma única vez e depois rode `.\.venv\Scripts\Activate.ps1` novamente:
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
> ```

Com o ambiente virtual `(.venv)` ativo, instale o pacote e todas as dependências (incluindo documentos PDF/DOCX, testes e Playwright para testes E2E):

```powershell
python -m pip install --upgrade pip
python -m pip install -e ".[dev,documents,e2e]"
playwright install chromium
```

Verifique se não há conflitos de dependências:

```powershell
python -m pip check
```

---

## 4. Configurar as Variáveis de Ambiente (`.env`)

Crie o arquivo `.env` a partir do modelo:

```powershell
Copy-Item .env.example .env
```

Abra o `.env` em um editor de texto e preencha suas chaves.

### Configuração mínima para os LLMs (Roteamento Híbrido + Fallback)

Não é necessário criar chaves separadas da OpenAI ou DeepSeek: os modelos `openai/...`, `deepseek/...` e `anthropic/...` rodam pela **`OPENROUTER_API_KEY`**.

```dotenv
# Provedor base e roteamento híbrido
LLM_PROVIDER=gemini
GEMINI_API_KEY=SUA_CHAVE_GEMINI_AQUI
GEMINI_MODEL=gemini-4-carbon
GEMINI_THINKING_LEVEL=high

# Chave única para Claude, GPT e DeepSeek (também usada no fallback do Gemini)
OPENROUTER_API_KEY=SUA_CHAVE_OPENROUTER_AQUI
FALLBACK_GPT_MODEL=openai/gpt-5.4
FALLBACK_DEEPSEEK_MODEL=deepseek/deepseek-v4-pro
```

### Integrações opcionais (Acervo RAG / Jurisprudência)

Se quiser conectar a busca semântica e o acervo remoto no novo PC, preencha também:

```dotenv
SUPABASE_URL=https://seu-projeto.supabase.co
SUPABASE_READ_KEY=SUA_CHAVE_SUPABASE
SUPABASE_BUCKET=jurisprudencia-payloads
SUPABASE_READER_UID=SEU_UID
SUPABASE_READER_EMAIL=SEU_EMAIL
SUPABASE_READER_PASSWORD=SUA_SENHA

QDRANT_URL=https://seu-cluster.aws.cloud.qdrant.io
QDRANT_API_KEY=SUA_CHAVE_QDRANT
QDRANT_COLLECTION=public_ementas
QDRANT_ADDITIONAL_JUDICIAL_COLLECTIONS=cabinet_votos_ementas
QDRANT_BOOK_COLLECTION=livros_rag

MCP_SERVER_URL=https://api.mcp.ai/api/jurisprudencia/buscar
MCP_BEARER_TOKEN=SEU_TOKEN_MCP
MCP_BUILDER_TOKEN=SEU_BUILDER_TOKEN
```

---

## 5. Validar a Instalação com a Suíte de Testes

Com o `(.venv)` ativo, execute:

```powershell
python -m pytest -q --basetemp="$env:TEMP\pytest-artigos"
```

*(Usar `--basetemp="$env:TEMP\pytest-artigos"` evita erros de permissão do Windows ao limpar a pasta `.pytest-tmp` entre execuções.)*

**Resultado esperado:**
- Todos os testes locais/E2E passando (`135 passed`), e `5 skipped` (que são os testes de integração real opt-in).

*(Opcional)* Para rodar também os testes reais contra APIs externas (consome créditos/cota):

```powershell
$env:RUN_REAL_LLM_INTEGRATION="1"
$env:RUN_REAL_RAG_INTEGRATION="1"
python -m pytest tests/test_real_integrations.py -v --basetemp="$env:TEMP\pytest-real"
```

---

## 6. Subir o Sistema e Testar na Interface Web

Inicie o servidor local:

```powershell
uvicorn src.web:app --reload
```

Acesse no navegador:

```text
http://127.0.0.1:8000/
```

### Roteiro rápido de teste manual

1. **Testar geração de novo artigo:**
   - Na aba **Gerar Novo Paper**, preencha **Título** e **Tema/Questão**.
   - Escolha um **Perfil de Modelos (Roteamento Híbrido)**:
     - *Equilibrado (Recomendado)* — Claude Opus 5.5 + GPT-5.4 + DeepSeek V4 Pro
     - *Teto Máximo* — Claude Fable 5.2 + Opus 5.5 + GPT-5.4
     - *Econômico* — DeepSeek V4 Pro + Claude Sonnet 5.5 + GPT-5 Mini
   - Clique em **Gerar Novo Artigo Científico** e acompanhe o progresso dos 6 Gates.

2. **Testar revisão de artigo existente:**
   - Na aba **Revisar & Elevar Paper**, envie um arquivo (`.pdf`, `.docx`, `.md` ou `.txt`) ou cole o texto.
   - Selecione o **Perfil de Modelos** desejado e clique em **Executar Auditoria de Banca & Elevação**.
   - Ao final, confira o Dossiê e os arquivos gerados em `output/` (PDF, DOCX e Markdown).

---

## 7. Problemas Comuns no Windows

- **Erro `PermissionError` em `.pytest-tmp`:** rode o `pytest` passando `--basetemp="$env:TEMP\pytest-artigos"`.
- **Erro `429 RESOURCE_EXHAUSTED` no Gemini:** a cota mensal da chave Gemini foi atingida em `ai.studio/spend`; se `OPENROUTER_API_KEY` estiver configurada, o sistema rotaciona automaticamente para `openai/gpt-5.4` e `deepseek/deepseek-v4-pro`.
- **Erro de porta ocupada (`8000`):** suba em outra porta, por exemplo: `uvicorn src.web:app --port 8080 --reload`.
