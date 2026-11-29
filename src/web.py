import logging
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, BackgroundTasks
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from src.config import config
from src.schemas import TipoDocumentoEnum
from src.exporter import AcademicExporter
from src.rag_store import RagStore
from src.web_history import (
    listar_historico_output,
    resolver_caminho_seguro_output as _resolver_caminho_seguro_output,
)
from src.web_jobs import (
    GATE_LABELS,
    GATE_ORDER,
    JOBS_STORE,
    GeneratePaperRequest,
    TranslatePaperRequest,
    criar_job,
    obter_job,
    executar_job_geracao,
    executar_job_melhoria,
    executar_job_traducao,
)

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    config.ensure_directories()
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(
    title="StrictoSensu AI — Plataforma de Artigos e Teses de Doutorado",
    version="1.3.0",
    description="Interface Web para Geração Autônoma e Elevação de Papers para Banca de Doutorado (ABNT PDF/DOCX)",
    lifespan=_lifespan,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR), check_dir=False), name="static")


@app.get("/", response_class=HTMLResponse)
async def index_page():
    """Serve a interface web principal."""
    html_file = STATIC_DIR / "index.html"
    if not html_file.exists():
        raise HTTPException(status_code=404, detail="Interface index.html não encontrada.")
    return HTMLResponse(content=html_file.read_text(encoding="utf-8"))


@app.get("/api/config")
async def get_system_config():
    """Retorna informações de configuração dos modelos e servidor MCP para exibição no painel."""
    try:
        store = RagStore()
        docs = store.listar_documentos()
        corpus_count = len(docs)
    except Exception:
        corpus_count = 0
    return {
        "mcp_url": config.mcp_url,
        "approval_threshold": config.approval_threshold,
        "corpus_count": corpus_count,
        "models": {
            "supervisor": config.model_supervisor,
            "literature": config.model_literature,
            "methodology": config.model_methodology,
            "writer": config.model_writer,
            "defense": config.model_defense,
        },
        "gates": [GATE_LABELS[k] for k in GATE_ORDER],
    }


@app.post("/api/generate")
async def start_generate_paper(req: GeneratePaperRequest, background_tasks: BackgroundTasks):
    """Inicia um job assíncrono para gerar um novo paper/tese do zero."""
    job_id = criar_job(
        mode="GENERATE",
        titulo=req.titulo,
        tema=req.tema,
        threshold=req.threshold,
        initial_log=f"Iniciando pipeline para '{req.titulo}'...",
    )
    background_tasks.add_task(executar_job_geracao, job_id, req)
    return {"job_id": job_id, "status": "QUEUED"}


@app.post("/api/improve")
async def start_improve_paper(
    background_tasks: BackgroundTasks,
    arquivo: Optional[UploadFile] = File(None),
    texto_colado: Optional[str] = Form(None),
    titulo: Optional[str] = Form(None),
    tipo_documento: TipoDocumentoEnum = Form(TipoDocumentoEnum.ARTIGO_CIENTIFICO),
    threshold: float = Form(85.0),
    gerar_pdf: bool = Form(True),
    gerar_docx: bool = Form(True),
):
    """Inicia um job assíncrono para revisar e aprimorar um paper existente (upload ou texto)."""
    config.ensure_directories()

    if arquivo and arquivo.filename:
        ext = Path(arquivo.filename).suffix.lower()
        if ext not in (".md", ".txt", ".markdown", ".docx", ".pdf"):
            raise HTTPException(
                status_code=400,
                detail=f"Extensão '{ext}' não suportada. Envie um arquivo .pdf, .docx, .md ou .txt."
            )
        safe_name = re.sub(r"[^a-zA-Z0-9._\-]", "_", Path(arquivo.filename).name)
        saved_draft = config.drafts_dir / f"upload_{uuid.uuid4().hex[:8]}_{safe_name}"
        content_bytes = await arquivo.read()
        if not content_bytes:
            raise HTTPException(status_code=400, detail="O arquivo enviado está vazio.")
        if len(content_bytes) > 25 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="O arquivo excede o limite máximo de 25 MB.")
        saved_draft.write_bytes(content_bytes)
    elif texto_colado and len(texto_colado.strip()) >= 30:
        saved_draft = config.drafts_dir / f"colado_{uuid.uuid4().hex[:8]}.md"
        saved_draft.write_text(texto_colado.strip(), encoding="utf-8")
    else:
        raise HTTPException(
            status_code=400,
            detail="Envie um arquivo (.md, .txt, .docx) ou cole o texto do paper (mínimo 30 caracteres)."
        )

    titulo_display = titulo.strip() if titulo and titulo.strip() else saved_draft.stem
    job_id = criar_job(
        mode="IMPROVE",
        titulo=titulo_display,
        tema="Auditoria e Elevação para Banca de Doutorado",
        threshold=threshold,
        initial_log=f"Arquivo recebido ({saved_draft.name}). Iniciando auditoria da Banca...",
    )
    background_tasks.add_task(
        executar_job_melhoria,
        job_id,
        saved_draft,
        titulo.strip() if titulo and titulo.strip() else None,
        threshold,
        gerar_pdf,
        gerar_docx,
        tipo_documento,
    )
    return {"job_id": job_id, "status": "QUEUED"}


@app.get("/api/jobs/{job_id}")
async def get_job_status(job_id: str):
    """Consulta o andamento em tempo real dos 6 Quality Gates e resultado de um job."""
    job = obter_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job não encontrado.")
    return job


@app.post("/api/translate")
async def translate_output_paper(req: TranslatePaperRequest, background_tasks: BackgroundTasks):
    """Traduz um manuscrito Markdown gerado em output/ entre Português ('pt') e Espanhol ('es')."""
    dest = (req.idioma_destino or "").lower().strip()
    if dest not in ("pt", "es"):
        raise HTTPException(status_code=400, detail="Idioma destino inválido. Use 'pt' ou 'es'.")
    target = _resolver_caminho_seguro_output(req.filename)
    if not target.exists() or target.suffix.lower() != ".md":
        raise HTTPException(status_code=404, detail="Documento Markdown não encontrado para tradução.")
    job_id = criar_job(
        mode="TRANSLATE",
        titulo=f"{target.stem} ({dest.upper()})",
        tema="Tradução Acadêmica PT/ES",
        threshold=config.approval_threshold,
        initial_log=f"Iniciando tradução de '{target.name}' para '{dest}'...",
        idioma=dest,
    )
    background_tasks.add_task(executar_job_traducao, job_id, req, target)
    return {"job_id": job_id, "status": "QUEUED"}


@app.get("/api/history")
async def list_generated_history():
    """Lista o histórico de todos os papers e dossiês gerados na pasta output/."""
    return {"items": listar_historico_output()}


@app.get("/api/preview/{filename}")
async def preview_markdown_file(filename: str):
    """Retorna o conteúdo integral de um arquivo Markdown de output/ para leitura na interface."""
    target = _resolver_caminho_seguro_output(filename)
    if not target.exists() or target.suffix.lower() != ".md":
        raise HTTPException(status_code=404, detail="Documento Markdown não encontrado.")
    return {
        "filename": target.name,
        "content": target.read_text(encoding="utf-8"),
    }


@app.get("/api/download/{filename}")
async def download_output_file(filename: str):
    """Faz o download de arquivo .pdf, .docx ou .md, compilando sob demanda caso necessário."""
    target = _resolver_caminho_seguro_output(filename)
    ext = target.suffix.lower()

    if ext not in (".md", ".docx", ".pdf"):
        raise HTTPException(status_code=400, detail="Formato de download não suportado.")

    if not target.exists() and ext in (".pdf", ".docx"):
        md_source = target.with_suffix(".md")
        if md_source.exists():
            exporter = AcademicExporter(output_dir=str(config.output_dir))
            if ext == ".pdf":
                exporter.compilar_pdf(md_source)
            elif ext == ".docx":
                exporter.compilar_docx(md_source)

    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Arquivo '{target.name}' não encontrado.")

    media_types = {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".md": "text/markdown; charset=utf-8",
    }
    return FileResponse(
        path=target,
        filename=target.name,
        media_type=media_types.get(ext, "application/octet-stream"),
    )
