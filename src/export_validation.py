import logging
from pathlib import Path
from typing import List, Optional, Tuple

from src.schemas import ExportIssueSchema, ExportValidationReportSchema

logger = logging.getLogger(__name__)


class PdfExportValidator:
    """Valida artefatos PDF sem alterar o resultado dos Quality Gates."""

    def validar(self, pdf_path: Path) -> ExportValidationReportSchema:
        issues: List[ExportIssueSchema] = []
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
        issues: List[ExportIssueSchema],
    ) -> Tuple[int, str, Optional[str]]:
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
