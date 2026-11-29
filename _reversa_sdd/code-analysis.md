# Análise Técnica de Código — `app-artigos-cientificos`

> Gerado pelo **Archaeologist** (Reversa) | Nível: `detalhado` | Escala de confiança: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA

---

## 1. Módulo `agents` (`src/agents/`)

- **Propósito:** 🟢 Implementar o Revisor Geral (`ChiefAcademicReviewer`) e os 5 agentes especialistas do pipeline acadêmico.
- **Arquivos principais:**
  - `src/agents/chief_academic_reviewer.py` (310 linhas)
  - `src/agents/epistemic_agent.py` (106 linhas)
  - `src/agents/literature_review_agent.py` (130 linhas)
  - `src/agents/methodology_agent.py` (79 linhas)
  - `src/agents/sectional_writer_agent.py` (378 linhas)
  - `src/agents/defense_validator_agent.py` (102 linhas)
- **Fluxos de controle e algoritmos-chave:**
  - `ChiefAcademicReviewer._calcular_score_e_status`: 🟢 calcula média aritmética simples dos 4 critérios (`rigor_conceitual`, `coerencia_estrutural`, `ineditismo`, `fidelidade_metodologica`). `APROVADO` exige `score_global >= 90.0` e `len(diretrizes) == 0`; `APROVADO_COM_RESSALVAS_MENORES` exige `score_global >= threshold` (padrão `85.0`); abaixo disso, `REJEITADO_EXIGE_REFATORACAO` (`autorizacao_avanco = False`).
  - `avaliar_gate_4_redacao_seccional`: 🟢 exige capítulos não vazios (`>= 150` chars cada), executa `verificar_vazamentos`, exige `calcular_proporcao_bullets <= 0.15` e verifica se o primeiro capítulo inicia com `"1."` ou `"introdução"`.
  - `EpistemicAgent.formular_problema_e_hipotese`: 🟢 consulta `mapear_overruling` via MCP, envia prompt com `recorte_tematico` opcional ao LLM e extrai `PROBLEMA`, `HIPÓTESE` e `MARCO TEÓRICO` via `_extrair_secao_epistemica`; se ausentes/curtos (`< 30` chars) ou em exceção, aplica fallback determinístico.
  - `DefenseValidatorAgent.auditar_citacoes_contra_corpus`: 🟢 extrai citações (`REsp|AREsp|RE|ADI|ADC|ADPF|RMS|HC`) via regex e valida presença no `RagStore` ou em `state.precedentes_mcp`.

---

## 2. Módulo `pipeline-core` (`src/`)

- **Propósito:** 🟢 Orquestração dos Quality Gates, aprimoramento de papers existentes, schemas de estado, configuração e catálogo de fallbacks.
- **Arquivos principais:**
  - `src/orchestrator.py` (167 linhas)
  - `src/improver.py` (342 linhas)
  - `src/schemas.py` (112 linhas)
  - `src/config.py` (45 linhas)
  - `src/domain_fallbacks.py` (82 linhas)
- **Fluxos de controle e algoritmos-chave:**
  - `AcademicPipelineOrchestrator._executar_gate_com_retry`: 🟢 executa cada Gate (1 a 5) com até `max_gate_retries` (padrão `1`) retentativas guiadas pelas `diretrizes_refatoracao` do Revisor; no Gate 6 executa homologação final.
  - `AcademicPaperImprover.aprimorar_paper`: 🟢 3 fases: (1) diagnóstico inicial (Gates 1, 4, 5 + auditoria de citações), (2) enriquecimento via MCP + refatoração seccional via LLM (pulando seções `< 50` chars), (3) reavaliação completa (Gates 1–6) e geração do artigo + Dossiê da Banca.
  - `PipelineConfig`: 🟢 lê variáveis de ambiente via `os.getenv` após `load_dotenv(..., override=False)` sem efeitos colaterais no `import`; `ensure_directories()` é chamado na CLI/Web.

---

## 3. Módulo `clients-and-rag` (`src/`)

- **Propósito:** 🟢 Comunicação assíncrona com serviços externos (MCP, OpenRouter, bases acadêmicas) e armazenamento/higienização local.
- **Arquivos principais:**
  - `src/mcp_client.py` (115 linhas)
  - `src/llm.py` (95 linhas)
  - `src/web_researcher.py` (245 linhas)
  - `src/rag_store.py` (102 linhas)
  - `src/sanitizer.py` (328 linhas)
- **Fluxos de controle e algoritmos-chave:**
  - `JurisprudenciaMcpClient.call_tool`: 🟢 JSON-RPC 2.0 (`tools/call`). Em erro `-32602` / `"Unknown tool"` / `"not found"`, faz fallback automático para `pesquisar_jurisprudencia`.
  - `LlmClient.generate`: 🟢 3 tentativas; trata HTTP `402` reduzindo `max_tokens` com base na regex `can only afford (\d+)` (mínimo `350`); remove blocos `<think>...</think>`; suporta `fallback_model` na tentativa 0; retorna texto simulado quando `api_key` está vazia.
  - `AcademicWebResearcher.pesquisar_tudo`: 🟢 dispara buscas paralelas (`asyncio.gather`) em OpenAlex, Crossref e DuckDuckGo (`site:bdjur.stj.jus.br`, `site:scielo.br`), deduplicando por título normalizado até `max_total`.
  - `RagStore.salvar_documento`: 🟢 sanitiza `doc_id` (`Path(doc_id).name` + regex) evitando path traversal e persiste Markdown com YAML Frontmatter.

---

## 4. Módulo `export-and-import` (`src/`)

- **Propósito:** 🟢 Ingestão de manuscritos (`.md`, `.txt`, `.docx`, `.pdf`) e compilação ABNT (`.md`, `.docx`, `.pdf`).
- **Arquivos principais:**
  - `src/importer.py` (161 linhas)
  - `src/exporter.py` (160 linhas)
  - `src/export_renderers/markdown_utils.py`, `docx_renderer.py`, `pdf_renderer.py`
  - `src/utils/tex_env.py`
- **Fluxos de controle e algoritmos-chave:**
  - `AcademicPaperImporter.parsear_para_estado`: 🟢 extrai título (`# `), decompõe seções por cabeçalhos `#{1,3}` e infere `problema`, `hipotese` e `tema` via regex.
  - `ordenar_chaves_capitulos`: 🟢 ordenação canônica ABNT NBR 6022 (1. Introdução → 2. Marco/Referencial → 3. Metodologia/Análise → 4. Considerações/Conclusão → numeração explícita → demais).
  - `PdfRenderer.compilar_pdf`: 🟢 cadeia de 3 prioridades: (1) ReportLab (`ABNTNumberedCanvas`), (2) Pandoc + engines TeX/Typst (`tectonic`, `lualatex`, `xelatex`, `pdflatex`, `typst`), (3) gerador PDF 1.4 nativo em bytes (`WinAnsiEncoding`).

---

## 5. Módulo `web-and-cli` (`src/`)

- **Propósito:** 🟢 Exposição do sistema via linha de comando (Typer/Rich) e API/SPA Web (FastAPI/HTML).
- **Arquivos principais:**
  - `src/cli.py` (231 linhas)
  - `src/web.py` (175 linhas)
  - `src/web_jobs.py` (212 linhas)
  - `src/web_history.py` (74 linhas)
- **Fluxos de controle e algoritmos-chave:**
  - `src/web.py`: 🟢 rotas `/`, `/api/config`, `/api/generate`, `/api/improve`, `/api/jobs/{job_id}`, `/api/history`, `/api/preview/{filename}`, `/api/download/{filename}` (com compilação sob demanda de `.pdf`/`.docx`).
  - `resolver_caminho_seguro_output`: 🟢 garante confinamento estrito em `config.output_dir.resolve()` contra path traversal.
  - `JOBS_STORE`: 🟢 dicionário em memória no processo (`src/web_jobs.py`), atualizado via `registrar_evento_job`.
