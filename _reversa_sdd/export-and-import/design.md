# `export-and-import`, Design Técnico

> Design técnico da unit `export-and-import`. Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Interface

| Símbolo | Assinatura | Retorno | Observação |
|---|---|---|---|
| `AcademicExporter.gerar_markdown_consolidado` | `(state: DocumentoAcademicoState)` | `Path` | Consolida pré-textuais, capítulos e referências 🟢 |
| `AcademicExporter.compilar_docx` | `(md_path: Path)` | `Optional[Path]` | Delega a `DocxRenderer` 🟢 |
| `AcademicExporter.compilar_pdf` | `(md_path: Path)` | `Optional[Path]` | Delega a `PdfRenderer` 🟢 |
| `AcademicPaperImporter.carregar_arquivo` | `(arquivo_path: Path \| str)` | `str` | Lê `.md/.txt/.docx/.pdf` 🟢 |
| `AcademicPaperImporter.parsear_para_estado` | `(texto_markdown: str, titulo_fallback=None)` | `DocumentoAcademicoState` | Decompõe cabeçalhos `#{1,3}` 🟢 |
| `resolver_ambiente_tex` | `()` | `Dict[str, str]` | Inclui Scoop, MiKTeX e Pandoc no `PATH` 🟢 |

## Fluxo Principal
1. `AcademicExporter` atua como fachada sobre `markdown_utils`, `DocxRenderer` e `PdfRenderer`. (`src/exporter.py:25-160`) 🟢
2. `PdfRenderer.compilar_pdf` tenta ReportLab → Pandoc/TeX/Typst → motor PDF 1.4 nativo em bytes (`WinAnsiEncoding`). (`src/export_renderers/pdf_renderer.py:78-117`) 🟢
3. `AcademicPaperImporter` usa `resolver_ambiente_tex()` para localizar Pandoc (DOCX) e `fitz`/`pypdf` (PDF). (`src/importer.py:13-76`) 🟢

## Fluxos Alternativos
- **Arquivo bloqueado no Windows:** `obter_caminho_gravavel` tenta sufixos alternativos antes de falhar. (`src/export_renderers/markdown_utils.py:18-31`) 🟢
- **PDF sem texto extraível:** `converter_pdf_para_markdown` levanta `RuntimeError`. (`src/importer.py:59`) 🟢

## Dependências
- `src/schemas.py`, `src/config.py`, `src/sanitizer.py`, `src/domain_fallbacks.py`.
- Bibliotecas opcionais: `reportlab`, `python-docx`, `pymupdf`, `pypdf`.

## Decisões de Design Identificadas

| Decisão | Evidência no código | Confiança |
|---|---|---|
| Padrão Fachada em `AcademicExporter` delegando para `src/export_renderers/` | `src/exporter.py:25-160` | 🟢 |
| Utilitário neutro `src/utils/tex_env.py` eliminando dependência de `importer` sobre `exporter` | `src/utils/tex_env.py:6-19` | 🟢 |

## Estado Interno
`AcademicExporter` mantém `output_dir` e instâncias de `DocxRenderer` e `PdfRenderer`; `AcademicPaperImporter` guarda `env` e `pandoc_bin`. 🟢

## Observabilidade
- `importer.py`, `docx_renderer.py` e `pdf_renderer.py` registram fallbacks e falhas via `logger.debug` / `logger.warning`. 🟢

## Riscos e Lacunas
- 🟢 O motor PDF 1.4 nativo converte caracteres para `cp1252` (`errors="replace"`, `/Encoding /WinAnsiEncoding` em `src/export_renderers/pdf_renderer.py:66,79,285-287`), substituindo símbolos fora do WinAnsi por `?`. [Revisão: confirmado no código]
