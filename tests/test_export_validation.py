from src.export_validation import PdfExportValidator
from src.exporter import AcademicExporter


def test_pdf_export_validator_aprova_pdf_textual(tmp_path):
    md = tmp_path / "artigo.md"
    md.write_text("# Artigo\n\nTexto academico.\n\n# Referencias\n\nFonte.", encoding="utf-8")
    pdf = AcademicExporter(output_dir=tmp_path).compilar_pdf(md)
    assert pdf is not None
    report = PdfExportValidator().validar(pdf)
    assert report.status in {"APROVADO", "APROVADO_COM_ALERTAS"}


def test_pdf_export_validator_rejeita_arquivo_invalido(tmp_path):
    pdf = tmp_path / "invalido.pdf"
    pdf.write_bytes(b"not a pdf")
    report = PdfExportValidator().validar(pdf)
    assert report.status == "REPROVADO"
    assert any(issue.severidade == "ERROR" for issue in report.issues)


def test_pdf_export_validator_rejeita_caminho_inexistente(tmp_path):
    report = PdfExportValidator().validar(tmp_path / "ausente.pdf")
    assert report.status == "REPROVADO"
