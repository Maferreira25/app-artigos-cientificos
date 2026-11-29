# Investigation: Evolução Pós-Revisão

> Identificador: `001-evolucao-pos-revisao`
> Data: `2026-11-28`

## 1. Pontuação Contínua e Melhoria Incremental (`agents`, `pipeline-core`)

- **Estado atual:** `ChiefAcademicReviewer._calcular_score_e_status` (`src/agents/chief_academic_reviewer.py:36-44`) calcula a média de 4 sub-scores, mas os avaliadores dos Gates atribuem valores discretos/binários (ex.: `95.0` vs `60.0`). O `AcademicPipelineOrchestrator._executar_gate_com_retry` (`src/orchestrator.py:55-96`) faz retry por gate (`max_gate_retries=1`).
- **Abordagem escolhida:**
  1. Calcular sub-scores contínuos baseados em métricas objetivas proporcionais (comprimento vs. alvo, densidade de citações, proporção de bullets, ausência de vazamentos, cobertura de seções) e/ou avaliação estruturada via LLM quando online.
  2. Quando a nota global ou de homologação ficar `< 85.0`, executar um ciclo incremental (até `3` ciclos) percorrendo as etapas que precisam de refinamento com as `diretrizes_refatoracao`, preservando o texto e precedentes já validados.

## 2. Remoção do Precedente Fixo (`pipeline-core`)

- **Estado atual:** `AcademicPaperImprover.aprimorar_paper` (`src/improver.py:128-136`) cria `PrecedenteJudicialSchema(processo="REsp 1.845.234/SP", ...)` incondicionalmente após `mcp_client.buscar_teses_vinculantes(state.tema)`.
- **Abordagem escolhida:** Parsear/registrar os precedentes reais retornados pelo MCP quando a resposta for válida e não vazia; acionar `obter_precedentes_fallback_por_tema(state.tema)` de `src/domain_fallbacks.py` apenas em exceção/modo offline.

## 3. Acervo Remoto Supabase Storage + Qdrant Cloud (`clients-and-rag`)

- **Estado atual:** `RagStore` (`src/rag_store.py`) lê e grava `.md` com YAML Frontmatter em `corpus/` local.
- **Alternativas avaliadas:**
  - *SDKs oficiais (`supabase`, `qdrant-client`)* vs. *REST HTTP direto via `httpx` (já instalado em `pyproject.toml`)*.
  - Usar `httpx.AsyncClient` / `httpx.Client` diretamente contra a API REST do Supabase Storage (`/storage/v1/object/...`) e Qdrant Cloud (`/collections/.../points...`) reduz drasticamente o peso de dependências para portabilidade entre notebooks, mantendo compatibilidade total com `MockTransport` nos testes! Caso embeddings densos sejam necessários sem modelo local pesado, pode-se usar embedding via OpenRouter/endpoint configurado ou payload/full-text + vetor determinístico/API, mantendo a interface pública do `RagStore` compatível com os agentes e testes.

## 4. Suporte Bilíngue PT/ES e Tradução (`agents`, `export-and-import`, `web-and-cli`)

- **Estado atual:** Prompts, pré-textuais ABNT (`Resumo`/`Abstract`, `Palavras-chave`/`Keywords`, `Referências`) e UI assumem Português.
- **Abordagem escolhida:** Adicionar `idioma: Literal["pt", "es"] = "pt"` em `DocumentoAcademicoState`, `GeneratePaperRequest` e CLI (`--idioma`); parametrizar prompts e cabeçalhos pré-textuais para PT/ES; adicionar função de tradução (`traduzir_manuscrito`) e endpoint `POST /api/translate` (além de botão/seletor na SPA `src/static/index.html`).

## 5. Persistência Local de Jobs em SQLite (`web-and-cli`)

- **Estado atual:** `JOBS_STORE: Dict[str, Dict[str, Any]] = {}` em `src/web_jobs.py:17` vive apenas em RAM.
- **Abordagem escolhida:** Usar `sqlite3` (biblioteca padrão do Python, zero instalação extra) em `config.output_dir / "jobs.db"` (ou `config.base_dir / "data/jobs.db"`). A cada atualização de status/log, persistir o job em JSON serializado na tabela `jobs(job_id TEXT PRIMARY KEY, status TEXT, created_at TEXT, updated_at TEXT, payload_json TEXT)` e executar poda `DELETE FROM jobs WHERE job_id NOT IN (SELECT job_id FROM jobs ORDER BY created_at DESC LIMIT 50)`.
