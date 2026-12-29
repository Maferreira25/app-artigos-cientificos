import asyncio
import json
import logging
import sqlite3
import uuid
from datetime import datetime
from functools import wraps
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.agents.sectional_writer_agent import SectionalWriterAgent
from src.config import config, model_for
from src.export_validation import PdfExportValidator, validar_entrega
from src.exporter import AcademicExporter
from src.improver import AcademicPaperImprover
from src.llm import LlmClient, usage_reporter
from src.orchestrator import AcademicPipelineOrchestrator
from src.schemas import GateAvaliadoEnum, ReferenciaUsuarioSchema, TipoDocumentoEnum

logger = logging.getLogger(__name__)


class JobRepository:
    """Persistência local de jobs em SQLite mantendo apenas os últimos `max_jobs` registros."""

    def __init__(self, db_path: Path | None = None, max_jobs: int | None = None):
        self.db_path = Path(db_path) if db_path else config.jobs_db_path
        self.max_jobs = max_jobs if max_jobs is not None else config.max_job_history
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path), timeout=10.0)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS job_steps (
                    job_id TEXT NOT NULL,
                    step_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempt INTEGER NOT NULL DEFAULT 0,
                    started_at TEXT,
                    completed_at TEXT,
                    error TEXT,
                    payload_json TEXT,
                    PRIMARY KEY (job_id, step_name)
                )
                """
            )
            conn.commit()

    def save_job(self, job_data: dict[str, Any]) -> None:
        now_iso = datetime.now().isoformat()
        created = job_data.get("created_at") or now_iso
        updated = job_data.get("updated_at") or now_iso
        status = job_data.get("status", "QUEUED")
        payload_str = json.dumps(job_data, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO jobs (job_id, status, created_at, updated_at, payload_json)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    status=excluded.status,
                    updated_at=excluded.updated_at,
                    payload_json=excluded.payload_json
                """,
                (job_data["job_id"], status, created, updated, payload_str),
            )
            conn.execute(
                """
                DELETE FROM jobs
                WHERE job_id NOT IN (
                    SELECT job_id FROM jobs ORDER BY created_at DESC LIMIT ?
                )
                """,
                (self.max_jobs,),
            )
            conn.commit()

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        if not row:
            return None
        return json.loads(row[0])

    def claim_resume(self, job_id: str) -> dict[str, Any] | None:
        """Claims a failed job atomically so concurrent resumes cannot duplicate it."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT payload_json, status FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if not row:
                conn.rollback()
                return None
            job = json.loads(row[0])
            if row[1] not in {"FAILED", "RESUMABLE"}:
                conn.rollback()
                return None
            job["status"] = "QUEUED"
            job["error"] = None
            job["resume_count"] = int(job.get("resume_count", 0)) + 1
            job["updated_at"] = datetime.now().isoformat()
            conn.execute(
                "UPDATE jobs SET status = ?, updated_at = ?, payload_json = ? WHERE job_id = ?",
                ("QUEUED", job["updated_at"], json.dumps(job, ensure_ascii=False), job_id),
            )
            conn.commit()
            return job

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM jobs ORDER BY created_at DESC LIMIT ?",
                (self.max_jobs,),
            ).fetchall()
        return [json.loads(r[0]) for r in rows]

    def set_step(self, job_id: str, step_name: str, status: str, error: str | None = None, payload: dict[str, Any] | None = None) -> None:
        now = datetime.now().isoformat()
        with self._connect() as conn:
            current = conn.execute(
                "SELECT attempt FROM job_steps WHERE job_id = ? AND step_name = ?",
                (job_id, step_name),
            ).fetchone()
            attempt = int(current[0]) if current else 0
            if status == "RUNNING":
                attempt += 1
            conn.execute(
                """
                INSERT INTO job_steps (job_id, step_name, status, attempt, started_at, completed_at, error, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id, step_name) DO UPDATE SET
                    status=excluded.status,
                    attempt=excluded.attempt,
                    started_at=COALESCE(excluded.started_at, job_steps.started_at),
                    completed_at=excluded.completed_at,
                    error=excluded.error,
                    payload_json=excluded.payload_json
                """,
                (job_id, step_name, status, attempt,
                 now if status == "RUNNING" else None,
                 now if status in {"COMPLETED", "FAILED"} else None,
                 error, json.dumps(payload, ensure_ascii=False) if payload is not None else None),
            )
            conn.commit()

    def list_steps(self, job_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT step_name, status, attempt, started_at, completed_at, error, payload_json FROM job_steps WHERE job_id = ? ORDER BY rowid",
                (job_id,),
            ).fetchall()
        return [
            {
                "step_name": row[0], "status": row[1], "attempt": row[2],
                "started_at": row[3], "completed_at": row[4], "error": row[5],
                "payload": json.loads(row[6]) if row[6] else None,
            }
            for row in rows
        ]


_job_repo = JobRepository()
# Cache em memória sincronizado com SQLite para compatibilidade com leitores legados
JOBS_STORE: dict[str, dict[str, Any]] = {
    j["job_id"]: j for j in _job_repo.list_jobs()
}

GATE_ORDER = [
    GateAvaliadoEnum.GATE_1_EPISTEMICO.value,
    GateAvaliadoEnum.GATE_2_BIBLIOGRAFICO.value,
    GateAvaliadoEnum.GATE_3_METODOLOGICO.value,
    GateAvaliadoEnum.GATE_4_REDACAO_SECCIONAL.value,
    GateAvaliadoEnum.GATE_5_CITACOES_BANCA.value,
    GateAvaliadoEnum.GATE_6_HOMOLOGACAO_FINAL.value,
]

GATE_LABELS = {
    GateAvaliadoEnum.GATE_1_EPISTEMICO.value: {
        "numero": 1,
        "titulo": "Epistemologia & Problematização",
        "role": "supervisor",
    },
    GateAvaliadoEnum.GATE_2_BIBLIOGRAFICO.value: {
        "numero": 2,
        "titulo": "Revisão Sistemática PRISMA & MCP",
        "role": "literature",
    },
    GateAvaliadoEnum.GATE_3_METODOLOGICO.value: {
        "numero": 3,
        "titulo": "Metodologia & Jurimetria Empírica",
        "role": "methodology",
    },
    GateAvaliadoEnum.GATE_4_REDACAO_SECCIONAL.value: {
        "numero": 4,
        "titulo": "Redação Seccional Dialética",
        "role": "writer",
    },
    GateAvaliadoEnum.GATE_5_CITACOES_BANCA.value: {
        "numero": 5,
        "titulo": "Auditoria Anti-Alucinação & Banca",
        "role": "defense",
    },
    GateAvaliadoEnum.GATE_6_HOMOLOGACAO_FINAL.value: {
        "numero": 6,
        "titulo": "Homologação Final ABNT",
        "role": "supervisor",
    },
}


class GeneratePaperRequest(BaseModel):
    metodo: Literal["automatico", "documental", "jurimetria"] = "automatico"
    titulo: str = Field(..., min_length=5, description="Título da tese ou artigo científico")
    tema: str = Field(..., min_length=5, description="Tema ou questão central de pesquisa")
    tipo_documento: TipoDocumentoEnum = Field(
        TipoDocumentoEnum.ARTIGO_CIENTIFICO,
        description="Formato alvo: ARTIGO_CIENTIFICO (ABNT NBR 6022) ou PROJETO_TESE (ABNT NBR 15287 / 14724)"
    )
    recorte_tematico: str | None = Field(None, description="Problema, hipótese preliminar ou recorte opcional")
    idioma: Literal["pt", "es"] = Field("pt", description="Idioma do documento ('pt' ou 'es')")
    threshold: float = Field(85.0, ge=50.0, le=100.0, description="Nota de corte mínima (padrão 85.0)")
    gerar_pdf: bool = Field(True, description="Compilar saída em PDF ABNT")
    gerar_docx: bool = Field(True, description="Compilar saída em DOCX ABNT")
    gerar_figura_metodologica: bool = Field(False, description="Gerar diagrama metodológico SVG")
    book_id: str | None = Field(None, description="ID opcional de obra do acervo para consulta dirigida")
    referencias_usuario: list[ReferenciaUsuarioSchema] = Field(
        default_factory=list,
        max_length=30,
        description="Artigos, leis ou trechos de livros fornecidos manualmente pelo usuário",
    )
    perfil_modelos: Literal["equilibrado", "maximo", "economico"] | None = Field(
        None,
        description="Perfil de modelos por agente ('equilibrado', 'maximo' ou 'economico')",
    )


class GenerateBatchRequest(BaseModel):
    items: list[GeneratePaperRequest] = Field(..., min_length=1, max_length=10)


class TranslatePaperRequest(BaseModel):
    filename: str = Field(..., min_length=1)
    idioma_destino: str = Field(..., description="Idioma destino: 'pt' ou 'es'")
    gerar_pdf: bool = True
    gerar_docx: bool = True


def criar_estado_inicial_gates() -> dict[str, dict[str, Any]]:
    gates = {}
    for g_key in GATE_ORDER:
        info = GATE_LABELS[g_key]
        gates[g_key] = {
            "gate": g_key,
            "numero": info["numero"],
            "titulo": info["titulo"],
            "modelo": model_for(info["role"]),
            "status": "PENDING",
            "score": None,
            "decisao": None,
            "autorizado": None,
            "diagnostico": "",
        }
    return gates


def obter_job(job_id: str) -> dict[str, Any] | None:
    return JOBS_STORE.get(job_id) or _job_repo.get_job(job_id)


def listar_jobs() -> list[dict[str, Any]]:
    return _job_repo.list_jobs()


def resumir_lote(batch_id: str) -> dict[str, Any] | None:
    jobs = [
        job for job in listar_jobs()
        if job.get("batch_id") == batch_id and job.get("mode") != "BATCH"
    ]
    if not jobs:
        return None
    jobs.sort(key=lambda job: job.get("batch_index") or 0)
    statuses = [job.get("status") for job in jobs]
    terminal = {"COMPLETED", "FAILED"}
    if all(status == "COMPLETED" for status in statuses):
        status = "COMPLETED"
    elif all(status in terminal for status in statuses):
        status = "FAILED"
    else:
        status = "RUNNING"
    completed = statuses.count("COMPLETED")
    failed = statuses.count("FAILED")
    parent = next(
        (job for job in listar_jobs() if job.get("batch_id") == batch_id and job.get("mode") == "BATCH"),
        None,
    )
    parent_job_id = parent.get("job_id") if parent else None
    summary = {
        "batch_id": batch_id,
        "parent_job_id": parent_job_id,
        "status": status,
        "total": len(jobs),
        "completed": completed,
        "failed": failed,
        "running": len(jobs) - completed - failed,
        "progress_percent": round(((completed + failed) / len(jobs)) * 100, 1),
        "jobs": jobs,
    }
    if parent:
        parent["status"] = status
        parent["result"] = summary
        parent["updated_at"] = datetime.now().isoformat()
        _job_repo.save_job(parent)
        JOBS_STORE[parent["job_id"]] = parent
    return summary

def listar_etapas_job(job_id: str) -> list[dict[str, Any]]:
    return _job_repo.list_steps(job_id)

def registrar_etapa_job(job_id: str, etapa: str, status: str, error: str | None = None, payload: dict[str, Any] | None = None) -> None:
    _job_repo.set_step(job_id, etapa, status, error=error, payload=payload)


def _caminho_output_valido(value: str | None, suffix: str | None = None) -> Path | None:
    if not value:
        return None
    candidate = Path(value).resolve()
    if not candidate.is_relative_to(config.output_dir.resolve()) or not candidate.is_file():
        return None
    if suffix and candidate.suffix.lower() != suffix.lower():
        return None
    return candidate


async def _traduzir_manuscrito(texto_original: str, dest: str) -> str:
    return await SectionalWriterAgent.traduzir_manuscrito(
        texto_original, dest, LlmClient()
    )


def criar_job(
    mode: str,
    titulo: str,
    tema: str,
    threshold: float,
    initial_log: str,
    idioma: str = "pt",
    request_payload: dict[str, Any] | None = None,
    batch_id: str | None = None,
    batch_index: int | None = None,
    batch_size: int | None = None,
    parent_job_id: str | None = None,
) -> str:
    job_id = str(uuid.uuid4())
    job_data = {
        "job_id": job_id,
        "mode": mode,
        "titulo": titulo,
        "tema": tema,
        "idioma": idioma,
        "threshold": threshold,
        "status": "QUEUED",
        "created_at": datetime.now().isoformat(),
        "updated_at": datetime.now().isoformat(),
        "gates": criar_estado_inicial_gates(),
        "logs": [f"[{datetime.now().strftime('%H:%M:%S')}] {initial_log}"],
        "result": None,
        "error": None,
        "request_payload": request_payload or {},
        "resume_count": 0,
        "batch_id": batch_id,
        "batch_index": batch_index,
        "batch_size": batch_size,
        "parent_job_id": parent_job_id,
    }
    JOBS_STORE[job_id] = job_data
    _job_repo.save_job(job_data)
    return job_id


async def retomar_job(job_id: str) -> bool:
    """Retoma um job falho reexecutando seu fluxo com payload validado."""
    job = _job_repo.claim_resume(job_id)
    if not job:
        return False
    JOBS_STORE[job_id] = job
    payload = job.get("request_payload") or {}
    try:
        mode = job.get("mode")
        if mode == "GENERATE":
            await executar_job_geracao(job_id, GeneratePaperRequest.model_validate(payload))
        elif mode == "IMPROVE":
            arquivo = Path(payload.get("arquivo_path", "")).resolve()
            drafts_root = config.drafts_dir.resolve()
            if not arquivo.is_relative_to(drafts_root) or not arquivo.is_file():
                raise ValueError("Arquivo de origem do job de melhoria nao esta disponivel.")
            await executar_job_melhoria(
                job_id,
                arquivo,
                payload.get("titulo_customizado"),
                float(payload.get("threshold", 85.0)),
                bool(payload.get("gerar_pdf", True)),
                bool(payload.get("gerar_docx", True)),
                TipoDocumentoEnum(payload.get("tipo_documento", TipoDocumentoEnum.ARTIGO_CIENTIFICO.value)),
            )
        elif mode == "TRANSLATE":
            source = Path(payload.get("source_path", "")).resolve()
            output_root = config.output_dir.resolve()
            if not source.is_relative_to(output_root) or not source.is_file() or source.suffix.lower() != ".md":
                raise ValueError("Arquivo de origem da traducao nao esta disponivel.")
            await executar_job_traducao(
                job_id,
                TranslatePaperRequest.model_validate(payload.get("request", {})),
                source,
            )
        else:
            raise ValueError(f"Modo de job nao suportado para retomada: {mode}")
    except Exception as exc:
        logger.exception("Falha ao retomar job %s", job_id)
        job["status"] = "FAILED"
        job["error"] = str(exc)
        job["updated_at"] = datetime.now().isoformat()
        _job_repo.save_job(job)
        return False
    return True


def registrar_evento_job(job_id: str, evento: dict[str, Any]) -> None:
    job = JOBS_STORE.get(job_id)
    if not job:
        return
    gate_key = evento.get("gate")
    status = evento.get("status", "RUNNING")
    msg = evento.get("message", "")
    timestamp = datetime.now().strftime("%H:%M:%S")

    if msg:
        job["logs"].append(f"[{timestamp}] {msg}")

    if gate_key and gate_key in job["gates"]:
        g_entry = job["gates"][gate_key]
        g_entry["status"] = status
        if gate_key in GATE_LABELS and status == "RUNNING":
            g_entry["modelo"] = model_for(GATE_LABELS[gate_key]["role"])
        for field in ("score", "decisao", "autorizado"):
            if field in evento and evento[field] is not None:
                g_entry[field] = evento[field]
        if evento.get("diagnostico"):
            g_entry["diagnostico"] = evento["diagnostico"]

    job["updated_at"] = datetime.now().isoformat()
    _job_repo.save_job(job)


def registrar_consumo(func):
    @wraps(func)
    async def executar(job_id, *args, **kwargs):
        job = JOBS_STORE[job_id]

        def report(entry):
            gate = next((key for key, data in (job.get("gates") or {}).items()
                         if data["status"] == "RUNNING"), job.get("mode"))
            job.setdefault("llm_usage", []).append({"stage": gate, **entry})
            model = entry["model"] or entry["requested_model"]
            count = entry["tokens"] if entry["tokens"] is not None else "não informado"
            consumo = f"tokens: {count}"
            if "cached_tokens" in entry:
                consumo += f" · cache lido: {entry['cached_tokens']}/{entry['prompt_tokens']} de entrada"
            if "cache_write_tokens" in entry:
                consumo += f" · cache gravado: {entry['cache_write_tokens']}"
            if "cost_usd" in entry:
                consumo += f" · custo: US$ {entry['cost_usd']:.8f}"
            job["logs"].append(f"[{gate}] {model} · {entry['status']} · {entry['seconds']} s · {consumo}")

        token = usage_reporter.set(report)
        try:
            return await func(job_id, *args, **kwargs)
        finally:
            usage_reporter.reset(token)
    return executar


@registrar_consumo
async def executar_job_geracao(job_id: str, req: GeneratePaperRequest) -> None:
    job = JOBS_STORE[job_id]
    job["status"] = "RUNNING"
    exporter = AcademicExporter()
    current_stage = "PIPELINE"
    state = None

    try:
        steps = {step["step_name"]: step for step in listar_etapas_job(job_id)}
        pipeline_payload = steps.get("PIPELINE", {}).get("payload") or {}
        md_payload = steps.get("MARKDOWN_EXPORT", {}).get("payload") or {}
        document_payload = steps.get("DOCUMENT_EXPORT", {}).get("payload") or {}

        output_root = config.output_dir.resolve()
        md_candidate = Path(md_payload.get("md_path", "")).resolve() if md_payload.get("md_path") else None
        figure_candidate = _caminho_output_valido(pipeline_payload.get("figure_path"), ".svg")
        can_resume_markdown = bool(
            steps.get("MARKDOWN_EXPORT", {}).get("status") == "COMPLETED"
            and md_candidate
            and md_candidate.is_file()
            and md_candidate.is_relative_to(output_root)
            and (not req.gerar_figura_metodologica or figure_candidate is not None)
        )

        if can_resume_markdown:
            md_path = md_candidate
            titulo = pipeline_payload.get("titulo", req.titulo)
            tema = pipeline_payload.get("tema", req.tema)
            status_geral = pipeline_payload.get("status_geral", "HOMOLOGADO_SUCESSO")
            score_medio = float(pipeline_payload.get("score_medio", 0.0))
            figura_metodologica = figure_candidate
            prestacao_contas_fontes = pipeline_payload.get("prestacao_contas_fontes")
        else:
            current_stage = "PIPELINE"
            registrar_etapa_job(job_id, "PIPELINE", "RUNNING")
            tema_efetivo = req.tema
            if req.recorte_tematico and req.recorte_tematico.strip():
                tema_efetivo = f"{req.tema} (Recorte: {req.recorte_tematico.strip()})"

            orchestrator = AcademicPipelineOrchestrator(threshold=req.threshold)
            state = await orchestrator.executar_pipeline_completo(
                titulo=req.titulo,
                tema=tema_efetivo,
                progress_callback=lambda ev: registrar_evento_job(job_id, ev),
                tipo_documento=req.tipo_documento,
                idioma=req.idioma,
                book_id=req.book_id,
                metodo=req.metodo,
                referencias_usuario=req.referencias_usuario,
            )
            scores = [p.score_global for p in state.pareceres_gates.values()]
            score_medio = round(sum(scores) / len(scores), 2) if scores else 0.0
            titulo = state.titulo
            tema = state.tema
            status_geral = state.status_geral
            figura_metodologica = (
                exporter.gerar_diagrama_metodologico(state)
                if req.gerar_figura_metodologica
                else None
            )
            prestacao_contas_fontes = {
                "livro_indicado": {
                    "book_id": state.livro_indicado_id,
                    "titulo": state.livro_indicado_titulo,
                    "autor": state.livro_indicado_autor,
                    "edicao": state.livro_indicado_edicao,
                    "status_consulta": state.livro_consulta_status,
                    "motivo": state.livro_consulta_motivo,
                    "passagens": [
                        {
                            "evidence_id": ev.evidence_id,
                            "pagina": ev.page,
                            "pagina_impressa": ev.printed_page,
                            "chunk_index": ev.chunk_index,
                            "secao": ev.secao_contribuicao,
                            "pertinente": ev.pertinente,
                            "resumo": (ev.argumento_sintese or ev.trecho)[:220],
                        }
                        for ev in state.evidencias_livro
                    ],
                } if state.livro_indicado_id else None,
                "web_pesquisa_executada": state.web_pesquisa_executada,
                "web_pesquisa_pendencia": state.web_pesquisa_pendencia,
                "fontes_web": [
                    {
                        "titulo": a.titulo,
                        "autores": a.autores,
                        "ano": a.ano,
                        "repositorio": a.periodico_ou_repositorio,
                        "doi_ou_url": a.doi_ou_url,
                        "verificada": a.verificada,
                    }
                    for a in (state.referencias_registradas or state.artigos_pesquisados_web)
                ],
            }
            pipeline_payload = {
                "parecer": exporter.gerar_parecer_cientifico(state).name,
                "titulo": titulo,
                "tema": tema,
                "status_geral": status_geral,
                "score_medio": score_medio,
                "figure_path": str(figura_metodologica.resolve()) if figura_metodologica else None,
                "prestacao_contas_fontes": prestacao_contas_fontes,
            }
            registrar_etapa_job(job_id, "PIPELINE", "COMPLETED", payload=pipeline_payload)

            current_stage = "MARKDOWN_EXPORT"
            registrar_etapa_job(job_id, "MARKDOWN_EXPORT", "RUNNING")
            md_path = exporter.gerar_markdown_consolidado(
                state,
                figure_paths=[figura_metodologica] if figura_metodologica else None,
            )
            md_payload = {"md_path": str(md_path.resolve()), "versao": sha256(md_path.read_bytes()).hexdigest()}
            registrar_etapa_job(job_id, "MARKDOWN_EXPORT", "COMPLETED", payload=md_payload)

        docx_path = None
        pdf_path = None
        document_step = steps.get("DOCUMENT_EXPORT", {})
        document_done = document_step.get("status") == "COMPLETED"
        if document_done:
            docx_candidate = Path(document_payload.get("docx_path", "")).resolve() if document_payload.get("docx_path") else None
            pdf_candidate = Path(document_payload.get("pdf_path", "")).resolve() if document_payload.get("pdf_path") else None
            if docx_candidate and docx_candidate.is_file() and docx_candidate.is_relative_to(output_root):
                docx_path = docx_candidate
            if pdf_candidate and pdf_candidate.is_file() and pdf_candidate.is_relative_to(output_root):
                pdf_path = pdf_candidate
            document_done = (not req.gerar_docx or docx_path is not None) and (not req.gerar_pdf or pdf_path is not None)

        if not document_done:
            current_stage = "DOCUMENT_EXPORT"
            registrar_etapa_job(job_id, "DOCUMENT_EXPORT", "RUNNING")
            docx_path = exporter.compilar_docx(md_path) if req.gerar_docx else None
            pdf_path = exporter.compilar_pdf(md_path) if req.gerar_pdf else None
            registrar_etapa_job(job_id, "DOCUMENT_EXPORT", "COMPLETED", payload={
                "docx_path": str(docx_path.resolve()) if docx_path else None,
                "pdf_path": str(pdf_path.resolve()) if pdf_path else None,
            })

        if status_geral == "HOMOLOGADO_SUCESSO":
            current_stage = "EXPORT_VALIDATION"
            if md_payload.get("versao") and md_payload["versao"] != sha256(md_path.read_bytes()).hexdigest():
                raise ValueError("EXP-01 Markdown alterado após a aprovação.")
            solicitados = ([docx_path] if req.gerar_docx else []) + ([pdf_path] if req.gerar_pdf else [])
            await asyncio.to_thread(validar_entrega, md_path, solicitados)

        export_validation = None
        validation_payload = steps.get("EXPORT_VALIDATION", {}).get("payload") or {}
        validation_done = steps.get("EXPORT_VALIDATION", {}).get("status") == "COMPLETED" and validation_payload.get("status") != "REPROVADO"
        if pdf_path and config.export_validation_enabled:
            if validation_done:
                export_validation = validation_payload
            else:
                current_stage = "EXPORT_VALIDATION"
                registrar_etapa_job(job_id, "EXPORT_VALIDATION", "RUNNING")
                export_validation = PdfExportValidator().validar(Path(pdf_path)).model_dump()
                registrar_etapa_job(job_id, "EXPORT_VALIDATION", "COMPLETED", payload=export_validation)
            if export_validation["status"] == "REPROVADO":
                if config.export_validation_strict:
                    raise RuntimeError("Falha na validacao estrita da exportacao PDF.")
                if status_geral == "HOMOLOGADO_SUCESSO":
                    status_geral = "REPROVADO_EXPORTACAO"

        job["result"] = {
            "titulo": titulo,
            "tema": tema,
            "status_geral": status_geral,
            "score_medio": score_medio,
            "homologado": status_geral == "HOMOLOGADO_SUCESSO",
            "files": {
                "md": md_path.name if md_path and md_path.exists() else None,
                "docx": docx_path.name if docx_path and docx_path.exists() else None,
                "pdf": pdf_path.name if pdf_path and pdf_path.exists() else None,
                "parecer": pipeline_payload.get("parecer"),
                "figura_metodologia": figura_metodologica.name if figura_metodologica and figura_metodologica.exists() else None,
                "dossie_md": None,
                "dossie_pdf": None,
                "dossie_docx": None,
            },
            "export_validation": export_validation,
            "prestacao_contas_fontes": prestacao_contas_fontes,
        }
        job["status"] = "COMPLETED"
        job["logs"].append(f"[{datetime.now().strftime('%H:%M:%S')}] Pipeline concluído com status: {status_geral}")
        _job_repo.save_job(job)
    except Exception as e:
        logger.exception("Erro fatal no job de geração %s", job_id)
        err_msg = _formatar_erro_fatal(e)
        job["status"] = "FAILED"
        job["error"] = err_msg
        registrar_etapa_job(job_id, current_stage, "FAILED", error=err_msg)
        job["logs"].append(f"[{datetime.now().strftime('%H:%M:%S')}] {err_msg}")
        _job_repo.save_job(job)


@registrar_consumo
async def executar_job_melhoria(
    job_id: str,
    arquivo_path: Path,
    titulo_customizado: str | None,
    threshold: float,
    gerar_pdf: bool,
    gerar_docx: bool,
    tipo_documento: TipoDocumentoEnum = TipoDocumentoEnum.ARTIGO_CIENTIFICO,
) -> None:
    job = JOBS_STORE[job_id]
    job["status"] = "RUNNING"
    exporter = AcademicExporter()
    current_stage = "IMPROVEMENT_PIPELINE"
    res_final = {"score_medio_final": 0.0}

    try:
        steps = {step["step_name"]: step for step in listar_etapas_job(job_id)}
        pipeline_step = steps.get("IMPROVEMENT_PIPELINE", {})
        pipeline_payload = pipeline_step.get("payload") or {}
        md_path = _caminho_output_valido(pipeline_payload.get("md_path"), ".md")
        can_resume_pipeline = pipeline_step.get("status") == "COMPLETED" and md_path is not None

        if can_resume_pipeline:
            titulo = pipeline_payload.get("titulo", titulo_customizado or arquivo_path.stem)
            tema = pipeline_payload.get("tema", "Auditoria e Elevação para Banca de Doutorado")
            status_geral = pipeline_payload.get("status_geral", "HOMOLOGADO_SUCESSO")
            score_inicial = pipeline_payload.get("score_inicial", 0.0)
            score_medio = pipeline_payload.get("score_medio", 0.0)
            res_final = {"score_medio_final": score_medio}
            inconsistencias_antes = pipeline_payload.get("inconsistencias_antes", 0)
            inconsistencias_depois = pipeline_payload.get("inconsistencias_depois", 0)
            parecer_banca = pipeline_payload.get("parecer_banca", "")
            homologado = pipeline_payload.get("homologado", False)
            intervencoes = pipeline_payload.get("intervencoes", [])
            iteracoes_refinamento = pipeline_payload.get("iteracoes_refinamento", [])
            export_validation = pipeline_payload.get("export_validation")
            docx_path = _caminho_output_valido(pipeline_payload.get("docx_path"), ".docx")
            pdf_path = _caminho_output_valido(pipeline_payload.get("pdf_path"), ".pdf")
            dossie_md = _caminho_output_valido(pipeline_payload.get("dossie_md"), ".md")
            dossie_pdf = _caminho_output_valido(pipeline_payload.get("dossie_pdf"), ".pdf")
            dossie_docx = _caminho_output_valido(pipeline_payload.get("dossie_docx"), ".docx")
        else:
            current_stage = "IMPROVEMENT_PIPELINE"
            registrar_etapa_job(job_id, "IMPROVEMENT_PIPELINE", "RUNNING")
            improver = AcademicPaperImprover(threshold=threshold)
            state, relatorio = await improver.aprimorar_paper(
                caminho_arquivo=arquivo_path,
                titulo_customizado=titulo_customizado,
                progress_callback=lambda ev: registrar_evento_job(job_id, ev),
                gerar_pdf=gerar_pdf,
                gerar_docx=gerar_docx,
                tipo_documento=tipo_documento,
            )

            md_path = Path(relatorio["artigo_md_path"])
            docx_path = Path(relatorio["artigo_docx_path"]) if relatorio.get("artigo_docx_path") else None
            pdf_path = Path(relatorio["artigo_pdf_path"]) if relatorio.get("artigo_pdf_path") else None
            dossie_md = Path(relatorio["dossie_path"]) if relatorio.get("dossie_path") else None
            dossie_pdf = Path(relatorio["dossie_pdf_path"]) if relatorio.get("dossie_pdf_path") else None
            dossie_docx = Path(relatorio["dossie_docx_path"]) if relatorio.get("dossie_docx_path") else None

            diag_init = relatorio.get("diagnostico_inicial", {})
            res_final = relatorio.get("resultado_final", {})
            avisos_citacoes = relatorio.get("avisos_citacoes_humano", [])
            avisos_dados_externos = relatorio.get("avisos_dados_externos_humano", [])
            titulo = state.titulo
            tema = state.tema
            status_geral = state.status_geral
            score_inicial = diag_init.get("score_medio", 0.0)
            score_medio = res_final.get("score_medio_final", 0.0)
            inconsistencias_antes = diag_init.get("inconsistencias_citacao", 0)
            inconsistencias_depois = res_final.get("inconsistencias_citacao_finais", 0)
            parecer_banca = res_final.get("parecer_banca_final", "")
            homologado = res_final.get("homologado", False)
            intervencoes = relatorio.get("intervencoes_realizadas", [])
            iteracoes_refinamento = relatorio.get("iteracoes_refinamento", [])
            export_validation = relatorio.get("export_validation")
            registrar_etapa_job(job_id, "IMPROVEMENT_PIPELINE", "COMPLETED", payload={
                "titulo": titulo,
                "tema": tema,
                "status_geral": status_geral,
                "score_inicial": score_inicial,
                "score_medio": score_medio,
                "inconsistencias_antes": inconsistencias_antes,
                "inconsistencias_depois": inconsistencias_depois,
                "parecer_banca": parecer_banca,
                "homologado": homologado,
                "intervencoes": intervencoes,
                "iteracoes_refinamento": iteracoes_refinamento,
                "export_validation": export_validation,
                "md_path": str(md_path.resolve()),
                "docx_path": str(docx_path.resolve()) if docx_path else None,
                "pdf_path": str(pdf_path.resolve()) if pdf_path else None,
                "dossie_md": str(dossie_md.resolve()) if dossie_md else None,
                "dossie_pdf": str(dossie_pdf.resolve()) if dossie_pdf else None,
                "dossie_docx": str(dossie_docx.resolve()) if dossie_docx else None,
            })

        document_step = steps.get("DOCUMENT_EXPORT", {})
        document_done = document_step.get("status") == "COMPLETED"
        if document_done:
            document_payload = document_step.get("payload") or {}
            docx_path = _caminho_output_valido(document_payload.get("docx_path"), ".docx") or docx_path
            pdf_path = _caminho_output_valido(document_payload.get("pdf_path"), ".pdf") or pdf_path
            document_done = (not gerar_docx or docx_path is not None) and (not gerar_pdf or pdf_path is not None)

        if not document_done:
            current_stage = "DOCUMENT_EXPORT"
            registrar_etapa_job(job_id, "DOCUMENT_EXPORT", "RUNNING")
            if gerar_pdf and (not pdf_path or not pdf_path.exists()):
                pdf_path = exporter.compilar_pdf(md_path)
            if gerar_docx and (not docx_path or not docx_path.exists()):
                docx_path = exporter.compilar_docx(md_path)
            registrar_etapa_job(job_id, "DOCUMENT_EXPORT", "COMPLETED", payload={
                "docx_path": str(docx_path.resolve()) if docx_path else None,
                "pdf_path": str(pdf_path.resolve()) if pdf_path else None,
            })

        job["result"] = {
            "titulo": titulo,
            "tema": tema,
            "status_geral": status_geral,
            "score_inicial": score_inicial,
            "score_medio": score_medio,
            "inconsistencias_antes": inconsistencias_antes,
            "inconsistencias_depois": inconsistencias_depois,
            "parecer_banca": parecer_banca,
            "homologado": homologado,
            "intervencoes": intervencoes,
            "iteracoes_refinamento": iteracoes_refinamento,
            "export_validation": export_validation,
            "avisos_citacoes_humano": locals().get("avisos_citacoes", []),
            "avisos_dados_externos_humano": locals().get("avisos_dados_externos", []),
            "files": {
                "md": md_path.name if md_path and md_path.exists() else None,
                "docx": docx_path.name if docx_path and docx_path.exists() else None,
                "pdf": pdf_path.name if pdf_path and pdf_path.exists() else None,
                "dossie_md": dossie_md.name if dossie_md and dossie_md.exists() else None,
                "dossie_pdf": dossie_pdf.name if dossie_pdf and dossie_pdf.exists() else None,
                "dossie_docx": dossie_docx.name if dossie_docx and dossie_docx.exists() else None,
            },
        }
        job["status"] = "COMPLETED"
        job["logs"].append(
            f"[{datetime.now().strftime('%H:%M:%S')}] Elevação de paper concluída! Score final: {res_final.get('score_medio_final', 0.0):.2f}/100"
        )
        _job_repo.save_job(job)
    except Exception as e:
        logger.exception("Erro fatal no job de melhoria %s", job_id)
        err_msg = _formatar_erro_fatal(e)
        job["status"] = "FAILED"
        job["error"] = err_msg
        registrar_etapa_job(job_id, current_stage, "FAILED", error=err_msg)
        job["logs"].append(f"[{datetime.now().strftime('%H:%M:%S')}] {err_msg}")


@registrar_consumo
async def executar_job_traducao(
    job_id: str,
    req: TranslatePaperRequest,
    source_path: Path,
) -> None:
    job = JOBS_STORE[job_id]
    job["status"] = "RUNNING"
    exporter = AcademicExporter()
    current_stage = "TRANSLATION"

    try:
        dest = (req.idioma_destino or "es").lower()
        steps = {step["step_name"]: step for step in listar_etapas_job(job_id)}
        translation_step = steps.get("TRANSLATION", {})
        translation_payload = translation_step.get("payload") or {}
        md_path = _caminho_output_valido(translation_payload.get("md_path"), ".md")
        can_resume_translation = translation_step.get("status") == "COMPLETED" and md_path is not None

        if can_resume_translation:
            titulo = translation_payload.get("titulo", f"{source_path.stem} ({dest.upper()})")
            tema = translation_payload.get("tema", f"Tradução para {dest.upper()}")
            docx_path = _caminho_output_valido(translation_payload.get("docx_path"), ".docx")
            pdf_path = _caminho_output_valido(translation_payload.get("pdf_path"), ".pdf")
        else:
            current_stage = "TRANSLATION"
            registrar_etapa_job(job_id, "TRANSLATION", "RUNNING")
            texto_original = source_path.read_text(encoding="utf-8")
            texto_traduzido = await _traduzir_manuscrito(texto_original, dest)

            out_name = f"{source_path.stem}_{dest}.md"
            md_path = config.output_dir / out_name
            md_path.write_text(texto_traduzido, encoding="utf-8")
            titulo = f"{source_path.stem} ({dest.upper()})"
            tema = f"Tradução para {dest.upper()}"
            docx_path = None
            pdf_path = None
            registrar_etapa_job(job_id, "TRANSLATION", "COMPLETED", payload={
                "titulo": titulo,
                "tema": tema,
                "md_path": str(md_path.resolve()),
                "docx_path": None,
                "pdf_path": None,
            })

        document_step = steps.get("DOCUMENT_EXPORT", {})
        document_done = document_step.get("status") == "COMPLETED"
        if document_done:
            document_payload = document_step.get("payload") or {}
            docx_path = _caminho_output_valido(document_payload.get("docx_path"), ".docx") or docx_path
            pdf_path = _caminho_output_valido(document_payload.get("pdf_path"), ".pdf") or pdf_path
            document_done = (not req.gerar_docx or docx_path is not None) and (not req.gerar_pdf or pdf_path is not None)

        if not document_done:
            current_stage = "DOCUMENT_EXPORT"
            registrar_etapa_job(job_id, "DOCUMENT_EXPORT", "RUNNING")
            docx_path = exporter.compilar_docx(md_path) if req.gerar_docx and not docx_path else docx_path
            pdf_path = exporter.compilar_pdf(md_path) if req.gerar_pdf and not pdf_path else pdf_path
            registrar_etapa_job(job_id, "DOCUMENT_EXPORT", "COMPLETED", payload={
                "docx_path": str(docx_path.resolve()) if docx_path else None,
                "pdf_path": str(pdf_path.resolve()) if pdf_path else None,
            })

        job["result"] = {
            "titulo": titulo,
            "tema": tema,
            "status_geral": "TRADUCAO_PENDENTE_REVISAO",
            "score_medio": 0.0,
            "homologado": False,
            "files": {
                "md": md_path.name if md_path.exists() else None,
                "docx": docx_path.name if docx_path and docx_path.exists() else None,
                "pdf": pdf_path.name if pdf_path and pdf_path.exists() else None,
                "dossie_md": None,
                "dossie_pdf": None,
                "dossie_docx": None,
            },
        }
        job["status"] = "COMPLETED"
        job["logs"].append(f"[{datetime.now().strftime('%H:%M:%S')}] Tradução para '{dest}' concluída: {md_path.name}")
        _job_repo.save_job(job)
    except Exception as e:
        logger.exception("Erro fatal no job de tradução %s", job_id)
        err_msg = _formatar_erro_fatal(e)
        job["status"] = "FAILED"
        job["error"] = err_msg
        registrar_etapa_job(job_id, current_stage, "FAILED", error=err_msg)
        job["logs"].append(f"[{datetime.now().strftime('%H:%M:%S')}] {err_msg}")
        _job_repo.save_job(job)


def _formatar_erro_fatal(e: Exception) -> str:
    """Formata erro fatal de job destacando falha 402 (créditos OpenRouter) quando aplicável."""
    err_msg = str(e)
    if "402" in err_msg or "Payment Required" in err_msg or "requires more credits" in err_msg:
        return (
            "⚠️ CRÍTICO: Créditos do OpenRouter insuficientes (Erro 402 - Payment Required). "
            "O saldo de créditos pré-pagos foi esgotado. Recarregue em https://openrouter.ai/settings/credits "
            "para continuar executando os modelos de fronteira."
        )
    return f"Erro fatal: {err_msg}"
