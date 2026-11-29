# Fluxograma — `export-and-import` (`compilar_pdf` e `compilar_docx`)

```mermaid
flowchart TD
    A["Markdown Consolidado (.md)"] --> B{"compilar_pdf"}
    B --> C{"ReportLab disponível?"}
    C -- "Sim" --> D["gerar_pdf_reportlab"]
    D -- "Sucesso" --> OUT["Retorna .pdf"]
    D -- "Falha" --> E
    C -- "Não" --> E{"Pandoc + TeX/Typst no PATH?"}
    E -- "Sim" --> F["Tenta tectonic/lualatex/xelatex/pdflatex/typst"]
    F -- "Sucesso" --> OUT
    F -- "Falha" --> G["gerar_pdf_abnt_nativo (PDF 1.4 bytes)"]
    E -- "Não" --> G
    G --> OUT
```
