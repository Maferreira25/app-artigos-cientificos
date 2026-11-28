import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from fastapi import HTTPException

from src.config import config

logger = logging.getLogger(__name__)


def resolver_caminho_seguro_output(filename: str) -> Path:
    """Garante confinamento estrito dentro de config.output_dir contra path traversal."""
    safe_name = Path(filename).name
    if not safe_name or safe_name in (".", ".."):
        raise HTTPException(status_code=400, detail="Caminho de arquivo inválido.")
    out_root = config.output_dir.resolve()
    target = (out_root / safe_name).resolve()
    try:
        target.relative_to(out_root)
    except ValueError:
        raise HTTPException(status_code=400, detail="Caminho de arquivo inválido.")
    return target


def listar_historico_output() -> List[Dict[str, Any]]:
    """Lista o histórico de todos os papers e dossiês gerados na pasta output/."""
    config.ensure_directories()
    items: List[Dict[str, Any]] = []

    md_files = sorted(
        config.output_dir.glob("*.md"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    for md_file in md_files:
        stem = md_file.stem
        is_dossie = stem.startswith("Dossie_Banca_Doutorado_")
        docx_file = md_file.with_suffix(".docx")
        pdf_file = md_file.with_suffix(".pdf")
        dossie_candidate = config.output_dir / f"Dossie_Banca_Doutorado_{stem}.md"

        try:
            text_content = md_file.read_text(encoding="utf-8")
        except Exception as exc:
            logger.warning("Falha ao ler arquivo de histórico '%s': %s", md_file, exc)
            text_content = ""

        first_line = next((l.strip() for l in text_content.splitlines() if l.strip()), stem)
        titulo_legivel = first_line.lstrip("#").strip() if first_line.startswith("#") else stem.replace("_", " ")

        stat = md_file.stat()
        if is_dossie:
            tipo_badge_hist = "DOSSIÊ DA BANCA"
        elif "**Natureza da Obra:** Projeto de Tese" in text_content:
            tipo_badge_hist = "PROJETO DE TESE"
        elif "**Natureza da Obra:** Artigo Científico" in text_content:
            tipo_badge_hist = "ARTIGO CIENTÍFICO"
        else:
            tipo_badge_hist = "ARTIGO / TESE"

        items.append({
            "id": stem,
            "titulo": titulo_legivel,
            "tipo": tipo_badge_hist,
            "is_dossie": is_dossie,
            "created_at": datetime.fromtimestamp(stat.st_mtime).strftime("%d/%m/%Y %H:%M"),
            "size_kb": round(stat.st_size / 1024.0, 1),
            "preview": text_content[:360].strip(),
            "files": {
                "md": md_file.name,
                "docx": docx_file.name,
                "pdf": pdf_file.name,
                "has_docx": docx_file.exists(),
                "has_pdf": pdf_file.exists(),
                "dossie_md": dossie_candidate.name if (not is_dossie and dossie_candidate.exists()) else None,
            },
        })

    return items
