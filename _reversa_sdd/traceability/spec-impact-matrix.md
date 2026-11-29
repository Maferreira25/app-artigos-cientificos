# Spec Impact Matrix — `app-artigos-cientificos`

> Gerado pelo **Architect** (Reversa) | 🟢 CONFIRMADO

| Módulo Origem | Impacta diretamente | Motivo do Acoplamento |
|---|---|---|
| `pipeline-core` (`schemas.py`, `config.py`) | `agents`, `clients-and-rag`, `export-and-import`, `web-and-cli` | Define o contrato central `DocumentoAcademicoState` e `PipelineConfig` |
| `clients-and-rag` (`mcp_client.py`, `llm.py`, `rag_store.py`, `sanitizer.py`) | `agents`, `pipeline-core`, `export-and-import` | Fornece dados externos, inferência LLM e higienização de texto |
| `agents` (`chief_academic_reviewer.py`, especialistas) | `pipeline-core` (`orchestrator.py`, `improver.py`) | Produz o conteúdo de cada Gate e decide `autorizacao_avanco` |
| `export-and-import` (`exporter.py`, `importer.py`, `export_renderers/*`) | `web-and-cli`, `pipeline-core` (`improver.py`) | Converte entrada `.pdf/.docx/.md` em estado e estado em artefatos finais |
| `src/utils/tex_env.py` | `export-and-import` (`importer.py`, `docx_renderer.py`, `pdf_renderer.py`) | Utilitário neutro para resolução de PATH (Pandoc/MiKTeX/Scoop) |
| `web-and-cli` (`web.py`, `web_jobs.py`, `web_history.py`, `cli.py`) | Nenhum módulo interno (camada de borda) | Apenas consome `pipeline-core` e `export-and-import` |
