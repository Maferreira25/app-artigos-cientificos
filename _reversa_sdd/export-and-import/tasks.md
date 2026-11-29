# `export-and-import`, Tarefas de Implementação

> Sequência executável para a unit `export-and-import`. Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Pré-requisitos
- [ ] `src/schemas.py`, `src/sanitizer.py` e `src/domain_fallbacks.py` implementados
- [ ] Extra `[documents]` (`reportlab`, `python-docx`, `pymupdf`, `pypdf`) instalado para cobertura completa

## Tarefas
- [ ] T-01, Implementar `resolver_ambiente_tex` em `src/utils/tex_env.py` (`src/utils/tex_env.py:6-19`) 🟢
- [ ] T-02, Implementar `markdown_utils.py` com ordenação canônica e referências ABNT (`src/export_renderers/markdown_utils.py:1-79`) 🟢
- [ ] T-03, Implementar `DocxRenderer` e `PdfRenderer` (`src/export_renderers/docx_renderer.py`, `pdf_renderer.py`) 🟢
- [ ] T-04, Implementar fachada `AcademicExporter` (`src/exporter.py:25-160`) 🟢
- [ ] T-05, Implementar `AcademicPaperImporter` para `.md`, `.txt`, `.docx` e `.pdf` (`src/importer.py:10-161`) 🟢

## Tarefas de Teste
- [ ] TT-01, Testar geração PDF (ReportLab/Pandoc), DOCX e reimportação em `tests/test_web_and_pdf.py`
- [ ] TT-02, Testar fallback PDF nativo sem Pandoc/LaTeX em `tests/test_web_and_pdf.py`
- [ ] TT-03, Testar ordenação canônica e referências em `tests/test_sanitizer_and_abnt_nbr6022.py`

## Ordem Sugerida
1. `T-01` e `T-02` fornecem utilitários neutros.
2. `T-03` e `T-04` compõem o exportador.
3. `T-05` fecha o ciclo de importação.

## Decisões Confirmadas para Evolução (🟢)
- 🟢 O sistema executará localmente (portátil entre notebooks com bibliotecas instaladas localmente) e deve suportar geração de artigos em **Português e Espanhol** (caracteres latinos de PT/ES atendidos por `cp1252` no fallback nativo e nos renderizadores locais). (`questions.md#pergunta-4`)
