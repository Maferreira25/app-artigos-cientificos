import pytest

from src.figure_agent import FigureAgent
from src.exporter import AcademicExporter
from src.importer import AcademicPaperImporter
from src.schemas import DocumentoAcademicoState, FigurePlanSchema


def test_figure_agent_gera_diagrama_svg_verificavel(tmp_path):
    state = DocumentoAcademicoState(
        titulo="Artigo",
        tema="Tema",
        desenho_metodologico="Analise documental e jurimetria descritiva.",
    )
    artifact = FigureAgent().gerar_diagrama_metodologico(state, tmp_path)
    path = tmp_path / "metodologia.svg"
    assert artifact.caminho == str(path.resolve())
    assert path.exists()
    assert "Fluxo metodologico" in path.read_text(encoding="utf-8")


def test_figure_agent_rejeita_plano_sem_fonte():
    plano = FigurePlanSchema(
        figure_id="f1",
        titulo="Figura",
        tipo="GRAFICO",
        fonte_dados="",
        objetivo="Objetivo",
        secao_destino="3. Metodologia",
    )
    with pytest.raises(ValueError):
        FigureAgent.validar_plano(plano)


def test_exporter_remove_temporario_se_gravacao_atomica_falhar(tmp_path, monkeypatch):
    def fail_replace(_source, _target):
        raise OSError("filesystem indisponivel")

    monkeypatch.setattr("src.exporter.os.replace", fail_replace)
    exporter = AcademicExporter(output_dir=tmp_path)
    state = DocumentoAcademicoState(titulo="Artigo", tema="Tema")

    with pytest.raises(OSError, match="filesystem indisponivel"):
        exporter.gerar_markdown_consolidado(state)

    assert list(tmp_path.glob("*.tmp")) == []


def test_exporter_referencia_figura_metodologica_no_markdown(tmp_path):
    figure_path = tmp_path / "metodologia.svg"
    figure_path.write_text("<svg></svg>\n", encoding="utf-8")
    state = DocumentoAcademicoState(titulo="Artigo", tema="Tema")

    markdown = AcademicExporter(output_dir=tmp_path).gerar_markdown_consolidado(
        state, figure_paths=[figure_path]
    ).read_text(encoding="utf-8")

    assert "## Figura metodológica" in markdown
    assert "![Diagrama metodológico](metodologia.svg)" in markdown


def test_renderers_preservam_legenda_da_figura(tmp_path):
    markdown_path = tmp_path / "artigo.md"
    markdown_path.write_text(
        "# Artigo\n\n## Figura metodológica\n\n"
        "![Diagrama metodológico](metodologia.svg)\n",
        encoding="utf-8",
    )
    exporter = AcademicExporter(output_dir=tmp_path)

    docx_path = exporter.compilar_docx(markdown_path)
    pdf_path = exporter.compilar_pdf(markdown_path)

    assert docx_path is not None
    assert pdf_path is not None
    assert "Figura: Diagrama metodológico" in AcademicPaperImporter().carregar_arquivo(docx_path)
    assert "Figura: Diagrama metodológico" in AcademicPaperImporter().carregar_arquivo(pdf_path)
