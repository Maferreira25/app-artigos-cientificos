import asyncio
import logging
import os
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    UploadFile,
)
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.agents.research_advisor import Consultation, Guidance, advise
from src.books_catalog import MAX_PDF_BYTES, BooksCatalogService
from src.config import config, model_for
from src.exporter import AcademicExporter
from src.importer import PdfExtractionError
from src.mcp_hub import AcademicMcpHub
from src.model_selection import ROLES, apply_model_profile, use_model_preferences
from src.model_selection import router as models_router
from src.rag_store import RagStore
from src.schemas import TipoDocumentoEnum
from src.web_history import listar_historico_output
from src.web_history import (
    resolver_caminho_seguro_output as _resolver_caminho_seguro_output,
)
from src.web_jobs import (
    GATE_LABELS,
    GATE_ORDER,
    GenerateBatchRequest,
    GeneratePaperRequest,
    TranslatePaperRequest,
    criar_job,
    executar_job_geracao,
    executar_job_melhoria,
    executar_job_traducao,
    listar_etapas_job,
    obter_job,
    resumir_lote,
    retomar_job,
)
from src.workshop import router as workshop_router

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
app.include_router(models_router)
app.include_router(workshop_router)
model_preferences = [Depends(use_model_preferences)]


@app.get("/", response_class=HTMLResponse)
async def index_page():
    """Serve a interface web principal."""
    html_file = STATIC_DIR / "index.html"
    if not html_file.exists():
        raise HTTPException(status_code=404, detail="Interface index.html não encontrada.")
    return HTMLResponse(content=html_file.read_text(encoding="utf-8"))


async def _obter_creditos_openrouter() -> dict[str, Any]:
    """Consulta o saldo real de créditos no endpoint do OpenRouter."""
    if not config.openrouter_api_key:
        return {
            "status": "OFFLINE",
            "total_credits": 0.0,
            "total_usage": 0.0,
            "remaining_credits": 0.0,
            "alerta": "Chave OpenRouter não configurada.",
            "necessita_recarga": False,
        }
    try:
        headers = {"Authorization": f"Bearer {config.openrouter_api_key}"}
        usd_brl_rate = float(os.getenv("USD_BRL_RATE", "5.50") or "5.50")
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp, key_resp = await asyncio.gather(
                client.get("https://openrouter.ai/api/v1/credits", headers=headers),
                client.get("https://openrouter.ai/api/v1/key", headers=headers),
                return_exceptions=True,
            )
            if not isinstance(resp, Exception) and resp.status_code == 200:
                data = resp.json().get("data", {})
                total = float(data.get("total_credits", 0.0))
                usage = float(data.get("total_usage", 0.0))
                remaining = max(0.0, round(total - usage, 2))
                key_limit = None
                key_usage_monthly = None
                key_limit_remaining = None
                if not isinstance(key_resp, Exception) and key_resp.status_code == 200:
                    kdata = key_resp.json().get("data", {})
                    if isinstance(kdata.get("limit"), (int, float)):
                        key_limit = round(float(kdata["limit"]), 2)
                    if isinstance(kdata.get("usage_monthly"), (int, float)):
                        key_usage_monthly = round(float(kdata["usage_monthly"]), 2)
                    if isinstance(kdata.get("limit_remaining"), (int, float)):
                        key_limit_remaining = max(0.0, round(float(kdata["limit_remaining"]), 2))
                effective = remaining if key_limit_remaining is None else min(remaining, key_limit_remaining)
                necessita_recarga = effective < 1.50
                alerta = (
                    "Créditos do OpenRouter baixos ou esgotados! Recarregue sua conta para evitar interrupção."
                    if necessita_recarga else None
                )
                return {
                    "status": "LOW_CREDITS" if necessita_recarga else "OK",
                    "total_credits": total,
                    "total_usage": usage,
                    "remaining_credits": remaining,
                    "key_limit": key_limit,
                    "key_usage_monthly": key_usage_monthly,
                    "key_limit_remaining": key_limit_remaining,
                    "effective_available_usd": round(effective, 2),
                    "usd_brl_rate": usd_brl_rate,
                    "effective_available_brl": round(effective * usd_brl_rate, 2),
                    "alerta": alerta,
                    "necessita_recarga": necessita_recarga,
                }
            status_code = resp.status_code if not isinstance(resp, Exception) else "ERR"
            return {
                "status": "ERROR",
                "remaining_credits": 0.0,
                "alerta": f"Falha ao checar créditos (HTTP {status_code})",
                "necessita_recarga": False,
            }
    except Exception as e:
        return {
            "status": "ERROR",
            "remaining_credits": 0.0,
            "alerta": f"Erro ao verificar créditos: {str(e)[:100]}",
            "necessita_recarga": False,
        }


@app.get("/api/credits")
async def get_openrouter_credits():
    """Endpoint direto para verificar saldo e necessidade de recarga no OpenRouter."""
    return await _obter_creditos_openrouter()


@app.get("/api/config", dependencies=model_preferences)
async def get_system_config():
    """Retorna informações de configuração dos modelos, servidor MCP e créditos para o painel."""
    store = RagStore()
    try:
        docs = store.listar_documentos()
        corpus_count = len(docs)
    except Exception:
        corpus_count = 0
    creditos = await _obter_creditos_openrouter()
    hub = AcademicMcpHub()
    return {
        "mcp_url": config.mcp_url,
        "mcp_conectores": hub.status_conectores(),
        "approval_threshold": config.approval_threshold,
        "corpus_count": corpus_count,
        "openrouter": creditos,
        "qdrant_collections": store.resumo_colecoes(),
        "models": {role: model_for(role) for role in ROLES},
        "gates": [{"numero": GATE_LABELS[k]["numero"], "titulo": GATE_LABELS[k]["titulo"],
                   "modelo": model_for(GATE_LABELS[k]["role"])} for k in GATE_ORDER],
    }


class ProviderSettingsRequest(BaseModel):
    llm_provider: str | None = None
    gemini_api_key: str | None = None
    gemini_api_keys: str | None = None
    openrouter_api_key: str | None = None
    fallback_gpt_model: str | None = None
    fallback_deepseek_model: str | None = None


def _provider_settings_payload() -> dict[str, Any]:
    primaria = (config.gemini_api_key or "").strip()
    extras = [k for k in config.all_gemini_keys() if k != primaria]
    return {
        "llm_provider": config.llm_provider,
        "gemini_api_key_configured": bool(primaria),
        "gemini_api_key_masked": config.mask_secret(primaria),
        "gemini_extra_keys_count": len(extras),
        "gemini_extra_keys_masked": [config.mask_secret(k) for k in extras],
        "openrouter_api_key_configured": bool((config.openrouter_api_key or "").strip()),
        "openrouter_api_key_masked": config.mask_secret(config.openrouter_api_key),
        "fallback_gpt_model": config.fallback_gpt_model,
        "fallback_deepseek_model": config.fallback_deepseek_model,
    }


@app.get("/api/config/providers", dependencies=model_preferences)
def get_provider_settings():
    """Retorna apenas status e máscaras das chaves configuradas e a ordem de fallback."""
    return _provider_settings_payload()


@app.put("/api/config/providers", dependencies=model_preferences)
def update_provider_settings(req: ProviderSettingsRequest):
    """Persiste chaves de provedores e modelos de fallback no .env e em memória."""
    updates: dict[str, str] = {}
    if req.llm_provider is not None and req.llm_provider.strip():
        prov = req.llm_provider.strip().lower()
        if prov not in {"gemini", "openrouter"}:
            raise HTTPException(status_code=422, detail="Provedor inválido. Use 'gemini' ou 'openrouter'.")
        updates["LLM_PROVIDER"] = prov
    if req.gemini_api_key is not None:
        val = req.gemini_api_key.strip()
        if val and not val.startswith("****"):
            updates["GEMINI_API_KEY"] = val
    if req.gemini_api_keys is not None:
        val = req.gemini_api_keys.strip()
        if val and "****" not in val:
            limpas = [x.strip() for x in val.replace("\n", ",").split(",") if x.strip()]
            updates["GEMINI_API_KEYS"] = ",".join(limpas)
    if req.openrouter_api_key is not None:
        val = req.openrouter_api_key.strip()
        if val and not val.startswith("****"):
            updates["OPENROUTER_API_KEY"] = val
    if req.fallback_gpt_model is not None and req.fallback_gpt_model.strip():
        updates["FALLBACK_GPT_MODEL"] = req.fallback_gpt_model.strip()
    if req.fallback_deepseek_model is not None and req.fallback_deepseek_model.strip():
        updates["FALLBACK_DEEPSEEK_MODEL"] = req.fallback_deepseek_model.strip()

    if updates:
        config.save_provider_settings(updates)
    return _provider_settings_payload()


@app.post("/api/research-advisor", response_model=Guidance, dependencies=model_preferences)
async def consult_research_advisor(req: Consultation):
    try:
        return await advise(req)
    except ConnectionError as exc:
        raise HTTPException(503, str(exc)) from None
    except (ValueError, RuntimeError):
        raise HTTPException(502, "O orientador não conseguiu responder. Tente enviar novamente.") from None


def _validar_book_id_selecionado(book_id: str | None) -> str | None:
    if not book_id or not book_id.strip():
        return None
    bid = book_id.strip()
    livro = BooksCatalogService().obter_livro(bid)
    if not livro:
        raise HTTPException(status_code=404, detail=f"Livro indicado '{bid}' não encontrado no acervo.")
    if not livro.get("available"):
        raise HTTPException(
            status_code=409,
            detail=f"O livro '{livro.get('title', bid)}' ainda está em processamento ({livro.get('status')}).",
        )
    return bid


@app.get("/api/books")
def list_books_catalog(q: str = "", page: int = 1, page_size: int = 15):
    """Lista em modo leitura as obras indexadas no catálogo com busca opcional e paginação."""
    try:
        return BooksCatalogService().listar_livros(query=q, page=page, page_size=page_size)
    except Exception as exc:
        logger.warning("Erro ao consultar catálogo de livros: %s", exc)
        raise HTTPException(status_code=503, detail="Catálogo de livros temporariamente indisponível.") from None


@app.post("/api/books/upload")
async def upload_book_pdf(
    background_tasks: BackgroundTasks,
    arquivo: UploadFile = File(...),
    titulo: str = Form(default="", max_length=240),
    autor: str = Form(default="", max_length=240),
    edicao: str = Form(default="", max_length=120),
    x_books_upload_token: str | None = Header(default=None),
):
    """Recebe um PDF, valida formato/legibilidade/duplicidade e inicia ingestão em segundo plano."""
    content = await arquivo.read(MAX_PDF_BYTES + 1)
    service = BooksCatalogService()
    try:
        record, paginas, created = await asyncio.to_thread(
            service.preparar_upload_pdf,
            content=content,
            filename=arquivo.filename or "livro.pdf",
            title=titulo,
            author=autor,
            edition=edicao,
            upload_token=x_books_upload_token,
        )
        if not created and record.get("status") == "FAILED" and not paginas:
            from src.importer import AcademicPaperImporter
            paginas = await asyncio.to_thread(AcademicPaperImporter().extrair_paginas_pdf, content)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from None
    except PdfExtractionError as exc:
        status_code = 413 if exc.code == "file_too_large" else 422
        raise HTTPException(
            status_code=status_code,
            detail={"message": str(exc), "code": exc.code, "action": exc.action},
        ) from None

    if created:
        background_tasks.add_task(
            service.processar_ingestao_livro,
            book_id=record["book_id"],
            content=content,
            paginas=paginas,
        )
    elif record.get("status") == "FAILED":
        service.repo.update_status(record["book_id"], "QUEUED", error="", action_hint="")
        background_tasks.add_task(
            service.processar_ingestao_livro,
            book_id=record["book_id"],
            content=content,
            paginas=paginas,
        )

    return {
        "book_id": record["book_id"],
        "status": record["status"],
        "deduplicated": not created,
        "title": record["title"],
        "author": record["author"],
        "edition": record.get("edition") or "",
        "pages_total": record.get("pages_total") or 0,
    }


@app.get("/api/books/{book_id}/status")
def get_book_upload_status(book_id: str):
    """Consulta o andamento da indexação ou disponibilidade de uma obra por ID."""
    service = BooksCatalogService()
    rec = service.repo.get_by_id(book_id)
    if rec:
        return {
            "book_id": rec["book_id"],
            "status": rec["status"],
            "available": rec["status"] == "AVAILABLE",
            "title": rec["title"],
            "author": rec["author"],
            "edition": rec.get("edition") or "",
            "pages_total": rec.get("pages_total") or 0,
            "chunks_total": rec.get("chunks_total") or 0,
            "chunks_indexed": rec.get("chunks_indexed") or 0,
            "error": rec.get("error") or "",
            "action_hint": rec.get("action_hint") or "",
        }
    livro = service.obter_livro(book_id)
    if livro:
        return livro
    raise HTTPException(status_code=404, detail="Livro não encontrado.")


@app.post("/api/generate", dependencies=model_preferences)
async def start_generate_paper(req: GeneratePaperRequest, background_tasks: BackgroundTasks):
    """Inicia um job assíncrono para gerar um novo paper/tese do zero."""
    _validar_book_id_selecionado(req.book_id)
    apply_model_profile(req.perfil_modelos)
    job_id = criar_job(
        mode="GENERATE",
        titulo=req.titulo,
        tema=req.tema,
        threshold=req.threshold,
        initial_log=f"Iniciando pipeline para '{req.titulo}'...",
        request_payload=req.model_dump(mode="json"),
    )
    background_tasks.add_task(executar_job_geracao, job_id, req)
    return {"job_id": job_id, "status": "QUEUED"}


@app.post("/api/generate/batch", dependencies=model_preferences)
async def start_generate_batch(req: GenerateBatchRequest, background_tasks: BackgroundTasks):
    """Inicia até dez jobs independentes de geração com rastreabilidade de lote."""
    for item in req.items:
        _validar_book_id_selecionado(item.book_id)
    batch_id = str(uuid.uuid4())
    job_ids = []
    batch_size = len(req.items)
    parent_job_id = criar_job(
        mode="BATCH",
        titulo=f"Lote de geração ({batch_size} itens)",
        tema="Geração acadêmica em lote",
        threshold=config.approval_threshold,
        initial_log=f"Lote criado com {batch_size} itens.",
        request_payload={"batch_id": batch_id},
        batch_id=batch_id,
        batch_size=batch_size,
    )
    for index, item in enumerate(req.items):
        job_id = criar_job(
            mode="GENERATE",
            titulo=item.titulo,
            tema=item.tema,
            threshold=item.threshold,
            initial_log=f"Iniciando item {index + 1}/{batch_size} do lote...",
            idioma=item.idioma,
            request_payload=item.model_dump(mode="json"),
            batch_id=batch_id,
            batch_index=index,
            batch_size=batch_size,
            parent_job_id=parent_job_id,
        )
        job_ids.append(job_id)
        background_tasks.add_task(executar_job_geracao, job_id, item)
    return {"batch_id": batch_id, "parent_job_id": parent_job_id, "job_ids": job_ids, "status": "QUEUED"}


@app.post("/api/improve", dependencies=model_preferences)
async def start_improve_paper(
    background_tasks: BackgroundTasks,
    arquivo: UploadFile | None = File(None),
    texto_colado: str | None = Form(None),
    titulo: str | None = Form(None),
    tipo_documento: TipoDocumentoEnum = Form(TipoDocumentoEnum.ARTIGO_CIENTIFICO),
    threshold: float = Form(85.0),
    gerar_pdf: bool = Form(True),
    gerar_docx: bool = Form(True),
    perfil_modelos: str | None = Form(None),
):
    """Inicia um job assíncrono para revisar e aprimorar um paper existente (upload ou texto)."""
    config.ensure_directories()
    apply_model_profile(perfil_modelos)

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
        request_payload={
            "arquivo_path": str(saved_draft),
            "titulo_customizado": titulo.strip() if titulo and titulo.strip() else None,
            "threshold": threshold,
            "gerar_pdf": gerar_pdf,
            "gerar_docx": gerar_docx,
            "tipo_documento": tipo_documento.value,
            "perfil_modelos": perfil_modelos,
        },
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


@app.get("/api/batches/{batch_id}")
async def get_batch_status(batch_id: str):
    """Retorna o progresso agregado e os jobs de um lote de geração."""
    batch = resumir_lote(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Lote não encontrado.")
    return batch

@app.get("/api/jobs/{job_id}/steps")
async def get_job_steps(job_id: str):
    """Consulta checkpoints persistidos de um job."""
    if not obter_job(job_id):
        raise HTTPException(status_code=404, detail="Job nÃ£o encontrado.")
    return {"job_id": job_id, "steps": listar_etapas_job(job_id)}

@app.post("/api/jobs/{job_id}/resume", dependencies=model_preferences)
async def resume_job(job_id: str, background_tasks: BackgroundTasks):
    """Agenda a retomada de um job falho, com claim atomico no SQLite."""
    job = obter_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job nao encontrado.")
    if job.get("status") not in {"FAILED", "RESUMABLE"}:
        raise HTTPException(status_code=409, detail="Somente jobs falhos podem ser retomados.")
    if job.get("mode") == "BATCH":
        raise HTTPException(status_code=409, detail="O job-pai do lote não é retomado diretamente; retome os itens filhos.")
    if not job.get("request_payload"):
        raise HTTPException(status_code=409, detail="Job antigo nao possui payload para retomada.")
    background_tasks.add_task(retomar_job, job_id)
    return {"job_id": job_id, "status": "QUEUED"}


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
        request_payload={"request": req.model_dump(mode="json"), "source_path": str(target)},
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
