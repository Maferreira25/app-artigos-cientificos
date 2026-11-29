import json
import logging
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List, Literal

from pydantic import BaseModel, Field

from src.config import config
from src.schemas import GateAvaliadoEnum, TipoDocumentoEnum
from src.orchestrator import AcademicPipelineOrchestrator
from src.improver import AcademicPaperImprover
from src.exporter import AcademicExporter
from src.agents.sectional_writer_agent import SectionalWriterAgent
from src.llm import LlmClient

logger = logging.getLogger(__name__)


class JobRepository:
    """Persistência local de jobs em SQLite mantendo apenas os últimos `max_jobs` registros."""

    def __init__(self, db_path: Optional[Path] = None, max_jobs: Optional[int] = None):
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
            conn.commit()

    def save_job(self, job_data: Dict[str, Any]) -> None:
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

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        if not row:
            return None
        return json.loads(row[0])

    def list_jobs(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM jobs ORDER BY created_at DESC LIMIT ?",
                (self.max_jobs,),
            ).fetchall()
        return [json.loads(r[0]) for r in rows]


_job_repo = JobRepository()
# Cache em memória sincronizado com SQLite para compatibilidade com leitores legados
JOBS_STORE: Dict[str, Dict[str, Any]] = {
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
        "modelo": config.model_supervisor,
    },
    GateAvaliadoEnum.GATE_2_BIBLIOGRAFICO.value: {
        "numero": 2,
        "titulo": "Revisão Sistemática PRISMA & MCP",
        "modelo": config.model_literature,
    },
    GateAvaliadoEnum.GATE_3_METODOLOGICO.value: {
        "numero": 3,
        "titulo": "Metodologia & Jurimetria Empírica",
        "modelo": config.model_methodology,
    },
    GateAvaliadoEnum.GATE_4_REDACAO_SECCIONAL.value: {
        "numero": 4,
        "titulo": "Redação Seccional Dialética",
        "modelo": config.model_writer,
    },
    GateAvaliadoEnum.GATE_5_CITACOES_BANCA.value: {
        "numero": 5,
        "titulo": "Auditoria Anti-Alucinação & Banca",
        "modelo": config.model_defense,
    },
    GateAvaliadoEnum.GATE_6_HOMOLOGACAO_FINAL.value: {
        "numero": 6,
        "titulo": "Homologação Final ABNT",
        "modelo": config.model_supervisor,
    },
}


class GeneratePaperRequest(BaseModel):
    titulo: str = Field(..., min_length=5, description="Título da tese ou artigo científico")
    tema: str = Field(..., min_length=5, description="Tema ou questão central de pesquisa")
    tipo_documento: TipoDocumentoEnum = Field(
        TipoDocumentoEnum.ARTIGO_CIENTIFICO,
        description="Formato alvo: ARTIGO_CIENTIFICO (ABNT NBR 6022) ou PROJETO_TESE (ABNT NBR 15287 / 14724)"
    )
    recorte_tematico: Optional[str] = Field(None, description="Problema, hipótese preliminar ou recorte opcional")
    idioma: Literal["pt", "es"] = Field("pt", description="Idioma do documento ('pt' ou 'es')")
    threshold: float = Field(85.0, ge=50.0, le=100.0, description="Nota de corte mínima (padrão 85.0)")
    gerar_pdf: bool = Field(True, description="Compilar saída em PDF ABNT")
    gerar_docx: bool = Field(True, description="Compilar saída em DOCX ABNT")


class TranslatePaperRequest(BaseModel):
    filename: str = Field(..., min_length=1)
    idioma_destino: str = Field(..., description="Idioma destino: 'pt' ou 'es'")
    gerar_pdf: bool = True
    gerar_docx: bool = True


def criar_estado_inicial_gates() -> Dict[str, Dict[str, Any]]:
    gates = {}
    for g_key in GATE_ORDER:
        info = GATE_LABELS[g_key]
        gates[g_key] = {
            "gate": g_key,
            "numero": info["numero"],
            "titulo": info["titulo"],
            "modelo": info["modelo"],
            "status": "PENDING",
            "score": None,
            "decisao": None,
            "autorizado": None,
            "diagnostico": "",
        }
    return gates


def obter_job(job_id: str) -> Optional[Dict[str, Any]]:
    return JOBS_STORE.get(job_id) or _job_repo.get_job(job_id)


def listar_jobs() -> List[Dict[str, Any]]:
    return _job_repo.list_jobs()


def criar_job(
    mode: str,
    titulo: str,
    tema: str,
    threshold: float,
    initial_log: str,
    idioma: str = "pt",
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
    }
    JOBS_STORE[job_id] = job_data
    _job_repo.save_job(job_data)
    return job_id


def registrar_evento_job(job_id: str, evento: Dict[str, Any]) -> None:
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
        for field in ("score", "decisao", "autorizado"):
            if field in evento and evento[field] is not None:
                g_entry[field] = evento[field]
        if evento.get("diagnostico"):
            g_entry["diagnostico"] = evento["diagnostico"]

    job["updated_at"] = datetime.now().isoformat()
    _job_repo.save_job(job)


async def executar_job_geracao(job_id: str, req: GeneratePaperRequest) -> None:
    job = JOBS_STORE[job_id]
    job["status"] = "RUNNING"
    exporter = AcademicExporter()

    try:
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
        )

        md_path = exporter.gerar_markdown_consolidado(state)
        docx_path = exporter.compilar_docx(md_path) if req.gerar_docx else None
        pdf_path = exporter.compilar_pdf(md_path) if req.gerar_pdf else None

        scores = [p.score_global for p in state.pareceres_gates.values()]
        score_medio = round(sum(scores) / len(scores), 2) if scores else 0.0

        job["result"] = {
            "titulo": state.titulo,
            "tema": state.tema,
            "status_geral": state.status_geral,
            "score_medio": score_medio,
            "homologado": state.status_geral == "HOMOLOGADO_SUCESSO",
            "files": {
                "md": md_path.name if md_path and md_path.exists() else None,
                "docx": docx_path.name if docx_path and docx_path.exists() else None,
                "pdf": pdf_path.name if pdf_path and pdf_path.exists() else None,
                "dossie_md": None,
                "dossie_pdf": None,
                "dossie_docx": None,
            },
        }
        job["status"] = "COMPLETED"
        job["logs"].append(f"[{datetime.now().strftime('%H:%M:%S')}] Pipeline concluído com status: {state.status_geral}")
        _job_repo.save_job(job)
    except Exception as e:
        logger.exception("Erro fatal no job de geração %s", job_id)
        job["status"] = "FAILED"
        job["error"] = str(e)
        job["logs"].append(f"[{datetime.now().strftime('%H:%M:%S')}] Erro fatal: {e}")
        _job_repo.save_job(job)


async def executar_job_melhoria(
    job_id: str,
    arquivo_path: Path,
    titulo_customizado: Optional[str],
    threshold: float,
    gerar_pdf: bool,
    gerar_docx: bool,
    tipo_documento: TipoDocumentoEnum = TipoDocumentoEnum.ARTIGO_CIENTIFICO,
) -> None:
    job = JOBS_STORE[job_id]
    job["status"] = "RUNNING"
    exporter = AcademicExporter()

    try:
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

        if gerar_pdf and (not pdf_path or not pdf_path.exists()):
            pdf_path = exporter.compilar_pdf(md_path)
        if gerar_docx and (not docx_path or not docx_path.exists()):
            docx_path = exporter.compilar_docx(md_path)

        dossie_md = Path(relatorio["dossie_path"]) if relatorio.get("dossie_path") else None
        dossie_pdf = Path(relatorio["dossie_pdf_path"]) if relatorio.get("dossie_pdf_path") else None
        dossie_docx = Path(relatorio["dossie_docx_path"]) if relatorio.get("dossie_docx_path") else None

        diag_init = relatorio.get("diagnostico_inicial", {})
        res_final = relatorio.get("resultado_final", {})

        job["result"] = {
            "titulo": state.titulo,
            "tema": state.tema,
            "status_geral": state.status_geral,
            "score_inicial": diag_init.get("score_medio", 0.0),
            "score_medio": res_final.get("score_medio_final", 0.0),
            "inconsistencias_antes": diag_init.get("inconsistencias_citacao", 0),
            "inconsistencias_depois": res_final.get("inconsistencias_citacao_finais", 0),
            "parecer_banca": res_final.get("parecer_banca_final", ""),
            "homologado": res_final.get("homologado", False),
            "intervencoes": relatorio.get("intervencoes_realizadas", []),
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
    except Exception as e:
        logger.exception("Erro fatal no job de melhoria %s", job_id)
        job["status"] = "FAILED"
        job["error"] = str(e)
        job["logs"].append(f"[{datetime.now().strftime('%H:%M:%S')}] Erro fatal: {e}")


async def executar_job_traducao(
    job_id: str,
    req: TranslatePaperRequest,
    source_path: Path,
) -> None:
    job = JOBS_STORE[job_id]
    job["status"] = "RUNNING"
    _job_repo.save_job(job)
    exporter = AcademicExporter()

    try:
        dest = (req.idioma_destino or "es").lower()
        texto_original = source_path.read_text(encoding="utf-8")
        llm_client = LlmClient()
        texto_traduzido = await SectionalWriterAgent.traduzir_manuscrito(
            texto_original, dest, llm_client
        )

        out_name = f"{source_path.stem}_{dest}.md"
        md_path = config.output_dir / out_name
        md_path.write_text(texto_traduzido, encoding="utf-8")

        docx_path = exporter.compilar_docx(md_path) if req.gerar_docx else None
        pdf_path = exporter.compilar_pdf(md_path) if req.gerar_pdf else None

        job["result"] = {
            "titulo": f"{source_path.stem} ({dest.upper()})",
            "tema": f"Tradução para {dest.upper()}",
            "status_geral": "HOMOLOGADO_SUCESSO",
            "score_medio": 100.0,
            "homologado": True,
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
        job["status"] = "FAILED"
        job["error"] = str(e)
        job["logs"].append(f"[{datetime.now().strftime('%H:%M:%S')}] Erro fatal: {e}")
        _job_repo.save_job(job)
