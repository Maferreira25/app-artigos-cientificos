import logging
import re
import shutil
import subprocess
import textwrap
import unicodedata
from pathlib import Path

from src.config import config
from src.export_renderers.markdown_utils import (
    limpar_markdown_inline,
    obter_caminho_gravavel,
)
from src.utils.atomic_artifacts import substituir_artefato_atomico
from src.utils.tex_env import resolver_ambiente_tex

logger = logging.getLogger(__name__)

class _RodapeCheio(Exception):
    """O texto das notas excedeu a margem disponível nesta página."""


try:
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph, SimpleDocTemplate
    REPORTLAB_AVAILABLE = True
except ImportError:
    REPORTLAB_AVAILABLE = False

if REPORTLAB_AVAILABLE:
    class FootnotedParagraph(Paragraph):
        def __init__(self, text, style, note_ids=(), bulletText=None, **kwargs):
            super().__init__(text, style, bulletText=bulletText, **kwargs)
            self.note_ids = list(note_ids or ())

        def drawOn(self, canv, x, y, _sW=0):
            for number in self.note_ids:
                if number not in canv._page_footnotes:
                    canv._page_footnotes.append(number)
            return super().drawOn(canv, x, y, _sW)

    class ABNTNumberedCanvas(canvas.Canvas):
        """Canvas do ReportLab que calcula a paginação e insere no canto superior direito (ABNT NBR 14724)."""
        def __init__(self, *args, footnotes=None, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_page_states = []
            self._footnotes = footnotes or {}
            self._page_footnotes = []

        def showPage(self):
            self._saved_page_states.append(dict(self.__dict__))
            self._startPage()
            self._page_footnotes = []

        def save(self):
            num_pages = len(self._saved_page_states)
            for state in self._saved_page_states:
                self.__dict__.update(state)
                self.draw_footnotes()
                self.draw_page_number(num_pages)
                super().showPage()
            super().save()

        def draw_footnotes(self):
            if not self._page_footnotes or not self._footnotes:
                return
            self.setLineWidth(0.5)
            self.line(3 * cm, 4.6 * cm, 8 * cm, 4.6 * cm)
            y = 4.4 * cm
            style = ParagraphStyle("NotaRodape", fontName="Times-Roman", fontSize=8, leading=10)
            for number in self._page_footnotes:
                item = Paragraph(f"{number}. {PdfRenderer.formatar_tags_inline_reportlab(self._footnotes[number])}", style)
                _, height = item.wrap(16 * cm, 4 * cm)
                y -= height
                if y < 0.5 * cm:
                    raise _RodapeCheio
                item.drawOn(self, 3 * cm, y)
                y -= 3

        def draw_page_number(self, page_count):
            self.saveState()
            self.setFont("Times-Roman", 10)
            page_w, page_h = A4
            self.drawRightString(page_w - 2.0 * cm, page_h - 2.0 * cm, str(self._pageNumber))
            self.restoreState()


class PdfRenderer:
    """Renderizador de documentos acadêmicos PDF nas normas ABNT (ReportLab, Pandoc/TeX e Nativo)."""

    @staticmethod
    def formatar_tags_inline_reportlab(texto: str) -> str:
        """Formata marcações Markdown simples para tags XML suportadas pelo ReportLab Paragraph."""
        texto = texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        texto = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', texto)
        texto = re.sub(r'\*(.+?)\*', r'<i>\1</i>', texto)
        texto = re.sub(r'`(.+?)`', r'<font face="Courier">\1</font>', texto)
        texto = re.sub(r'\[\^(\d+)\]', r'<super>\1</super>', texto)
        return texto

    @staticmethod
    def escapar_pdf_bytes(texto: str) -> bytes:
        """Converte string Unicode para bytes WinAnsi (cp1252) escapados para literal PDF."""
        substituicoes = {
            "\u2014": "-",
            "\u2013": "-",
            "\u201c": '"',
            "\u201d": '"',
            "\u2018": "'",
            "\u2019": "'",
            "\u2026": "...",
            "\u2022": "-",
        }
        for orig, dest in substituicoes.items():
            texto = texto.replace(orig, dest)
        raw = texto.encode("cp1252", errors="replace")
        return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")

    def compilar_pdf(self, md_path: Path) -> Path | None:
        """Converte o arquivo Markdown para PDF nas normas ABNT com texto estritamente justificado."""
        if not md_path.exists():
            return None

        pdf_path = md_path.with_suffix(".pdf")
        markdown_text = md_path.read_text(encoding="utf-8")

        if REPORTLAB_AVAILABLE:
            try:
                res_pdf = self.gerar_pdf_reportlab(markdown_text, pdf_path)
                if res_pdf and res_pdf.exists() and res_pdf.stat().st_size > 0:
                    return res_pdf
            except Exception as exc:
                logger.warning("Compilação PDF via ReportLab falhou, tentando Pandoc: %s", exc)

        env = resolver_ambiente_tex()
        search_path = env.get("PATH")
        pandoc_bin = shutil.which("pandoc", path=search_path)
        if pandoc_bin:
            pdf_engines = ["tectonic", "lualatex", "xelatex", "pdflatex", "typst"]
            latex_template = config.templates_dir / "abnt_article.latex"
            for engine in pdf_engines:
                engine_bin = shutil.which(engine, path=search_path)
                if engine_bin:
                    try:
                        cmd = [pandoc_bin, str(md_path), "-o", str(pdf_path), f"--pdf-engine={engine_bin}"]
                        if engine != "typst" and latex_template.exists():
                            cmd.extend(["--template", str(latex_template)])
                        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=90)
                        if pdf_path.exists() and pdf_path.stat().st_size > 0:
                            return pdf_path
                    except Exception as exc:
                        logger.debug("Engine Pandoc '%s' falhou: %s", engine, exc)
                        continue

        try:
            target_pdf = self.gerar_pdf_abnt_nativo(markdown_text, pdf_path)
            return target_pdf if target_pdf and target_pdf.exists() else None
        except Exception as exc:
            logger.warning("Compilação PDF nativa falhou: %s", exc)
            return None

    def gerar_pdf_reportlab(self, markdown_text: str, pdf_path: Path) -> Path | None:
        """Gera PDF estritamente conforme as normas da ABNT (NBR 14724/6022/10520) com texto justificado."""
        if not REPORTLAB_AVAILABLE:
            return None
        markdown_text = unicodedata.normalize("NFC", markdown_text)
        footnotes = {
            int(number): content for number, content in re.findall(
                r"^\[\^(\d+)\]:\s*(.+)$", markdown_text, flags=re.MULTILINE
            )
        }

        estilo_corpo = ParagraphStyle(
            "ABNT_Corpo", fontName="Times-Roman", fontSize=12, leading=18.0,
            alignment=TA_JUSTIFY, firstLineIndent=1.25 * cm, spaceAfter=6.0
        )
        estilo_resumo = ParagraphStyle(
            "ABNT_Resumo", fontName="Times-Roman", fontSize=12, leading=14.0,
            alignment=TA_JUSTIFY, firstLineIndent=0, spaceAfter=6.0
        )
        estilo_citacao_longa = ParagraphStyle(
            "ABNT_CitacaoLonga", fontName="Times-Roman", fontSize=10, leading=12.0,
            alignment=TA_JUSTIFY, leftIndent=4.0 * cm, firstLineIndent=0, spaceBefore=6.0, spaceAfter=6.0
        )
        estilo_titulo_artigo = ParagraphStyle(
            "ABNT_TituloArtigo", fontName="Times-Bold", fontSize=13, leading=18.0,
            alignment=TA_CENTER, spaceAfter=14.0, keepWithNext=True
        )
        estilo_autoria = ParagraphStyle(
            "ABNT_Autoria", fontName="Times-Italic", fontSize=11, leading=14.0,
            alignment=TA_LEFT, firstLineIndent=0, spaceAfter=4.0
        )
        estilo_h1 = ParagraphStyle(
            "ABNT_H1", fontName="Times-Bold", fontSize=12, leading=18.0,
            alignment=TA_LEFT, firstLineIndent=0, spaceBefore=18.0, spaceAfter=10.0, keepWithNext=True
        )
        estilo_h2 = ParagraphStyle(
            "ABNT_H2", fontName="Times-Bold", fontSize=12, leading=16.0,
            alignment=TA_LEFT, firstLineIndent=0, spaceBefore=14.0, spaceAfter=8.0, keepWithNext=True
        )
        estilo_h3 = ParagraphStyle(
            "ABNT_H3", fontName="Times-BoldItalic", fontSize=12, leading=16.0,
            alignment=TA_LEFT, firstLineIndent=0, spaceBefore=12.0, spaceAfter=6.0, keepWithNext=True
        )
        estilo_referencia = ParagraphStyle(
            "ABNT_Referencia", fontName="Times-Roman", fontSize=12, leading=14.0,
            alignment=TA_LEFT, firstLineIndent=0, spaceAfter=8.0
        )

        story = []
        primeiro_h1 = True
        em_referencias = False

        for raw_line in markdown_text.splitlines():
            line = raw_line.strip()
            if not line or line == "---" or re.match(r"^\[\^\d+\]:", line):
                continue
            if footnotes and line == "## Notas":
                continue

            image_match = re.match(r"!\[([^]]*)\]\(([^)]+)\)", line)
            if image_match:
                caption = self.formatar_tags_inline_reportlab(
                    f"Figura: {image_match.group(1)} (arquivo SVG: {image_match.group(2)})"
                )
                story.append(Paragraph(caption, estilo_autoria))
            elif line.startswith("# "):
                texto_h1 = limpar_markdown_inline(line[2:])
                if "referência" in texto_h1.lower() or "referencia" in texto_h1.lower():
                    em_referencias = True
                if primeiro_h1:
                    primeiro_h1 = False
                    story.append(Paragraph(texto_h1.upper(), estilo_titulo_artigo))
                else:
                    story.append(Paragraph(texto_h1.upper(), estilo_h1))
            elif line.startswith("## "):
                story.append(Paragraph(limpar_markdown_inline(line[3:]), estilo_h2))
            elif line.startswith("### "):
                story.append(Paragraph(limpar_markdown_inline(line[4:]), estilo_h3))
            elif line.startswith(">"):
                story.append(FootnotedParagraph(self.formatar_tags_inline_reportlab(limpar_markdown_inline(line.lstrip(">").strip())),
                                               estilo_citacao_longa, [int(n) for n in re.findall(r"\[\^(\d+)\]", line)]))
            elif line.startswith("**") and ("Pesquisador" in line or "Prof." in line or "Orientador" in line or "Natureza da Obra" in line) or line.startswith("*") and ("Universidade" in line or "Programa" in line or "Escola" in line):
                story.append(Paragraph(self.formatar_tags_inline_reportlab(line), estilo_autoria))
            elif em_referencias:
                story.append(Paragraph(self.formatar_tags_inline_reportlab(line), estilo_referencia))
            elif "Palavras-chave:" in line or "Keywords:" in line or line.startswith("O presente artigo") or line.startswith("This scientific paper"):
                story.append(Paragraph(self.formatar_tags_inline_reportlab(line), estilo_resumo))
            else:
                story.append(FootnotedParagraph(self.formatar_tags_inline_reportlab(line), estilo_corpo,
                                               [int(n) for n in re.findall(r"\[\^(\d+)\]", line)]))

        target_path = obter_caminho_gravavel(pdf_path, "_abnt_justificado")
        try:
            def build_pdf(temporary: Path) -> None:
                doc = SimpleDocTemplate(
                    str(temporary), pagesize=A4,
                    leftMargin=3.0 * cm, rightMargin=2.0 * cm, topMargin=3.0 * cm,
                    bottomMargin=(5.0 if footnotes else 2.0) * cm
                )
                doc.build(story, canvasmaker=lambda *args, **kwargs: ABNTNumberedCanvas(
                    *args, footnotes=footnotes, **kwargs))

            substituir_artefato_atomico(target_path, build_pdf, suffix=".tmp.pdf")
            return target_path if target_path.exists() else None
        except _RodapeCheio:
            # Recompilar em notas finais somente se uma página efetivamente transbordou.
            com_notas_finais = re.sub(r"(?m)^\[\^(\d+)\]:\s*", r"\1. ", markdown_text)
            return self.gerar_pdf_reportlab(com_notas_finais, pdf_path)
        except Exception as exc:
            logger.warning("Falha ao construir PDF ReportLab: %s", exc)
            return None

    def gerar_pdf_abnt_nativo(self, markdown_text: str, pdf_path: Path) -> Path | None:
        """Gera arquivo PDF 1.4 estruturado nas normas ABNT NBR 14724 (A4, margens 3cm/2cm)."""
        page_w, page_h = 595.28, 841.89
        margin_left, margin_top, margin_right, margin_bottom = 85.04, 85.04, 56.69, 56.69
        blocos: list[tuple[str, int, float, float, float, str]] = []

        for raw_line in markdown_text.splitlines():
            line = raw_line.strip()
            if not line:
                blocos.append(("F1", 12, 18.0, 0.0, 6.0, ""))
                continue
            if line == "---":
                continue

            if line.startswith("# "):
                titulo = limpar_markdown_inline(line[2:])
                for wline in textwrap.wrap(titulo.upper(), width=62):
                    blocos.append(("F2", 14, 21.0, 0.0, 10.0, wline))
                blocos.append(("F1", 12, 12.0, 0.0, 4.0, ""))
            elif line.startswith("## "):
                for wline in textwrap.wrap(limpar_markdown_inline(line[3:]), width=68):
                    blocos.append(("F2", 13, 19.5, 0.0, 8.0, wline))
            elif line.startswith("### "):
                for wline in textwrap.wrap(limpar_markdown_inline(line[4:]), width=72):
                    blocos.append(("F2", 12, 18.0, 0.0, 6.0, wline))
            elif line.startswith(">"):
                for wline in textwrap.wrap(limpar_markdown_inline(line.lstrip(">").strip()), width=64):
                    blocos.append(("F3", 10, 13.0, 113.38, 2.0, wline))
            elif line.startswith("*") and line.endswith("*") and not line.startswith("**"):
                for wline in textwrap.wrap(limpar_markdown_inline(line), width=78):
                    blocos.append(("F3", 11, 16.0, 0.0, 2.0, wline))
            elif line.startswith("**") and "**" in line[2:]:
                for wline in textwrap.wrap(limpar_markdown_inline(line), width=78):
                    blocos.append(("F2", 12, 18.0, 0.0, 2.0, wline))
            else:
                for wline in textwrap.wrap(limpar_markdown_inline(line), width=80):
                    blocos.append(("F1", 12, 18.0, 0.0, 0.0, wline))

        paginas_streams: list[bytes] = []
        y_cursor = page_h - margin_top
        comandos_pagina: list[bytes] = []
        num_pagina = 1

        def fechar_pagina(num_pag: int, cmds: list[bytes]) -> bytes:
            header_cmd = (
                f"BT /F1 10 Tf {page_w - margin_right - 20:.2f} {page_h - 45.0:.2f} Td ({num_pag}) Tj ET"
            ).encode("ascii")
            return b"\n".join([header_cmd] + cmds)

        for font_key, font_size, leading, indent_x, space_before, text_line in blocos:
            y_cursor -= space_before
            if y_cursor - leading < margin_bottom:
                paginas_streams.append(fechar_pagina(num_pagina, comandos_pagina))
                comandos_pagina = []
                num_pagina += 1
                y_cursor = page_h - margin_top

            if text_line:
                x_pos = margin_left + indent_x
                escaped = self.escapar_pdf_bytes(text_line)
                comandos_pagina.append(
                    f"BT /{font_key} {font_size} Tf {x_pos:.2f} {y_cursor:.2f} Td (".encode("ascii") + escaped + b") Tj ET"
                )
            y_cursor -= leading

        if comandos_pagina or not paginas_streams:
            paginas_streams.append(fechar_pagina(num_pagina, comandos_pagina))

        objetos: list[bytes] = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Bold /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Italic /Encoding /WinAnsiEncoding >>",
        ]

        kids_refs: list[str] = []
        for stream_bytes in paginas_streams:
            page_obj_id = len(objetos) + 1
            content_obj_id = len(objetos) + 2
            kids_refs.append(f"{page_obj_id} 0 R")
            objetos.append(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_w:.2f} {page_h:.2f}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> "
                f"/Contents {content_obj_id} 0 R >>".encode("ascii")
            )
            objetos.append(
                f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii") + stream_bytes + b"\nendstream"
            )

        objetos[1] = f"<< /Type /Pages /Kids [{' '.join(kids_refs)}] /Count {len(kids_refs)} >>".encode("ascii")

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = [0]
        for idx, obj_bytes in enumerate(objetos, start=1):
            offsets.append(len(out))
            out.extend(f"{idx} 0 obj\n".encode("ascii") + obj_bytes + b"\nendobj\n")

        xref_pos = len(out)
        out.extend(f"xref\n0 {len(objetos) + 1}\n0000000000 65535 f \n".encode("ascii"))
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
        out.extend(f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))

        try:
            substituir_artefato_atomico(
                pdf_path,
                lambda temporary: temporary.write_bytes(bytes(out)),
                suffix=".tmp.pdf",
            )
            return pdf_path
        except PermissionError:
            alt_path = pdf_path.with_name(f"{pdf_path.stem}_atualizado.pdf")
            substituir_artefato_atomico(
                alt_path,
                lambda temporary: temporary.write_bytes(bytes(out)),
                suffix=".tmp.pdf",
            )
            return alt_path
