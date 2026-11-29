from pathlib import Path
from typing import Optional, List
from src.schemas import DocumentoAcademicoState, TipoDocumentoEnum
from src.config import config
from src.sanitizer import sanitizar_texto_academico
from src.utils.tex_env import resolver_ambiente_tex as _resolver_ambiente_tex
from src.export_renderers import (
    DocxRenderer,
    PdfRenderer,
    PYTHON_DOCX_AVAILABLE,
    REPORTLAB_AVAILABLE,
    limpar_markdown_inline,
    obter_caminho_gravavel,
    obter_rotulos_idioma,
    ordenar_chaves_capitulos,
    gerar_referencias_tematicas,
)

__all__ = [
    "AcademicExporter",
    "PYTHON_DOCX_AVAILABLE",
    "REPORTLAB_AVAILABLE",
    "_resolver_ambiente_tex",
]


class AcademicExporter:
    """Fachada de geração e compilação de Documentos Acadêmicos nas Normas ABNT (PDF / DOCX / MD)."""

    def __init__(self, output_dir: Optional[Path | str] = None):
        self.output_dir = Path(output_dir) if output_dir else config.output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._docx_renderer = DocxRenderer()
        self._pdf_renderer = PdfRenderer()

    @staticmethod
    def _ordenar_chaves_capitulos(chaves: List[str]) -> List[str]:
        return ordenar_chaves_capitulos(chaves)

    def _gerar_referencias_tematicas(self, state: DocumentoAcademicoState) -> List[str]:
        return gerar_referencias_tematicas(state)

    @staticmethod
    def _formatar_tags_inline_reportlab(texto: str) -> str:
        return PdfRenderer.formatar_tags_inline_reportlab(texto)

    @staticmethod
    def _obter_caminho_gravavel(caminho_base: Path, sufixo_padrao: str = "_abnt_justificado") -> Path:
        return obter_caminho_gravavel(caminho_base, sufixo_padrao)

    @staticmethod
    def _limpar_markdown_inline(texto: str) -> str:
        return limpar_markdown_inline(texto)

    @staticmethod
    def _escapar_pdf_bytes(texto: str) -> bytes:
        return PdfRenderer.escapar_pdf_bytes(texto)

    def gerar_markdown_consolidado(self, state: DocumentoAcademicoState) -> Path:
        """Consolida todos os capítulos, pareceres e referências em um único documento Markdown ABNT NBR 6022 / 14724."""
        safe_titulo = "".join(
            c for c in (state.titulo or "artigo_doutorado")
            if c.isalnum() or c in (" ", "_", "-")
        ).strip().replace(" ", "_")
        if not safe_titulo:
            safe_titulo = "artigo_doutorado"
        md_file = self.output_dir / f"{safe_titulo}.md"

        is_tese = state.tipo_documento == TipoDocumentoEnum.PROJETO_TESE

        autores = state.autores or [
            "Pesquisador Acadêmico (Doutorando em Direito)",
            "Prof. Orientador Dr. (Docente Permanente)"
        ]
        filiacoes = state.filiacoes or [
            "Pontifícia Universidade Católica - Programa de Pós-Graduação em Direito",
            "Pontifícia Universidade Católica - Escola de Direito e Sociedade"
        ]

        resumo_texto = state.resumo or (
            f"O presente {'projeto de tese' if is_tese else 'artigo científico'} investiga o tema '{state.tema}' "
            f"sob o enfoque da integridade do ordenamento jurídico e da segurança jurisprudencial. "
            f"A partir de metodologia dedutiva articulada à jurimetria descritiva das decisões dos tribunais superiores, "
            f"sustenta-se a imperatividade de critérios uniformes na estabilização dos precedentes qualificados. "
            f"Os resultados demonstram a necessidade de coibir oscilações pretorianas e resguardar a proteção material dos direitos."
        )
        if state.palavras_chave:
            palavras_chave_str = ". ".join(k.strip(". ") for k in state.palavras_chave if k.strip(". ")) + "."
        else:
            palavras_chave_str = "Precedentes Vinculantes. Segurança Jurídica. Tutela Efetiva. STJ."

        titulo_en = state.titulo_en or f"Critical Analysis and Legal Effectiveness on {state.tema}"
        abstract_texto = state.abstract or (
            f"This study investigates '{state.tema}' focusing on legal certainty and the integrity of the judicial system. "
            f"Employing a deductive and empirical methodology based on superior court precedents, it argues for objective standards "
            f"to stabilize qualified case law. The findings underscore the importance of ensuring effective fundamental protection "
            f"and preventing arbitrary decisional divergence."
        )
        if state.keywords:
            keywords_str = ". ".join(k.strip(". ") for k in state.keywords if k.strip(". ")) + "."
        else:
            keywords_str = "Binding Precedents. Legal Certainty. Judicial Protection. Superior Court of Justice."

        tipo_badge = (
            "Projeto de Tese / Trabalho de Conclusão de Curso (ABNT NBR 15287 / 14724)"
            if is_tese else
            "Artigo Científico de Periódico Qualis A (ABNT NBR 6022)"
        )

        rotulos = obter_rotulos_idioma(getattr(state, "idioma", "pt"))
        linhas = [
            f"# {state.titulo or ('Projeto de Tese de Doutoramento' if is_tese else 'Artigo Científico')}",
            "",
            f"**{autores[0]}**",
            f"*{filiacoes[0]}*",
            "",
            f"**{autores[1] if len(autores) > 1 else 'Docente Orientador'}**",
            f"*{filiacoes[1] if len(filiacoes) > 1 else filiacoes[0]}*",
            "",
            f"**Natureza da Obra:** {tipo_badge}",
            "",
            "---",
            "",
            f"## {rotulos['resumo']}",
            resumo_texto,
            "",
            f"**{rotulos['palavras_chave']}:** {palavras_chave_str}",
            "",
            "---",
            "",
            f"## {rotulos['abstract']}: {titulo_en}",
            abstract_texto,
            "",
            f"**{rotulos['keywords']}:** {keywords_str}",
            "",
            "---",
            ""
        ]

        chaves_ordenadas = ordenar_chaves_capitulos(list(state.capitulos.keys()))
        for titulo_capitulo in chaves_ordenadas:
            texto = state.capitulos[titulo_capitulo]
            texto_limpo = sanitizar_texto_academico(texto)
            if texto_limpo:
                if not texto_limpo.startswith("#"):
                    linhas.append(f"# {titulo_capitulo}\n\n{texto_limpo.strip()}")
                else:
                    linhas.append(texto_limpo.strip())
                linhas.append("\n---\n")

        if state.conclusao and not any("conclus" in k.lower() or "considerações" in k.lower() or "consideraciones" in k.lower() for k in chaves_ordenadas):
            texto_limpo_conc = sanitizar_texto_academico(state.conclusao)
            if texto_limpo_conc:
                linhas.append(f"# {rotulos['conclusao']}\n\n{texto_limpo_conc.strip()}")
                linhas.append("\n---\n")

        referencias = gerar_referencias_tematicas(state)
        linhas.append(f"# {rotulos['referencias']}")
        linhas.append("")
        for ref in referencias:
            linhas.append(ref)
            linhas.append("")

        md_file.write_text("\n".join(linhas), encoding="utf-8")
        return md_file

    def compilar_docx(self, md_path: Path) -> Optional[Path]:
        return self._docx_renderer.compilar_docx(md_path)

    def compilar_pdf(self, md_path: Path) -> Optional[Path]:
        return self._pdf_renderer.compilar_pdf(md_path)

    def _gerar_pdf_reportlab(self, markdown_text: str, pdf_path: Path) -> Optional[Path]:
        return self._pdf_renderer.gerar_pdf_reportlab(markdown_text, pdf_path)

    def _gerar_docx_nativo(self, markdown_text: str, docx_path: Path) -> Optional[Path]:
        return self._docx_renderer.gerar_docx_nativo(markdown_text, docx_path)

    def _gerar_pdf_abnt_nativo(self, markdown_text: str, pdf_path: Path) -> Optional[Path]:
        return self._pdf_renderer.gerar_pdf_abnt_nativo(markdown_text, pdf_path)
