# `export-and-import`

> Contrato de requisitos da unit `export-and-import` (`src/exporter.py`, `src/importer.py`, `src/export_renderers/*`, `src/utils/tex_env.py`). Escala: 🟢 CONFIRMADO | 🟡 INFERIDO | 🔴 LACUNA.

## Visão Geral
Gerencia a ingestão de manuscritos existentes (`.md`, `.txt`, `.docx`, `.pdf`) para `DocumentoAcademicoState` e a compilação de documentos acadêmicos finais nas normas ABNT (`.md`, `.docx`, `.pdf`).

## Responsabilidades
- Converter arquivos `.md`, `.txt`, `.docx` e `.pdf` para texto Markdown e decompor em `DocumentoAcademicoState` (`AcademicPaperImporter`). 🟢
- Consolidar pré-textuais ABNT NBR 6022/6028, capítulos ordenados canonicamente e referências NBR 6023 (`AcademicExporter`). 🟢
- Renderizar `.docx` ABNT via `python-docx` ou Pandoc (`DocxRenderer`). 🟢
- Renderizar `.pdf` ABNT via ReportLab, Pandoc/TeX/Typst ou motor PDF 1.4 nativo (`PdfRenderer`). 🟢
- Resolver diretórios TeX/Pandoc no PATH sem acoplamento entre importador e exportador (`src/utils/tex_env.py`). 🟢

## Regras de Negócio
- Ordenação canônica força `1. Introdução` → `2. Marco/Referencial` → `3. Metodologia/Análise` → `4. Considerações/Conclusão`. (`src/export_renderers/markdown_utils.py:34-51`) 🟢
- Arquivos `.pdf`/`.docx` travados no Windows recebem sufixo alternativo (`_abnt_justificado`, `_atualizado`, `_v2`). (`src/export_renderers/markdown_utils.py:18-31`) 🟢
- Extensões diferentes de `.md`, `.txt`, `.markdown`, `.docx`, `.pdf` são rejeitadas com `ValueError`. (`src/importer.py:67-76`) 🟢

## Requisitos Funcionais

| ID | Requisito | Prioridade | Critério de Aceite |
|---|---|---|---|
| RF-01 | Importar `.md`, `.txt`, `.docx`, `.pdf` para `DocumentoAcademicoState` | Must | Extrai título, seções e infere tema/problema/hipótese |
| RF-02 | Gerar Markdown consolidado em ordem canônica ABNT | Must | Seção 1 precede demais capítulos e inclui Resumo/Abstract/Referências |
| RF-03 | Compilar `.pdf` e `.docx` mesmo sem Pandoc/LaTeX instalados | Must | Fallback nativo gera PDF 1.4 válido (`%PDF-1.4` ... `%%EOF`) |

## Requisitos Não Funcionais

| Tipo | Requisito inferido | Evidência no código | Confiança |
|---|---|---|---|
| Performance / Timeout | Timeout de 30s (import Pandoc), 60s (DOCX Pandoc) e 90s (PDF Pandoc) | `src/importer.py:22`, `docx_renderer.py:36`, `pdf_renderer.py:106` | 🟢 |
| Resiliência | Cadeia de 3 motores para PDF e 2 para DOCX | `src/export_renderers/pdf_renderer.py:78-117`, `docx_renderer.py:23-41` | 🟢 |

## Critérios de Aceitação

```gherkin
Dado um DocumentoAcademicoState com Seção 2 antes da Seção 1
Quando AcademicExporter.gerar_markdown_consolidado for executado
Então o arquivo Markdown gerado deve apresentar a Seção 1 antes da Seção 2

Dado um ambiente sem Pandoc e sem LaTeX no PATH
Quando AcademicExporter.compilar_pdf for chamado
Então o fallback nativo deve gerar um arquivo PDF 1.4 válido
```

## Prioridade (MoSCoW)

| Requisito | MoSCoW | Justificativa |
|---|---|---|
| Consolidação Markdown ABNT e ordenação canônica | Must | Base de todos os formatos de saída |
| Compilação PDF/DOCX com fallback nativo | Must | Garante entrega em estações Windows sem TeX |
| Importação de PDF/DOCX existentes | Should | Necessário para o fluxo `improve` |

## Rastreabilidade de Código

| Arquivo | Função / Classe | Cobertura |
|---|---|---|
| `src/exporter.py` | `AcademicExporter` | 🟢 |
| `src/importer.py` | `AcademicPaperImporter` | 🟢 |
| `src/export_renderers/markdown_utils.py` | `ordenar_chaves_capitulos`, `gerar_referencias_tematicas` | 🟢 |
| `src/export_renderers/docx_renderer.py` | `DocxRenderer` | 🟢 |
| `src/export_renderers/pdf_renderer.py` | `PdfRenderer`, `ABNTNumberedCanvas` | 🟢 |
| `src/utils/tex_env.py` | `resolver_ambiente_tex` | 🟢 |
