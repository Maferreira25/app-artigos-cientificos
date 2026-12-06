# Pipeline Autônomo Local de Pesquisa, Redação Acadêmica e Projetos de Doutorado com Integração MCP

Sistema multiagente em ambiente local (*on-premises*) para produção de artigos científicos e teses de doutorado (*stricto sensu*), governado por um **Agente Revisor Geral** com 6 Quality Gates eliminatórios e integrado nativamente ao **JurisprudênciaIA MCP** para garantia de **Zero Alucinação**.

Desenvolvido segundo a metodologia **Spec-Driven Development (SDD)** do **GitHub Spec Kit** (`specify`).

---

## 🏛️ Princípios Arquiteturais e Governança

1. **Supervisão Contínua (Supervisor Pattern):** O `chief_academic_reviewer` avalia cada avanço através de 6 Quality Gates com pontuação contínua (`0.0–100.0`) e nota de corte mínima de **85.0/100** (com até 3 ciclos de melhoria incremental quando abaixo de 85.0), incluindo travas estritas contra inversão de capítulos, proporção de bullets (>15%) e vazamentos de depuração.
2. **Zero Alucinação & Acervo Remoto:** Conexão direta com ferramentas MCP via JSON-RPC 2.0, armazenamento RAG remoto em **Supabase Storage + Qdrant Cloud** (sem banco local) e sanitização determinística para expurgo de logs de APIs, comandos de prompt e ementas brutas coladas.
3. **Densidade Dialética & Suporte Bilíngue (PT/ES):** Confrontação de correntes doutrinárias, *overruling*, *distinguishing* e síntese orgânica de precedentes vinculantes em Português (`pt`) ou Espanhol (`es`), com tradução integrada (`POST /api/translate`).
4. **Conformidade ABNT & Persistência Local Portátil:** Ordenação canônica (Seção 1 Introdução $\rightarrow$ Seção 2 Marco Teórico $\rightarrow$ Seção 3 Desenvolvimento $\rightarrow$ Seção 4 Considerações Finais), exportação em Markdown, DOCX e PDF nativo, e histórico de jobs persistido em SQLite local (últimos 50 registros).

---

## 🚀 Como Executar

### Ambiente virtual recomendado

No Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,documents,e2e]"
playwright install chromium
```

Valide o ambiente com:

```powershell
python -m pip check
pytest -q
```

### 1. Testes Automatizados (80 aprovados, 4 integrações externas opt-in)
```bash
python -m pytest tests/ -v
```

Estado verificado em 30/11/2026: existem 84 testes coletados, dos quais 80 são locais e 4 são integrações externas opt-in. A suíte local previamente validada possui 80 testes aprovados.

### Dashboard Web e geração em lote

Inicie o dashboard local com:

```bash
uvicorn src.web:app --reload
```

Além da geração individual, o dashboard oferece geração em lote pela aba **Histórico**. O endpoint aceita de 1 a 10 itens:

```http
POST /api/generate/batch
Content-Type: application/json
```

```json
{
  "items": [
    {"titulo": "Título do artigo", "tema": "Tema central", "idioma": "pt"},
    {"titulo": "Título do projeto", "tema": "Questão de pesquisa", "idioma": "es"}
  ]
}
```

O retorno contém `batch_id` e os `job_ids` individuais. Consulte o progresso agregado com `GET /api/batches/{batch_id}` ou acompanhe cada job com `GET /api/jobs/{job_id}`. Jobs de geração, melhoria e tradução possuem retomada por checkpoints através de `POST /api/jobs/{job_id}/resume` quando falham.

O lote é agendado sequencialmente pelo mecanismo local de tarefas em segundo plano. A execução individual continua idempotente nos checkpoints concluídos e os artefatos Markdown, SVG, DOCX e PDF são gravados atomicamente.

Cada lote possui um job-pai persistido em SQLite (`mode=BATCH`), associado aos jobs filhos por `parent_job_id`. O job-pai não é retomado diretamente; a recuperação deve ser feita nos itens filhos falhos.

### Integrações reais e auditoria de acessibilidade

Os testes contra serviços externos são opt-in para evitar custos e efeitos colaterais:

```bash
$env:RUN_REAL_RAG_INTEGRATION="1"      # leitura Supabase + consulta Qdrant
$env:RUN_REAL_MCP_INTEGRATION="1"      # consulta MCP
$env:RUN_REAL_LLM_INTEGRATION="1"      # chamada do provedor configurado (Gemini ou OpenRouter)
pytest -m integration -q
```

Para usar a chave Gemini no pipeline, configure `LLM_PROVIDER=gemini` e
`GEMINI_MODEL` no `.env`. O teste real de LLM também aceita
`REAL_LLM_PROVIDER=gemini` para selecionar explicitamente esse provedor.

As dependências devem ser atualizadas somente no ambiente virtual do projeto:

```powershell
python -m pip install --upgrade pip
python -m pip install --upgrade -e ".[documents,dev,e2e]"
python -m pip check
python -m pytest -q
```

Após a atualização, revisar o diff de `pyproject.toml` e repetir os testes
externos opt-in antes de promover a alteração para uso no frontend.

O teste E2E do painel executa em Chromium e verifica nomes acessíveis, idioma `pt-BR`, fluxo de submissão e progresso do lote. Para instalar o suporte opcional: `pip install -e ".[e2e]"` e `playwright install chromium`.

### 2. Executar o Pipeline Acadêmico
```bash
python -m src.cli run --titulo "A Modulação de Efeitos no Overruling Tributário" --tema "Modulação de Efeitos e Segurança Jurídica"
```

### 3. Inspecionar o Corpus RAG Indexado
```bash
python -m src.cli corpus
```

### 4. Testar Conexão com o Servidor MCP
```bash
python -m src.cli test-mcp
```

Para o MCP.ai, preencha `MCP_SERVER_URL`, `MCP_BEARER_TOKEN` e
`MCP_BUILDER_TOKEN` no `.env`. O cliente envia os dois headers de autenticação
automaticamente; não inclua o prefixo `Bearer` no valor do token.

---

## 📂 Estrutura do Projeto

- `.specify/`: Framework GitHub Spec Kit (Constituição, templates e workflows)
- `specs/001-phd-articles-pipeline/`: Especificação formal, plano de implementação e lista de tarefas
- `docs/`:
  - `especificacao_tecnica_strictosensu.md`: Arquitetura completa, diagramas e matriz de modelos
  - `memoria.md`: Rastreabilidade de engenharia e decisões técnicas
- `src/`:
  - `mcp_client.py`: Cliente JSON-RPC 2.0 assíncrono com fallback resiliente
  - `rag_store.py`: Armazenamento e conferência de citações em Markdown com YAML
  - `sanitizer.py`: Sanitizador universal de logs, bullets e vazamentos de ferramentas
  - `schemas.py`: Modelos de dados e validação Pydantic v2 com suporte ABNT
  - `agents/`: Agente Revisor Geral e os 5 agentes especialistas
  - `orchestrator.py`: Grafo de estados e supervisor com Quality Gates
  - `exporter.py`: Compilador acadêmico ABNT com ordenação canônica e PDF nativo
  - `improver.py`: Módulo de elevação e refatoração de papers externos
  - `importer.py`: Extrator de textos multi-formato (PDF/DOCX/MD)
  - `web.py`: Backend FastAPI com dashboard web em tempo real
  - `cli.py`: Interface de linha de comando com Rich
- `corpus/`: Repositório local de precedentes autênticos indexados
- `output/`: Documentos finais consolidados (Markdown, PDF ABNT e DOCX)
- `tests/`: Bateria completa com 43 testes unitários e de integração

