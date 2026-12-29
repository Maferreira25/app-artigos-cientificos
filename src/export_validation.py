import logging
from pathlib import Path

from src.schemas import ExportIssueSchema, ExportValidationReportSchema

logger = logging.getLogger(__name__)


class PdfExportValidator:
    """Valida artefatos PDF sem alterar o resultado dos Quality Gates."""

    def validar(self, pdf_path: Path) -> ExportValidationReportSchema:
        issues: list[ExportIssueSchema] = []
        if not pdf_path.exists() or not pdf_path.is_file():
            return ExportValidationReportSchema(
                status="REPROVADO",
                issues=[ExportIssueSchema(
                    severidade="ERROR",
                    elemento="arquivo",
                    problema="Arquivo PDF inexistente.",
                    sugestao="Reexecutar a compilacao do PDF.",
                )],
            )

        try:
            raw = pdf_path.read_bytes()
        except OSError as exc:
            return ExportValidationReportSchema(
                status="REPROVADO",
                issues=[ExportIssueSchema(
                    severidade="ERROR",
                    elemento="arquivo",
                    problema=f"Nao foi possivel ler o PDF: {exc}",
                    sugestao="Verificar permissoes e integridade do arquivo.",
                )],
            )

        if not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-256:]:
            issues.append(ExportIssueSchema(
                severidade="ERROR",
                elemento="estrutura",
                problema="Assinatura ou marcador final de PDF ausente.",
                sugestao="Usar outro renderer ou recompilar o arquivo.",
            ))

        pagina_total, texto, renderer = self._extrair_conteudo(pdf_path, issues)
        if pagina_total == 0:
            issues.append(ExportIssueSchema(
                severidade="ERROR",
                elemento="paginas",
                problema="Nenhuma pagina foi identificada.",
                sugestao="Recompilar o documento.",
            ))
        if not texto.strip():
            issues.append(ExportIssueSchema(
                severidade="ERROR",
                elemento="texto",
                problema="O PDF nao possui texto extraivel.",
                sugestao="Verificar o renderer e a camada textual do PDF.",
            ))
        else:
            texto_lower = texto.lower()
            if "refer" not in texto_lower:
                issues.append(ExportIssueSchema(
                    severidade="WARNING",
                    elemento="referencias",
                    problema="Nao foi detectada uma secao de referencias.",
                    sugestao="Verificar a consolidacao bibliografica.",
                ))

        if any(issue.severidade == "ERROR" for issue in issues):
            status = "REPROVADO"
        elif issues:
            status = "APROVADO_COM_ALERTAS"
        else:
            status = "APROVADO"
        return ExportValidationReportSchema(
            status=status,
            pagina_total=pagina_total,
            issues=issues,
            renderer=renderer,
        )

    @staticmethod
    def _extrair_conteudo(
        pdf_path: Path,
        issues: list[ExportIssueSchema],
    ) -> tuple[int, str, str | None]:
        try:
            import fitz  # type: ignore
            with fitz.open(pdf_path) as document:
                return len(document), "\n".join(page.get_text() for page in document), "pymupdf"
        except ImportError:
            pass
        except Exception as exc:
            logger.debug("Falha na leitura PyMuPDF: %s", exc)

        try:
            from pypdf import PdfReader  # type: ignore
            reader = PdfReader(str(pdf_path))
            return len(reader.pages), "\n".join(page.extract_text() or "" for page in reader.pages), "pypdf"
        except ImportError:
            issues.append(ExportIssueSchema(
                severidade="WARNING",
                elemento="extracao",
                problema="Nenhum extrator de texto PDF opcional esta instalado.",
                sugestao="Instalar o extra documents para validacao textual completa.",
            ))
        except Exception as exc:
            issues.append(ExportIssueSchema(
                severidade="ERROR",
                elemento="extracao",
                problema=f"Falha ao extrair texto do PDF: {exc}",
                sugestao="Verificar a integridade do PDF.",
            ))
        return 0, "", None


def validar_entrega(md: Path, documentos: list[Path | None]) -> None:
    """Confere o conteúdo entregue, inclusive em retomadas de execução."""
    import re
    import unicodedata

    from src.importer import AcademicPaperImporter

    def normalizar(texto: str) -> str:
        texto = re.sub(r"\[\^\d+\]", "", texto)
        return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", texto).casefold())

    original = md.read_text(encoding="utf-8")
    if not original.strip() or re.search(
        r"mini curr[ií]culo aqui|pesquisador acadêmico \(doutorando|prof\. orientador dr\. \(docente|"
        r"artigo científico de periódico qualis|abstract pending review|resumo pendente de revisão",
        original, re.IGNORECASE,
    ):
        raise ValueError("EXP-01 Manuscrito vazio ou com marcador editorial.")
    trechos = []
    for linha in original.splitlines():
        if linha.startswith(("[^", "![", "Fonte: elaboração própria")):
            continue
        chave = normalizar(linha.split("Disponível em:")[0])
        if len(chave) >= 10:
            trechos.append(chave)
    importer = AcademicPaperImporter()
    for arquivo in documentos:
        if not arquivo or not arquivo.is_file():
            raise ValueError("EXP-01 Arquivo solicitado não foi gerado.")
        try:
            if arquivo.suffix.lower() == ".pdf":
                import pymupdf
                with pymupdf.open(arquivo) as pdf:
                    # A numeração, as chamadas sobrescritas e as notas do ReportLab
                    # são extraídas no meio da frase quando o parágrafo muda de página.
                    texto = normalizar("".join(
                        span["text"] for pagina in pdf
                        for bloco in pagina.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]
                        for linha in bloco.get("lines", []) for span in linha["spans"]
                        if span["size"] > 8 and not (
                            span["size"] <= 10 and span["text"].strip().isdigit()
                        )
                    ))
            else:
                texto = normalizar(importer.carregar_arquivo(arquivo))
        except Exception as exc:
            raise ValueError(f"EXP-01 Falha ao reabrir {arquivo.suffix}.") from exc
        if not texto:
            raise ValueError(f"EXP-01 Arquivo {arquivo.suffix} sem texto.")
        for trecho in trechos:
            # A paginação pode inserir números e notas no meio de um parágrafo.
            if trecho not in texto and any(trecho[i:i+40] not in texto
                                          for i in range(0, len(trecho), 40)
                                          if len(trecho[i:i+40]) >= 10):
                raise ValueError(f"EXP-01 Passagem ausente ou alterada em {arquivo.suffix}: {trecho[:45]}")
