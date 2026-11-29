# ADR-003: Exportação ABNT em Camadas (ReportLab, Pandoc/TeX e Motor PDF Nativo)

- **Data:** 2026-11-11 / 2026-11-16 (commits `e74923b`, `b0bdcdc`, `105c5ff`, `e7033e9`)
- **Status:** Aceito (🟢 CONFIRMADO)

## Contexto
Ambientes Windows locais frequentemente não possuem LaTeX/MiKTeX ou Pandoc instalados, mas o usuário precisa receber PDF e DOCX formatados segundo normas ABNT (NBR 14724, 6022, 6023, 10520) sem falhas de compilação.

## Decisão
Implementar cadeia de renderização resiliente (`src/export_renderers/`):
- **PDF:** (1) ReportLab com `ABNTNumberedCanvas` e `TA_JUSTIFY` → (2) Pandoc com `tectonic`/`lualatex`/`xelatex`/`pdflatex`/`typst` → (3) Gerador PDF 1.4 nativo em bytes (`WinAnsiEncoding`).
- **DOCX:** (1) `python-docx` nativo ABNT → (2) Pandoc `--standalone`.

## Alternativas consideradas
- **Exigir Pandoc + LuaLaTeX obrigatoriamente:** rejeitada pelo alto atrito de instalação em estações Windows.

## Consequências
- **Positivas:** Exportação garantida mesmo sem ferramentas externas instaladas; alta fidelidade tipográfica quando ReportLab/`python-docx` estão presentes.
- **Negativas:** Manutenção de múltiplos renderizadores (mitigada pela modularização em `src/export_renderers/`).
