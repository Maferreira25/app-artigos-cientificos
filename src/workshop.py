"""Oficina assistida. Fontes e versões pertencem ao navegador que criou o trabalho."""
import asyncio
import hashlib
import json
import re
import secrets
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StringConstraints

from src.config import config
from src.model_selection import use_model_preferences
from src.web_history import resolver_caminho_seguro_output
from src.workshop_analysis import analyze

router = APIRouter()
COOKIE = "oficina_acesso"
MAX_BYTES = 12 * 1024 * 1024


@contextmanager
def database():
    with closing(sqlite3.connect(config.jobs_db_path, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS workshops
            (id TEXT PRIMARY KEY, owner TEXT NOT NULL, topic TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS workshop_sources
            (work TEXT NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL, pages TEXT NOT NULL,
             original BLOB NOT NULL, PRIMARY KEY(work,id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS workshop_analysis
            (work TEXT NOT NULL, kind TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(work,kind))""")
        db.execute("""CREATE TABLE IF NOT EXISTS workshop_versions
            (work TEXT NOT NULL, section TEXT NOT NULL, version INTEGER NOT NULL,
             title TEXT NOT NULL, body TEXT NOT NULL, review TEXT,
             PRIMARY KEY(work,section,version))""")
        yield db


def authorize(db, work, request):
    owner = request.cookies.get(COOKIE, "")
    record = db.execute("SELECT topic FROM workshops WHERE id=? AND owner=?", (work, owner)).fetchone()
    if record is None:
        raise HTTPException(404, "Trabalho não encontrado neste navegador.")
    return record["topic"]


def extract_pdf(content):
    try:
        import pymupdf
    except ImportError:
        raise HTTPException(503, "O leitor de PDF está indisponível.") from None
    try:
        with pymupdf.open(stream=content, filetype="pdf") as doc:
            if doc.needs_pass or not 1 <= len(doc) <= 120:
                raise HTTPException(422, "Use um PDF sem senha com até 120 páginas.")
            pages = []
            total = 0
            for page in doc:
                text = page.get_text().strip()
                total += len(text)
                if total > 600_000:
                    raise HTTPException(422, "O PDF ultrapassa o limite de texto por documento.")
                pages.append(text)
    except (RuntimeError, ValueError):
        raise HTTPException(422, "Não foi possível ler o PDF.") from None
    if not any(pages):
        raise HTTPException(422, "O PDF precisa conter texto selecionável.")
    return pages


@router.get("/oficina", include_in_schema=False)
def workshop_page():
    return FileResponse(Path(__file__).parent / "static" / "workshop.html")


@router.post("/api/oficina")
async def new_work(request: Request, response: Response, titulo: str = Form(min_length=1, max_length=240),
                   arquivos: list[UploadFile] = File(), manuscrito: str = Form(default="", max_length=255)):
    if not titulo.strip() or not 1 <= len(arquivos) <= 6:
        raise HTTPException(422, "Informe o tema e selecione de um a seis PDFs.")
    work, owner = uuid4().hex, request.cookies.get(COOKIE)
    if not owner or not re.fullmatch(r"[A-Za-z0-9_-]{43}", owner):
        owner = secrets.token_urlsafe(32)
    records = {}
    total = 0
    for file in arquivos:
        content = await file.read(MAX_BYTES - total + 1)
        total += len(content)
        if total > MAX_BYTES:
            raise HTTPException(413, "Os documentos juntos devem ter até 12 MB.")
        if not content.startswith(b"%PDF-"):
            raise HTTPException(422, "Selecione apenas arquivos PDF.")
        key = hashlib.sha256(content).hexdigest()
        if key not in records:
            pages = await asyncio.to_thread(extract_pdf, content)
            records[key] = (work, key, Path(file.filename or "Documento.pdf").name[:240],
                            json.dumps(pages, ensure_ascii=False), content)

    def save():
        sections = []
        if manuscrito:
            path = resolver_caminho_seguro_output(manuscrito)
            if not path.is_file() or path.suffix.lower() != ".md":
                raise HTTPException(404, "Manuscrito não encontrado no acervo.")
            if path.stat().st_size > 400000:
                raise HTTPException(413, "O manuscrito excede o limite de importação.")
            name, lines = "Abertura", []
            for line in path.read_text(encoding="utf-8").splitlines():
                heading = re.fullmatch(r"#{1,3}\s+(.+)", line)
                if heading:
                    if lines and any(s.strip() for s in lines):
                        sections.append((name,"\n".join(lines).strip()))
                    name, lines = heading[1], []
                else:
                    lines.append(line)
            if lines and any(s.strip() for s in lines):
                sections.append((name,"\n".join(lines).strip()))
            if not sections:
                raise HTTPException(422, "O manuscrito não contém texto para revisar.")
        with database() as db:
            db.execute("INSERT INTO workshops VALUES(?,?,?)", (work, owner, titulo.strip()))
            db.executemany("INSERT INTO workshop_sources VALUES(?,?,?,?,?)", records.values())
            db.executemany("INSERT INTO workshop_versions VALUES(?,?,1,?,?,NULL)",
                           [(work,uuid4().hex,name,body) for name,body in sections])

    await asyncio.to_thread(save)
    response.set_cookie(COOKIE, owner, httponly=True, samesite="strict", secure=request.url.scheme == "https",
                        path="/api/oficina", max_age=60*60*24*365)
    return {"id": work}


@router.get("/api/oficina/{work}")
def details(work: str, request: Request):
    with database() as db:
        topic = authorize(db, work, request)
        rows = db.execute("SELECT id,name,pages FROM workshop_sources WHERE work=?", (work,))
        analyses = {r["kind"]: json.loads(r["result"]) for r in db.execute(
            "SELECT kind,result FROM workshop_analysis WHERE work=?", (work,))}
        sections = {}
        for row in db.execute("SELECT * FROM workshop_versions WHERE work=? ORDER BY rowid", (work,)):
            section = sections.setdefault(row["section"], {"id": row["section"], "title": row["title"], "versions": []})
            section["versions"].append({"version": row["version"], "body": row["body"],
                                        "analysis": json.loads(row["review"]) if row["review"] else None})
        return {"topic": topic, "sections": list(sections.values()), "analyses": analyses, "sources": [{"id": r["id"], "name": r["name"],
                "pages": json.loads(r["pages"])} for r in rows]}


@router.post("/api/oficina/{work}/matriz", dependencies=[Depends(use_model_preferences)])
async def matrix(work: str, request: Request):
    data = await asyncio.to_thread(details, work, request)
    if "matriz" in data["analyses"]:
        return data["analyses"]["matriz"]
    result = await analyze("literature", "Construa uma matriz comparativa. Para estudos, indique objetivo, método, "
                           "amostra, achados e limites. Para julgados, questão, fundamento, decisão e alcance. "
                           "Use label para nomear a coluna. Aponte documentos sem dados suficientes.",
                           data["topic"], data["sources"])
    return await asyncio.to_thread(save_analysis, work, "matriz", result)


def save_analysis(work, kind, result):
    with database() as db:
        db.execute("INSERT OR IGNORE INTO workshop_analysis VALUES(?,?,?)", (work, kind, json.dumps(result)))
        return json.loads(db.execute("SELECT result FROM workshop_analysis WHERE work=? AND kind=?", (work, kind)).fetchone()[0])


@router.post("/api/oficina/{work}/plano", dependencies=[Depends(use_model_preferences)])
async def plan(work: str, request: Request):
    data = await asyncio.to_thread(details, work, request)
    if "plano" in data["analyses"]:
        return data["analyses"]["plano"]
    result = await analyze("supervisor", "Proponha um plano de seções. Examine a questão por perspectivas "
                           "concorrentes. Para cada seção, use o título em label, explique em text qual pergunta "
                           "responder, a objeção mais forte e como investigá-la. Registre lacunas em pending.",
                           data["topic"], data["sources"])
    return await asyncio.to_thread(save_analysis, work, "plano", result)


Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
Instruction = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class SectionInput(BaseModel):
    title: Title
    body: str = Field(default="", max_length=24000)


class Revision(BaseModel):
    version: int = Field(ge=1)
    instruction: Instruction


class Restoration(BaseModel):
    version: int = Field(ge=1)
    target: int = Field(ge=1)


class ApprovedPlan(BaseModel):
    titles: list[Title] = Field(min_length=1, max_length=20)


@router.post("/api/oficina/{work}/plano/aprovar")
def approve_plan(work: str, choice: ApprovedPlan, request: Request):
    titles = list(dict.fromkeys(choice.titles))
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        authorize(db, work, request)
        old = db.execute("SELECT result FROM workshop_analysis WHERE work=? AND kind='aprovado'", (work,)).fetchone()
        if old:
            if json.loads(old[0]) == titles:
                return {"titles": titles}
            raise HTTPException(409, "Este plano já foi aprovado.")
        for name in titles:
            db.execute("INSERT INTO workshop_versions VALUES(?,?,1,?,'',NULL)", (work, uuid4().hex, name))
        db.execute("INSERT INTO workshop_analysis VALUES(?,'aprovado',?)", (work,json.dumps(titles)))
    return {"titles": titles}


@router.post("/api/oficina/{work}/avaliar", dependencies=[Depends(use_model_preferences)])
async def evaluate(work: str, request: Request):
    data = await asyncio.to_thread(details, work, request)
    draft = {s["id"]: {"title": s["title"], "version": s["versions"][-1]["version"],
                       "body": s["versions"][-1]["body"]} for s in data["sections"] if s["versions"][-1]["body"]}
    if not draft:
        raise HTTPException(422, "Inclua texto em pelo menos uma seção.")
    context = json.dumps(draft, ensure_ascii=False)
    if len(context) > 96000:
        raise HTTPException(422, "O manuscrito excede o limite desta avaliação conjunta.")
    kind = "parecer-" + hashlib.sha256(context.encode()).hexdigest()
    if kind in data["analyses"]:
        return data["analyses"][kind]
    result = await analyze("defense", "Examine amostra, vieses, generalizações e explicações alternativas. "
                           "Compare números em resumo, seções e tabelas para a mesma medida e população. "
                           "Identifique seção, gravidade, motivo e correção concreta para cada achado. "
                           "Diferencie ausência de suporte de contradição.", data["topic"], data["sources"], context)
    return await asyncio.to_thread(save_analysis, work, kind, result)


@router.post("/api/oficina/{work}/secoes")
def add_section(work: str, section: SectionInput, request: Request):
    with database() as db:
        authorize(db, work, request)
        key = uuid4().hex
        db.execute("INSERT INTO workshop_versions VALUES(?,?,1,?,?,NULL)", (work, key, section.title, section.body))
        return {"id": key}


def append_version(work, key, expected, title, body, review):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT MAX(version) FROM workshop_versions WHERE work=? AND section=?", (work,key)).fetchone()[0]
        if current != expected:
            raise HTTPException(409, "A seção mudou. Reabra o trabalho para comparar a versão mais recente.")
        db.execute("INSERT INTO workshop_versions VALUES(?,?,?,?,?,?)",
                   (work, key, expected+1, title, body, json.dumps(review) if review else None))
    return {"id": key, "version": expected+1}


@router.post("/api/oficina/{work}/secoes/{key}/revisar", dependencies=[Depends(use_model_preferences)])
async def revise_section(work: str, key: str, revision: Revision, request: Request):
    data = await asyncio.to_thread(details, work, request)
    sections = data["sections"]
    index = next((i for i, s in enumerate(sections) if s["id"] == key), None)
    if index is None:
        raise HTTPException(404, "Seção não encontrada.")
    section = sections[index]
    previous = section["versions"][-1]
    if previous["version"] != revision.version:
        raise HTTPException(409, "A seção já tem uma versão mais recente.")
    neighbors = [sections[i]["versions"][-1]["body"][-1200:] if i < index
                 else sections[i]["versions"][-1]["body"][:1200]
                 for i in (index-1, index+1) if 0 <= i < len(sections)]
    context = json.dumps({"seção": section["title"], "texto": previous["body"], "vizinhas": neighbors,
                          "pedido": revision.instruction}, ensure_ascii=False)
    review = await analyze("writer", "Redija a seção pedida. Cada item é um parágrafo sustentado pelo trecho. "
                           "Indique em pending ressalvas metodológicas ou ajustes de transição com as seções vizinhas.",
                           data["topic"], data["sources"], context)
    if not review["items"]:
        raise HTTPException(422, review["pending"] or "Faltam evidências para revisar a seção.")
    body = "\n\n".join(item["text"] for item in review["items"])
    return await asyncio.to_thread(append_version, work, key, revision.version, section["title"], body, review)


@router.post("/api/oficina/{work}/secoes/{key}/restaurar")
def restore(work: str, key: str, choice: Restoration, request: Request):
    with database() as db:
        authorize(db, work, request)
        row = db.execute("SELECT title,body,review FROM workshop_versions WHERE work=? AND section=? AND version=?",
                         (work,key,choice.target)).fetchone()
        if not row:
            raise HTTPException(404, "Versão não encontrada.")
    return append_version(work, key, choice.version, row["title"], row["body"],
                          json.loads(row["review"]) if row["review"] else None)


@router.get("/api/oficina/{work}/pdf/{source}")
def original_pdf(work: str, source: str, request: Request):
    with database() as db:
        authorize(db, work, request)
        record = db.execute("SELECT original FROM workshop_sources WHERE work=? AND id=?", (work, source)).fetchone()
        if not record:
            raise HTTPException(404, "Fonte não encontrada.")
    return Response(record["original"], media_type="application/pdf",
                    headers={"Content-Disposition": "attachment; filename=fonte.pdf", "Cache-Control": "private, no-store"})
