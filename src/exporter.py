import os
import tempfile
from pathlib import Path
from typing import Optional, List
from src.schemas import DocumentoAcademicoState, TipoDocumentoEnum
from src.config import config
from src.sanitizer import sanitizar_texto_academico
from src.export_renderers.markdown_utils import anotar_fontes_verificadas
from src.figure_agent import FigureAgent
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

    def gerar_markdown_consolidado(
        self,
        state: DocumentoAcademicoState,
        figure_paths: Optional[List[Path]] = None,
    ) -> Path:
        """Consolida todos os capítulos, pareceres e referências em um único documento Markdown ABNT NBR 6022 / 14724."""
        safe_titulo = "".join(
            c for c in (state.titulo or "artigo_doutorado")
            if c.isalnum() or c in (" ", "_", "-")
        ).strip().replace(" ", "_")
        if not safe_titulo:
            safe_titulo = "artigo_doutorado"
        md_file = self.output_dir / f"{safe_titulo}.md"

        is_tese = state.tipo_documento == TipoDocumentoEnum.PROJETO_TESE
        pendente = state.status_geral != "HOMOLOGADO_SUCESSO"

        autores_informados = state.autores != DocumentoAcademicoState.model_fields["autores"].default_factory()
        filiacoes_informadas = state.filiacoes != DocumentoAcademicoState.model_fields["filiacoes"].default_factory()
        autores = (["Autoria pendente de identificação"] if pendente and not autores_informados else state.autores) or ([
            "Pesquisador Acadêmico (Doutorando em Direito)",
            "Prof. Orientador Dr. (Docente Permanente)"
        ])
        filiacoes = (["Afiliação pendente de identificação"] if pendente and not filiacoes_informadas else state.filiacoes) or ([
            "Pontifícia Universidade Católica - Programa de Pós-Graduação em Direito",
            "Pontifícia Universidade Católica - Escola de Direito e Sociedade"
        ])

        resumo_texto = state.resumo or f"Resumo pendente de revisão para o trabalho sobre {state.tema}."
        if state.palavras_chave:
            palavras_chave_str = ". ".join(k.strip(". ") for k in state.palavras_chave if k.strip(". ")) + "."
        else:
            palavras_chave_str = "Pendente de definição." if pendente else "Precedentes Vinculantes. Segurança Jurídica. Tutela Efetiva. STJ."

        titulo_en = state.titulo_en or f"Critical Analysis and Legal Effectiveness on {state.tema}"
        abstract_texto = state.abstract or "Abstract pending review."
        if state.keywords:
            keywords_str = ". ".join(k.strip(". ") for k in state.keywords if k.strip(". ")) + "."
        else:
            keywords_str = "Pending definition." if pendente else "Binding Precedents. Legal Certainty. Judicial Protection. Superior Court of Justice."

        tipo_badge = (
            "Projeto de Tese / Trabalho de Conclusão de Curso (ABNT NBR 15287 / 14724)"
            if is_tese else
            "Artigo Científico de Periódico Qualis A (ABNT NBR 6022)"
        )

        rotulos = obter_rotulos_idioma(getattr(state, "idioma", "pt"))
        linhas = [
            f"# {state.titulo or ('Projeto de Tese de Doutoramento' if is_tese else 'Artigo Científico')}",
            "",
            *([f"**Trabalho pendente de validação — {state.status_geral}.**", ""] if pendente else []),
            f"**{autores[0]}**",
            f"*{filiacoes[0]}*",
            "",
            f"**{autores[1] if len(autores) > 1 else ('Orientação pendente de identificação' if pendente else 'Docente Orientador')}**",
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
        notas = {}
        fontes = state.referencias_registradas or state.artigos_pesquisados_web
        for titulo_capitulo in chaves_ordenadas:
            texto = state.capitulos[titulo_capitulo]
            texto_limpo = sanitizar_texto_academico(texto)
            if texto_limpo:
                texto_limpo = anotar_fontes_verificadas(texto_limpo, fontes, notas)
                if not texto_limpo.startswith("#"):
                    linhas.append(f"# {titulo_capitulo}\n\n{texto_limpo.strip()}")
                else:
                    linhas.append(texto_limpo.strip())
                linhas.append("\n---\n")

        if state.conclusao and not any("conclus" in k.lower() or "considerações" in k.lower() or "consideraciones" in k.lower() for k in chaves_ordenadas):
            texto_limpo_conc = sanitizar_texto_academico(state.conclusao)
            if texto_limpo_conc:
                texto_limpo_conc = anotar_fontes_verificadas(texto_limpo_conc, fontes, notas)
                linhas.append(f"# {rotulos['conclusao']}\n\n{texto_limpo_conc.strip()}")
                linhas.append("\n---\n")

        if notas:
            linhas.extend(["## Notas", ""])
            for numero, conteudo in sorted(notas.values()):
                linhas.extend([f"[^{numero}]: {conteudo}", ""])

        referencias = gerar_referencias_tematicas(state)
        linhas.append(f"# {rotulos['referencias']}")
        linhas.append("")
        for ref in referencias:
            linhas.append(ref)
            linhas.append("")

        valid_figures = []
        output_root = self.output_dir.resolve()
        for figure_path in figure_paths or []:
            candidate = Path(figure_path).resolve()
            if candidate.is_file() and candidate.is_relative_to(output_root):
                valid_figures.append(candidate)
        for figure_path in valid_figures:
            linhas.extend([
                "",
                "## Figura metodológica",
                "",
                f"![Diagrama metodológico]({figure_path.name})",
                "",
                "Fonte: elaboração própria a partir do DocumentoAcademicoState.",
                "",
            ])

        fd, temp_name = tempfile.mkstemp(
            prefix=f".{md_file.name}.", suffix=".tmp", dir=md_file.parent
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as temp_file:
                temp_file.write("\n".join(linhas))
                temp_file.flush()
                os.fsync(temp_file.fileno())
            os.replace(temp_name, md_file)
        except Exception:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass
            raise
        return md_file

    def compilar_docx(self, md_path: Path) -> Optional[Path]:
        return self._docx_renderer.compilar_docx(md_path)

    def compilar_pdf(self, md_path: Path) -> Optional[Path]:
        return self._pdf_renderer.compilar_pdf(md_path)

    def gerar_diagrama_metodologico(self, state: DocumentoAcademicoState) -> Path:
        artifact = FigureAgent().gerar_diagrama_metodologico(state, self.output_dir)
        return Path(artifact.caminho)

    def _gerar_pdf_reportlab(self, markdown_text: str, pdf_path: Path) -> Optional[Path]:
        return self._pdf_renderer.gerar_pdf_reportlab(markdown_text, pdf_path)

    def _gerar_docx_nativo(self, markdown_text: str, docx_path: Path) -> Optional[Path]:
        return self._docx_renderer.gerar_docx_nativo(markdown_text, docx_path)

    def _gerar_pdf_abnt_nativo(self, markdown_text: str, pdf_path: Path) -> Optional[Path]:
        return self._pdf_renderer.gerar_pdf_abnt_nativo(markdown_text, pdf_path)
