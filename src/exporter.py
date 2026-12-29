import os
import tempfile
from pathlib import Path

from src.config import config
from src.export_renderers import (
    PYTHON_DOCX_AVAILABLE,
    REPORTLAB_AVAILABLE,
    DocxRenderer,
    PdfRenderer,
    gerar_referencias_tematicas,
    limpar_markdown_inline,
    obter_caminho_gravavel,
    obter_rotulos_idioma,
    ordenar_chaves_capitulos,
)
from src.export_renderers.markdown_utils import anotar_fontes_verificadas
from src.figure_agent import FigureAgent
from src.sanitizer import sanitizar_texto_academico
from src.schemas import DocumentoAcademicoState, TipoDocumentoEnum
from src.utils.tex_env import resolver_ambiente_tex as _resolver_ambiente_tex

__all__ = [
    "PYTHON_DOCX_AVAILABLE",
    "REPORTLAB_AVAILABLE",
    "AcademicExporter",
    "_resolver_ambiente_tex",
]


class AcademicExporter:
    """Fachada de geração e compilação de Documentos Acadêmicos nas Normas ABNT (PDF / DOCX / MD)."""

    def __init__(self, output_dir: Path | str | None = None):
        self.output_dir = Path(output_dir) if output_dir else config.output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._docx_renderer = DocxRenderer()
        self._pdf_renderer = PdfRenderer()

    @staticmethod
    def _ordenar_chaves_capitulos(chaves: list[str]) -> list[str]:
        return ordenar_chaves_capitulos(chaves)

    def _gerar_referencias_tematicas(self, state: DocumentoAcademicoState) -> list[str]:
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
        figure_paths: list[Path] | None = None,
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
        if not pendente and state.versao_avaliada:
            from src.scientific_integrity import versao_cientifica
            if state.versao_avaliada != versao_cientifica(state):
                raise ValueError("EXP-01 Conteúdo alterado após a revisão. Reavaliar antes de exportar.")

        identificacao = []
        for indice, autor in enumerate(state.autores):
            if not autor.strip() or autor.startswith(("Pesquisador Acadêmico (Doutorando", "Prof. Orientador Dr. (Docente")):
                continue
            identificacao.append(f"**{autor.strip()}**")
            if indice < len(state.filiacoes) and state.filiacoes[indice].strip():
                identificacao.append(f"*{state.filiacoes[indice].strip()}*")
            identificacao.append("")
        if pendente and not identificacao:
            identificacao = ["**Autoria pendente de identificação**", ""]

        resumo_texto = state.resumo or f"Resumo pendente de revisão para o trabalho sobre {state.tema}."
        if state.palavras_chave:
            palavras_chave_str = "; ".join(k.strip(".; ") for k in state.palavras_chave if k.strip(".; ")) + "."
        else:
            palavras_chave_str = "Pendente de definição." if pendente else ""

        titulo_en = state.titulo_en or ""
        abstract_texto = state.abstract or "Abstract pending review."
        if state.keywords:
            keywords_str = "; ".join(k.strip(".; ") for k in state.keywords if k.strip(".; ")) + "."
        else:
            keywords_str = "Pending definition." if pendente else ""

        tipo_badge = (
            "Projeto de Tese / Trabalho de Conclusão de Curso (ABNT NBR 15287 / 14724)"
            if is_tese else
            "Artigo Científico (ABNT NBR 6022)"
        )

        rotulos = obter_rotulos_idioma(getattr(state, "idioma", "pt"))
        linhas = [
            f"# {state.titulo or ('Projeto de Tese de Doutoramento' if is_tese else 'Artigo Científico')}",
            "",
            *([f"**Trabalho pendente de validação — {state.status_geral}.**", ""] if pendente else []),
            *identificacao,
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

    def gerar_parecer_cientifico(self, state: DocumentoAcademicoState) -> Path:
        """Um relatório por execução, inclusive quando o manuscrito é bloqueado."""
        import json
        from uuid import uuid4

        destino = self.output_dir / f"parecer-cientifico-{uuid4().hex}.md"
        linhas = [
            "# Parecer científico", "", f"Trabalho — {state.titulo}",
            f"Estado da revisão do texto — {state.status_geral}",
            f"Versão avaliada — {state.versao_avaliada or 'pendente'}",
            f"Método solicitado — {state.metodo_solicitado}",
            f"Método executado — {state.metodo_executado}",
            state.desenho_metodologico, "", "## Seleção e proveniência",
            json.dumps(state.selecao_bibliografica, ensure_ascii=False),
            str(state.dados_jurimetria.get("mcp", "")),
            f"DataJud — {'síntese separada da amostra' if state.dados_jurimetria.get('datajud') else 'sem dados'}",
            *[f"- {p.tribunal} {p.processo}, {p.data_julgamento} ({p.descricao_recorte if p.origem == 'nexus' else p.origem or 'origem pendente'})"
              for p in state.precedentes_mcp],
            *[f"- Lei {n.numero} — {n.url} ({n.fonte}, {n.data_acesso})" for n in state.normas_planalto],
            *[f"- {a.autores} ({a.ano}) — {a.titulo}" for a in state.referencias_registradas],
        ]
        if state.diagnostico_redacao:
            linhas.extend(["## Diagnóstico de redação", *state.diagnostico_redacao])
        if state.plano_contribuicao:
            linhas.append("## Plano de contribuição anterior à redação")
            linhas.extend(f"- {k.replace('_', ' ')} — {v}" for k, v in state.plano_contribuicao.items())
            linhas.append("## Matriz de premissas planejadas e recortes recuperados")
            for item in state.matriz_evidencias:
                linhas.extend([f"### {item['fonte']} — {item['referencia']}", item["premissa"],
                               f"> {item['trecho']}", f"Limite — {item['limite']}"])
                for campo in ("objecao", "resposta", "aplicacao"):
                    if item.get(campo):
                        rotulo = {"objecao": "Objeção", "resposta": "Resposta",
                                  "aplicacao": "Aplicação proposta pelo autor, sujeita a verificação"}[campo]
                        linhas.append(f"{rotulo} — {item[campo]}")
            linhas.append("## Revisão anterior à montagem e à banca final")
            linhas.extend(f"- {k} — {v}" for k, v in state.revisoes_secoes.items())
        if state.erro_contribuicao:
            linhas.append(state.erro_contribuicao)
        if state.amostra_judicial:
            linhas.extend(["## Amostra por decisão", state.amostra_judicial.model_dump_json(),
                           json.dumps(state.dados_jurimetria.get("resultado"), ensure_ascii=False)])
        for parecer in state.historico_pareceres or state.pareceres_gates.values():
            linhas.extend(["", f"## {parecer.gate_avaliado.value} — {parecer.score_global:.2f}",
                           parecer.diagnostico_critico])
            linhas.extend(f"- {d.topico_ou_paragrafo} — {d.problema_identificado} {d.instrucao_correcao}"
                          for d in parecer.diretrizes_refatoracao)
        linhas.extend(["", state.parecer_banca, "",
                       "O parecer automático não substitui a avaliação externa nem a inspeção do arquivo renderizado."])
        destino.write_text("\n\n".join(linhas), encoding="utf-8")
        return destino

    def compilar_docx(self, md_path: Path) -> Path | None:
        return self._docx_renderer.compilar_docx(md_path)

    def compilar_pdf(self, md_path: Path) -> Path | None:
        return self._pdf_renderer.compilar_pdf(md_path)

    def gerar_diagrama_metodologico(self, state: DocumentoAcademicoState) -> Path:
        artifact = FigureAgent().gerar_diagrama_metodologico(state, self.output_dir)
        return Path(artifact.caminho)

    def _gerar_pdf_reportlab(self, markdown_text: str, pdf_path: Path) -> Path | None:
        return self._pdf_renderer.gerar_pdf_reportlab(markdown_text, pdf_path)

    def _gerar_docx_nativo(self, markdown_text: str, docx_path: Path) -> Path | None:
        return self._docx_renderer.gerar_docx_nativo(markdown_text, docx_path)

    def _gerar_pdf_abnt_nativo(self, markdown_text: str, pdf_path: Path) -> Path | None:
        return self._pdf_renderer.gerar_pdf_abnt_nativo(markdown_text, pdf_path)
