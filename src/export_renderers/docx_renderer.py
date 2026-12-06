import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional
from src.export_renderers.markdown_utils import limpar_markdown_inline, obter_caminho_gravavel
from src.utils.atomic_artifacts import substituir_artefato_atomico
from src.utils.tex_env import resolver_ambiente_tex

logger = logging.getLogger(__name__)

try:
    import docx
    from docx.opc.constants import CONTENT_TYPE, RELATIONSHIP_TYPE
    from docx.opc.packuri import PackURI
    from docx.opc.part import XmlPart
    from docx.oxml import OxmlElement
    from docx.oxml.ns import nsdecls
    from docx.oxml import parse_xml
    from docx.shared import Cm, Pt
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    PYTHON_DOCX_AVAILABLE = True
except ImportError:
    PYTHON_DOCX_AVAILABLE = False


class DocxRenderer:
    """Renderizador de documentos acadêmicos DOCX nas normas ABNT."""

    def compilar_docx(self, md_path: Path) -> Optional[Path]:
        """Converte o arquivo Markdown para DOCX formatado estritamente nas normas ABNT."""
        if not md_path.exists():
            return None
        docx_path = md_path.with_suffix(".docx")
        markdown_text = md_path.read_text(encoding="utf-8")

        if PYTHON_DOCX_AVAILABLE:
            res_docx = self.gerar_docx_nativo(markdown_text, docx_path)
            if res_docx and res_docx.exists():
                return res_docx

        env = resolver_ambiente_tex()
        pandoc_bin = shutil.which("pandoc", path=env.get("PATH"))
        if pandoc_bin:
            try:
                temporary = docx_path.with_name(f".{docx_path.name}.tmp.docx")
                try:
                    cmd = [pandoc_bin, str(md_path), "-o", str(temporary), "--standalone"]
                    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=60)
                    os.replace(temporary, docx_path)
                except Exception:
                    temporary.unlink(missing_ok=True)
                    raise
                return docx_path if docx_path.exists() else None
            except Exception as exc:
                logger.warning("Compilação DOCX via Pandoc falhou: %s", exc)
                return None
        return None

    def gerar_docx_nativo(self, markdown_text: str, docx_path: Path) -> Optional[Path]:
        """Gera DOCX conforme normas ABNT (margens 3/3/2/2, Times 12, justificado, 1.25cm indent, 1.5 espaçamento)."""
        if not PYTHON_DOCX_AVAILABLE:
            return None
        try:
            doc = docx.Document()
            notas = {
                int(numero): conteudo for numero, conteudo in re.findall(
                    r"^\[\^(\d+)\]:\s*(.+)$", markdown_text, flags=re.MULTILINE
                )
            }
            if notas:
                raiz = parse_xml(f"<w:footnotes {nsdecls('w')}/>")
                for numero, conteudo in sorted(notas.items()):
                    nota = OxmlElement("w:footnote")
                    nota.set(docx.oxml.ns.qn("w:id"), str(numero))
                    paragrafo = OxmlElement("w:p")
                    texto = OxmlElement("w:t")
                    texto.text = f"{numero}. {conteudo}"
                    run = OxmlElement("w:r")
                    run.append(texto)
                    paragrafo.append(run)
                    nota.append(paragrafo)
                    raiz.append(nota)
                parte = XmlPart(
                    PackURI("/word/footnotes.xml"), CONTENT_TYPE.WML_FOOTNOTES, raiz, doc.part.package
                )
                doc.part.relate_to(parte, RELATIONSHIP_TYPE.FOOTNOTES)
            section = doc.sections[0]
            section.top_margin = Cm(3.0)
            section.left_margin = Cm(3.0)
            section.right_margin = Cm(2.0)
            section.bottom_margin = Cm(2.0)

            em_referencias = False
            primeiro_h1 = True

            for raw_line in markdown_text.splitlines():
                line = raw_line.strip()
                if not line or line == "---":
                    continue
                if notas and (line == "## Notas" or re.match(r"^\[\^\d+\]:", line)):
                    continue

                image_match = re.match(r"!\[([^]]*)\]\(([^)]+)\)", line)
                if image_match:
                    p = doc.add_paragraph()
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p.paragraph_format.space_before = Pt(8)
                    p.paragraph_format.space_after = Pt(8)
                    run = p.add_run(f"Figura: {image_match.group(1)} (arquivo SVG: {image_match.group(2)})")
                    run.font.name = "Times New Roman"
                    run.font.size = Pt(10)
                    run.italic = True
                elif line.startswith("# "):
                    texto_h1 = limpar_markdown_inline(line[2:])
                    if "referência" in texto_h1.lower() or "referencia" in texto_h1.lower():
                        em_referencias = True
                    p = doc.add_paragraph()
                    p.paragraph_format.first_line_indent = Cm(0)
                    p.paragraph_format.space_before = Pt(14)
                    p.paragraph_format.space_after = Pt(8)
                    p.paragraph_format.keep_with_next = True
                    if primeiro_h1:
                        primeiro_h1 = False
                        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        run = p.add_run(texto_h1)
                        run.font.name = "Times New Roman"
                        run.font.size = Pt(13)
                        run.bold = True
                    else:
                        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                        run = p.add_run(texto_h1)
                        run.font.name = "Times New Roman"
                        run.font.size = Pt(12)
                        run.bold = True
                elif line.startswith("## "):
                    sub = limpar_markdown_inline(line[3:])
                    p = doc.add_paragraph()
                    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                    p.paragraph_format.first_line_indent = Cm(0)
                    p.paragraph_format.space_before = Pt(12)
                    p.paragraph_format.space_after = Pt(6)
                    p.paragraph_format.keep_with_next = True
                    run = p.add_run(sub)
                    run.font.name = "Times New Roman"
                    run.font.size = Pt(12)
                    run.bold = True
                elif line.startswith("### "):
                    sub3 = limpar_markdown_inline(line[4:])
                    p = doc.add_paragraph()
                    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                    p.paragraph_format.first_line_indent = Cm(0)
                    p.paragraph_format.space_before = Pt(10)
                    p.paragraph_format.space_after = Pt(4)
                    p.paragraph_format.keep_with_next = True
                    run = p.add_run(sub3)
                    run.font.name = "Times New Roman"
                    run.font.size = Pt(12)
                    run.bold = True
                    run.italic = True
                elif line.startswith(">"):
                    cit = limpar_markdown_inline(line.lstrip(">").strip())
                    p = doc.add_paragraph()
                    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                    p.paragraph_format.left_indent = Cm(4.0)
                    p.paragraph_format.first_line_indent = Cm(0)
                    p.paragraph_format.line_spacing = 1.0
                    p.paragraph_format.space_before = Pt(6)
                    p.paragraph_format.space_after = Pt(6)
                    for parte in re.split(r"(\[\^\d+\])", cit):
                        if not parte:
                            continue
                        marcador = re.fullmatch(r"\[\^(\d+)\]", parte)
                        run = p.add_run("" if marcador else parte)
                        run.font.name = "Times New Roman"
                        run.font.size = Pt(9 if marcador else 10)
                        run.font.superscript = bool(marcador)
                        if marcador:
                            referencia = OxmlElement("w:footnoteReference")
                            referencia.set(docx.oxml.ns.qn("w:id"), marcador.group(1))
                            run._r.append(referencia)
                elif em_referencias:
                    limpo = limpar_markdown_inline(line)
                    p = doc.add_paragraph()
                    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                    p.paragraph_format.first_line_indent = Cm(0)
                    p.paragraph_format.line_spacing = 1.0
                    p.paragraph_format.space_after = Pt(6)
                    run = p.add_run(limpo)
                    run.font.name = "Times New Roman"
                    run.font.size = Pt(12)
                elif "Palavras-chave:" in line or "Keywords:" in line or line.startswith("O presente artigo") or line.startswith("This scientific paper"):
                    limpo = limpar_markdown_inline(line)
                    p = doc.add_paragraph()
                    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                    p.paragraph_format.first_line_indent = Cm(0)
                    p.paragraph_format.line_spacing = 1.0
                    p.paragraph_format.space_after = Pt(6)
                    run = p.add_run(limpo)
                    run.font.name = "Times New Roman"
                    run.font.size = Pt(12)
                else:
                    limpo = limpar_markdown_inline(line)
                    p = doc.add_paragraph()
                    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                    p.paragraph_format.first_line_indent = Cm(1.25)
                    p.paragraph_format.line_spacing = 1.5
                    p.paragraph_format.space_after = Pt(6)
                    for parte in re.split(r"(\[\^\d+\])", limpo):
                        if not parte:
                            continue
                        marcador = re.fullmatch(r"\[\^(\d+)\]", parte)
                        run = p.add_run("" if marcador else parte)
                        run.font.name = "Times New Roman"
                        run.font.size = Pt(9 if marcador else 12)
                        run.font.superscript = bool(marcador)
                        if marcador:
                            referencia = OxmlElement("w:footnoteReference")
                            referencia.set(docx.oxml.ns.qn("w:id"), marcador.group(1))
                            run._r.append(referencia)

            target_docx = obter_caminho_gravavel(docx_path, "_abnt_justificado")
            substituir_artefato_atomico(
                target_docx,
                lambda temporary: doc.save(str(temporary)),
                suffix=".tmp.docx",
            )
            return target_docx if target_docx.exists() else None
        except Exception as exc:
            logger.warning("Falha na geração DOCX nativa: %s", exc)
            return None
