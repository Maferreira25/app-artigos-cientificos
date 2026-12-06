import os
import tempfile
from html import escape
from pathlib import Path
from typing import List

from src.schemas import DocumentoAcademicoState, FigureArtifactSchema, FigurePlanSchema


class FigureAgent:
    """Gera figuras simples e auditaveis a partir do estado academico."""

    @staticmethod
    def validar_plano(plano: FigurePlanSchema) -> None:
        if not plano.fonte_dados.strip():
            raise ValueError("Uma figura verificavel precisa indicar sua fonte de dados.")
        if not plano.objetivo.strip() or not plano.secao_destino.strip():
            raise ValueError("Uma figura precisa de objetivo e secao de destino.")

    def gerar_diagrama_metodologico(
        self,
        state: DocumentoAcademicoState,
        output_dir: Path,
        figure_id: str = "metodologia",
    ) -> FigureArtifactSchema:
        plano = FigurePlanSchema(
            figure_id=figure_id,
            titulo="Fluxo metodologico da pesquisa",
            tipo="FLUXOGRAMA",
            fonte_dados="DocumentoAcademicoState",
            objetivo="Representar as etapas metodologicas declaradas no trabalho.",
            secao_destino="3. Metodologia",
        )
        self.validar_plano(plano)
        output_dir.mkdir(parents=True, exist_ok=True)
        etapas = [
            "Problema e hipotese",
            "Revisao bibliografica",
            "Analise jurisprudencial",
            "Conclusoes",
        ]
        if state.desenho_metodologico.strip():
            etapas[2] = "Analise: " + state.desenho_metodologico.strip()[:70]
        labels = [escape(item) for item in etapas]
        width, height, box_w, box_h, gap = 760, 190, 160, 64, 20
        boxes = []
        for index, label in enumerate(labels):
            x = 20 + index * (box_w + gap)
            boxes.append(
                f'<rect x="{x}" y="60" width="{box_w}" height="{box_h}" rx="8" fill="#eef4ff" stroke="#1f4b99"/>'
                f'<text x="{x + box_w / 2}" y="94" text-anchor="middle" font-family="Arial" font-size="14">{label}</text>'
            )
            if index < len(labels) - 1:
                arrow_x = x + box_w
                boxes.append(f'<line x1="{arrow_x}" y1="92" x2="{arrow_x + gap}" y2="92" stroke="#1f4b99" stroke-width="2" marker-end="url(#arrow)"/>')
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            '<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L6,3 z" fill="#1f4b99"/></marker></defs>'
            '<text x="380" y="28" text-anchor="middle" font-family="Arial" font-size="18" font-weight="bold">Fluxo metodologico da pesquisa</text>'
            + "".join(boxes)
            + '</svg>'
        )
        path = (output_dir / f"{figure_id}.svg").resolve()
        if not path.is_relative_to(output_dir.resolve()):
            raise ValueError("Caminho de figura fora do diretorio de saida.")
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as temp_file:
                temp_file.write(svg)
                temp_file.flush()
                os.fsync(temp_file.fileno())
            os.replace(temp_name, path)
        except Exception:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass
            raise
        return FigureArtifactSchema(
            figure_id=figure_id,
            titulo=plano.titulo,
            caminho=str(path),
            fonte_dados=plano.fonte_dados,
            secao_destino=plano.secao_destino,
        )
