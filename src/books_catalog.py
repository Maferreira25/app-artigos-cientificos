"""Catálogo de livros, busca dirigida por ID e ingestão isolada de PDFs."""
import hashlib
import logging
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from src.config import config
from src.importer import AcademicPaperImporter, PdfExtractionError

logger = logging.getLogger(__name__)

MAX_PDF_BYTES = 50 * 1024 * 1024  # 50 MB
CHUNK_SIZE_CHARS = 1200
CHUNK_OVERLAP_CHARS = 150


def _now_iso() -> str:
    return datetime.now().isoformat()


def _sanitizar_nome_pdf(filename: str) -> str:
    base = Path(filename or "livro.pdf").name
    stem = re.sub(r"[^a-zA-Z0-9_\-]", "_", Path(base).stem).strip("._") or "livro"
    return f"{stem[:120]}.pdf"


def _gerar_chunks_com_paginas(
    paginas: list[dict[str, Any]],
    chunk_size: int = CHUNK_SIZE_CHARS,
    overlap: int = CHUNK_OVERLAP_CHARS,
) -> list[dict[str, Any]]:
    """Divide o texto das páginas em trechos preservando página do arquivo e numeração impressa."""
    chunks: list[dict[str, Any]] = []
    chunk_idx = 0
    for pag in paginas:
        texto = (pag.get("text") or "").strip()
        if not texto:
            continue
        file_page = pag.get("file_page")
        printed_page = pag.get("printed_page")
        start = 0
        while start < len(texto):
            end = min(len(texto), start + chunk_size)
            trecho = texto[start:end].strip()
            if trecho:
                chunks.append({
                    "chunk_index": chunk_idx,
                    "content": trecho,
                    "page": file_page,
                    "printed_page": printed_page,
                })
                chunk_idx += 1
            if end >= len(texto):
                break
            start = max(start + 1, end - overlap)
    return chunks


class BookUploadRepository:
    """Persistência local em SQLite do estado de envio e indexação de PDFs."""

    def __init__(self, db_path: Path | None = None):
        self.db_path = Path(db_path) if db_path else config.jobs_db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS book_uploads (
                    book_id TEXT PRIMARY KEY,
                    sha256 TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    author TEXT NOT NULL,
                    edition TEXT NOT NULL DEFAULT '',
                    filename TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    error TEXT NOT NULL DEFAULT '',
                    action_hint TEXT NOT NULL DEFAULT '',
                    storage_path TEXT NOT NULL DEFAULT '',
                    pages_total INTEGER NOT NULL DEFAULT 0,
                    chunks_total INTEGER NOT NULL DEFAULT 0,
                    chunks_indexed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    def get_by_sha256(self, sha256: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM book_uploads WHERE sha256 = ?", (sha256,)).fetchone()
        return dict(row) if row else None

    def get_by_id(self, book_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM book_uploads WHERE book_id = ?", (book_id,)).fetchone()
        return dict(row) if row else None

    def create_or_get_by_sha256(
        self,
        *,
        book_id: str,
        sha256: str,
        title: str,
        author: str,
        edition: str,
        filename: str,
        size_bytes: int,
        pages_total: int,
    ) -> tuple[dict[str, Any], bool]:
        """Registra novo envio ou retorna o existente em caso de conteúdo idêntico/simultâneo."""
        now = _now_iso()
        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO book_uploads (
                    book_id, sha256, title, author, edition, filename, size_bytes,
                    status, pages_total, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'QUEUED', ?, ?, ?)
                """,
                (book_id, sha256, title, author, edition, filename, size_bytes, pages_total, now, now),
            )
            created = cur.rowcount == 1
            row = conn.execute("SELECT * FROM book_uploads WHERE sha256 = ?", (sha256,)).fetchone()
        return dict(row), created

    def update_status(self, book_id: str, status: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {
            "error", "action_hint", "storage_path", "pages_total",
            "chunks_total", "chunks_indexed", "title", "author", "edition",
        }
        updates = ["status = ?", "updated_at = ?"]
        params: list[Any] = [status, _now_iso()]
        for k, v in fields.items():
            if k in allowed:
                updates.append(f"{k} = ?")
                params.append(v)
        params.append(book_id)
        with closing(self._connect()) as conn, conn:
            conn.execute(f"UPDATE book_uploads SET {', '.join(updates)} WHERE book_id = ?", params)
            row = conn.execute("SELECT * FROM book_uploads WHERE book_id = ?", (book_id,)).fetchone()
        return dict(row) if row else None

    def list_available(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM book_uploads WHERE status = 'AVAILABLE' ORDER BY title ASC, created_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]


class BooksCatalogService:
    """Serviço unificado para catálogo de livros, leitura dirigida por ID e ingestão segura."""

    def __init__(
        self,
        *,
        db_path: Path | None = None,
        qdrant_url: str | None = None,
        qdrant_key: str | None = None,
        qdrant_collection: str | None = None,
        supabase_url: str | None = None,
        supabase_write_key: str | None = None,
        supabase_bucket: str | None = None,
        supabase_table: str | None = None,
        gemini_api_key: str | None = None,
        qdrant_transport: httpx.BaseTransport | None = None,
        supabase_transport: httpx.BaseTransport | None = None,
        gemini_transport: httpx.BaseTransport | None = None,
    ):
        self.repo = BookUploadRepository(db_path=db_path)
        self.qdrant_url = (qdrant_url if qdrant_url is not None else (config.qdrant_url or "")).rstrip("/")
        self.qdrant_key = qdrant_key if qdrant_key is not None else (config.qdrant_api_key or "")
        self.qdrant_collection = (
            qdrant_collection
            if qdrant_collection is not None
            else (config.books_qdrant_collection or config.qdrant_book_collection or "livros_rag")
        )
        self.supabase_url = (supabase_url if supabase_url is not None else (config.supabase_url or "")).rstrip("/")
        self.supabase_write_key = (
            supabase_write_key if supabase_write_key is not None else (config.books_write_supabase_key or "")
        )
        self.supabase_bucket = supabase_bucket or config.books_storage_bucket or "livros-rag"
        self.supabase_table = supabase_table or config.books_supabase_table or "livros_rag"
        self.gemini_api_key = gemini_api_key if gemini_api_key is not None else (config.gemini_api_key or "")
        self.gemini_embedding_model = config.gemini_embedding_model or "gemini-embedding-001"
        self._qdrant_transport = qdrant_transport
        self._supabase_transport = supabase_transport
        self._gemini_transport = gemini_transport

    def _qdrant_client(self) -> httpx.Client:
        return httpx.Client(
            headers={"api-key": self.qdrant_key, "Content-Type": "application/json"},
            timeout=20.0,
            transport=self._qdrant_transport,
        )

    def _supabase_write_client(self) -> httpx.Client:
        headers = {"apikey": self.supabase_write_key}
        if not self.supabase_write_key.startswith(("sb_publishable_", "sb_secret_")):
            headers["Authorization"] = f"Bearer {self.supabase_write_key}"
        return httpx.Client(headers=headers, timeout=30.0, transport=self._supabase_transport)

    def _gerar_embedding_768(self, texto: str) -> list[float] | None:
        """Gera vetor de 768 dimensões compatível com a coleção livros_rag, rotacionando chaves Gemini."""
        chaves = [self.gemini_api_key] if self.gemini_api_key else []
        for k in config.all_gemini_keys():
            if k not in chaves:
                chaves.append(k)
        if not chaves or not texto.strip():
            return None
        url = (
            f"{config.gemini_base_url.rstrip('/')}/models/"
            f"{self.gemini_embedding_model}:embedContent"
        )
        for chave in chaves:
            try:
                with httpx.Client(timeout=20.0, transport=self._gemini_transport) as client:
                    resp = client.post(
                        url,
                        params={"key": chave},
                        json={
                            "model": f"models/{self.gemini_embedding_model}",
                            "content": {"parts": [{"text": texto[:6000]}]},
                            "outputDimensionality": 768,
                        },
                    )
                    if resp.status_code in (401, 403, 429):
                        logger.warning("Chave Gemini indisponível para embedding (%s); tentando próxima.", resp.status_code)
                        continue
                    resp.raise_for_status()
                    values = resp.json().get("embedding", {}).get("values", [])
                    if len(values) == 768:
                        return values
            except Exception as exc:
                logger.warning("Falha ao gerar embedding 768d: %s", exc)
        return None

    def _coletar_livros_qdrant(self) -> dict[str, dict[str, Any]]:
        """Agrega entradas únicas de obras existentes em livros_rag sem carregar textos completos."""
        if not (self.qdrant_url and self.qdrant_key and self.qdrant_collection):
            return {}
        books: dict[str, dict[str, Any]] = {}
        offset = None
        with self._qdrant_client() as client:
            while True:
                body: dict[str, Any] = {
                    "limit": 500,
                    "with_vector": False,
                    "with_payload": ["book_id", "title", "author", "edition", "page"],
                }
                if offset is not None:
                    body["offset"] = offset
                resp = client.post(
                    f"{self.qdrant_url}/collections/{self.qdrant_collection}/points/scroll",
                    json=body,
                )
                resp.raise_for_status()
                result = resp.json().get("result", {})
                points = result.get("points", [])
                for pt in points:
                    pl = pt.get("payload") or {}
                    bid = str(pl.get("book_id") or "").strip()
                    if not bid:
                        continue
                    entry = books.get(bid)
                    if entry is None:
                        books[bid] = {
                            "book_id": bid,
                            "title": str(pl.get("title") or "Obra sem título").strip(),
                            "author": str(pl.get("author") or "Autor não informado").strip(),
                            "edition": str(pl.get("edition") or "").strip(),
                            "chunks_count": 1,
                            "has_page_metadata": pl.get("page") is not None,
                            "source": "acervo",
                            "status": "AVAILABLE",
                        }
                    else:
                        entry["chunks_count"] += 1
                        if pl.get("edition") and not entry["edition"]:
                            entry["edition"] = str(pl["edition"]).strip()
                        if pl.get("page") is not None:
                            entry["has_page_metadata"] = True
                offset = result.get("next_page_offset")
                if offset is None or not points:
                    break
        return books

    def listar_livros(
        self,
        *,
        query: str = "",
        page: int = 1,
        page_size: int = 15,
    ) -> dict[str, Any]:
        """Lista obras do catálogo em modo leitura, com ordenação estável e paginação."""
        books_map = self._coletar_livros_qdrant()
        for local_rec in self.repo.list_available():
            bid = local_rec["book_id"]
            if bid not in books_map:
                books_map[bid] = {
                    "book_id": bid,
                    "title": local_rec["title"],
                    "author": local_rec["author"],
                    "edition": local_rec.get("edition") or "",
                    "chunks_count": local_rec.get("chunks_indexed") or 0,
                    "has_page_metadata": True,
                    "source": "upload",
                    "status": local_rec["status"],
                }

        items = list(books_map.values())
        q = query.strip().lower()
        if q:
            items = [
                b for b in items
                if q in b["title"].lower()
                or q in b["author"].lower()
                or q in b.get("edition", "").lower()
                or q in b["book_id"].lower()
            ]

        items.sort(key=lambda b: (b["title"].lower(), b.get("edition", "").lower(), b["book_id"]))
        total = len(items)
        page_size = max(1, min(page_size, 100))
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = max(1, min(page, total_pages))
        start = (page - 1) * page_size
        return {
            "items": items[start : start + page_size],
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    def obter_livro(self, book_id: str) -> dict[str, Any] | None:
        """Localiza uma obra específica por ID e verifica sua disponibilidade."""
        bid = (book_id or "").strip()
        if not bid:
            return None
        local_rec = self.repo.get_by_id(bid)
        if local_rec and local_rec.get("status") != "AVAILABLE":
            return {
                "book_id": bid,
                "title": local_rec["title"],
                "author": local_rec["author"],
                "edition": local_rec.get("edition") or "",
                "status": local_rec["status"],
                "available": False,
            }
        if not (self.qdrant_url and self.qdrant_key and self.qdrant_collection):
            return None
        with self._qdrant_client() as client:
            resp = client.post(
                f"{self.qdrant_url}/collections/{self.qdrant_collection}/points/scroll",
                json={
                    "limit": 1,
                    "with_vector": False,
                    "with_payload": ["book_id", "title", "author", "edition", "page"],
                    "filter": {"must": [{"key": "book_id", "match": {"value": bid}}]},
                },
            )
            resp.raise_for_status()
            pts = resp.json().get("result", {}).get("points", [])
        if not pts:
            return None
        pl = pts[0].get("payload") or {}
        return {
            "book_id": bid,
            "title": str(pl.get("title") or "Obra sem título").strip(),
            "author": str(pl.get("author") or "Autor não informado").strip(),
            "edition": str(pl.get("edition") or (local_rec.get("edition") if local_rec else "") or "").strip(),
            "status": "AVAILABLE",
            "available": True,
        }

    def consultar_trechos_livro(
        self,
        book_id: str,
        query: str,
        *,
        limite: int = 5,
        incluir_adjacentes: bool = True,
    ) -> list[dict[str, Any]]:
        """Busca dirigida por ID na obra indicada, retornando trechos com localização e contexto."""
        if not (book_id and self.qdrant_url and self.qdrant_key and self.qdrant_collection):
            return []

        all_chunks: list[dict[str, Any]] = []
        offset = None
        with self._qdrant_client() as client:
            # 1. Se possível, usa busca vetorial filtrada por book_id
            vec = self._gerar_embedding_768(query)
            scored_ids: dict[int, float] = {}
            if vec is not None:
                try:
                    q_resp = client.post(
                        f"{self.qdrant_url}/collections/{self.qdrant_collection}/points/query",
                        json={
                            "query": vec,
                            "limit": max(limite * 2, 10),
                            "with_payload": True,
                            "filter": {"must": [{"key": "book_id", "match": {"value": book_id}}]},
                        },
                    )
                    if q_resp.status_code == 200:
                        for pt in q_resp.json().get("result", {}).get("points", []):
                            pl = pt.get("payload") or {}
                            cidx = pl.get("chunk_index")
                            if cidx is not None:
                                scored_ids[int(cidx)] = float(pt.get("score") or 0.0)
                except Exception as exc:
                    logger.warning("Busca vetorial por book_id falhou, usando fallback lexical: %s", exc)

            # 2. Carrega os trechos do livro para ranking lexical e/ou contexto adjacente
            while True:
                body: dict[str, Any] = {
                    "limit": 500,
                    "with_vector": False,
                    "with_payload": True,
                    "filter": {"must": [{"key": "book_id", "match": {"value": book_id}}]},
                }
                if offset is not None:
                    body["offset"] = offset
                resp = client.post(
                    f"{self.qdrant_url}/collections/{self.qdrant_collection}/points/scroll",
                    json=body,
                )
                resp.raise_for_status()
                result = resp.json().get("result", {})
                pts = result.get("points", [])
                for pt in pts:
                    pl = pt.get("payload") or {}
                    all_chunks.append(pl)
                offset = result.get("next_page_offset")
                if offset is None or not pts:
                    break

        if not all_chunks:
            return []

        by_index: dict[int, dict[str, Any]] = {}
        for pl in all_chunks:
            try:
                by_index[int(pl.get("chunk_index", 0))] = pl
            except (TypeError, ValueError):
                continue

        tokens = [t for t in re.findall(r"[a-zA-Z0-9À-ÿ]{3,}", (query or "").lower())]
        ranked: list[tuple[float, dict[str, Any]]] = []
        for pl in all_chunks:
            cidx = int(pl.get("chunk_index", 0))
            txt_lower = str(pl.get("content") or "").lower()
            lex_hits = sum(1 for tok in tokens if tok in txt_lower)
            vec_score = scored_ids.get(cidx, 0.0)
            score = vec_score * 10.0 + lex_hits
            ranked.append((score, pl))

        ranked.sort(key=lambda item: (-item[0], int(item[1].get("chunk_index", 0))))
        selecionados = [pl for score, pl in ranked[:limite] if score > 0]
        if not selecionados:
            selecionados = [pl for _, pl in ranked[: min(2, limite)]]

        evidencias: list[dict[str, Any]] = []
        for pl in selecionados:
            cidx = int(pl.get("chunk_index", 0))
            adj_parts: list[str] = []
            if incluir_adjacentes:
                for adj_idx in (cidx - 1, cidx + 1):
                    adj = by_index.get(adj_idx)
                    if adj and adj.get("content"):
                        adj_parts.append(str(adj["content"])[:400])
            evidencias.append({
                "evidence_id": f"LIVRO-{book_id[:8]}-C{cidx}",
                "book_id": book_id,
                "title": str(pl.get("title") or "").strip(),
                "author": str(pl.get("author") or "").strip(),
                "edition": str(pl.get("edition") or "").strip(),
                "chunk_index": cidx,
                "page": pl.get("page"),
                "printed_page": pl.get("printed_page"),
                "content": str(pl.get("content") or "").strip(),
                "adjacent_context": "\n...\n".join(adj_parts),
            })
        return evidencias

    def buscar_acervo_tematico(
        self,
        tema: str,
        *,
        limite: int = 5,
        exclude_book_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Busca temática geral no acervo de livros (vetorial com fallback lexical se embedding falhar)."""
        if not (self.qdrant_url and self.qdrant_key and self.qdrant_collection):
            return []
        vec = self._gerar_embedding_768(tema)
        try:
            with self._qdrant_client() as client:
                if vec is not None:
                    resp = client.post(
                        f"{self.qdrant_url}/collections/{self.qdrant_collection}/points/query",
                        json={"query": vec, "limit": limite + 3, "with_payload": True},
                    )
                    if resp.status_code == 200:
                        results = []
                        for pt in resp.json().get("result", {}).get("points", []):
                            pl = pt.get("payload") or {}
                            bid = str(pl.get("book_id") or "")
                            if exclude_book_id and bid == exclude_book_id:
                                continue
                            results.append({
                                "book_id": bid,
                                "title": str(pl.get("title") or "").strip(),
                                "author": str(pl.get("author") or "").strip(),
                                "edition": str(pl.get("edition") or "").strip(),
                                "chunk_index": pl.get("chunk_index"),
                                "page": pl.get("page"),
                                "content": str(pl.get("content") or "").strip()[:600],
                            })
                            if len(results) >= limite:
                                break
                        if results:
                            return results

                # Fallback lexical via scroll paginado quando o embedding falha (ex.: HTTP 429) ou não retorna itens
                stopwords = {"sobre", "para", "como", "mais", "entre", "diante", "contra", "pela", "pelo", "with", "from", "that", "this"}
                tokens = [
                    t for t in dict.fromkeys(re.findall(r"[a-zA-Z0-9À-ÿ]{4,}", (tema or "").lower()))
                    if t not in stopwords
                ]
                if not tokens:
                    return []
                ranked: list[tuple[int, dict[str, Any]]] = []
                offset = None
                for _ in range(10):  # limite de segurança: até 5.000 trechos
                    body_scroll: dict[str, Any] = {"limit": 500, "with_vector": False, "with_payload": True}
                    if offset is not None:
                        body_scroll["offset"] = offset
                    scroll_resp = client.post(
                        f"{self.qdrant_url}/collections/{self.qdrant_collection}/points/scroll",
                        json=body_scroll,
                    )
                    if scroll_resp.status_code != 200:
                        break
                    result_scroll = scroll_resp.json().get("result") or {}
                    pts = result_scroll.get("points") or []
                    for pt in pts:
                        pl = pt.get("payload") or {}
                        bid = str(pl.get("book_id") or "")
                        if exclude_book_id and bid == exclude_book_id:
                            continue
                        hay = f"{pl.get('title') or ''} {pl.get('author') or ''} {pl.get('content') or ''}".lower()
                        hits = sum(1 for tok in tokens if tok in hay)
                        if hits > 0:
                            ranked.append((hits, pl))
                    offset = result_scroll.get("next_page_offset")
                    if offset is None or not pts:
                        break
                ranked.sort(key=lambda item: (-item[0], str(item[1].get("title") or "")))
                return [
                    {
                        "book_id": str(pl.get("book_id") or ""),
                        "title": str(pl.get("title") or "").strip(),
                        "author": str(pl.get("author") or "").strip(),
                        "edition": str(pl.get("edition") or "").strip(),
                        "chunk_index": pl.get("chunk_index"),
                        "page": pl.get("page"),
                        "content": str(pl.get("content") or "").strip()[:600],
                    }
                    for _, pl in ranked[:limite]
                ]
        except Exception as exc:
            logger.warning("Busca temática geral no acervo de livros falhou: %s", exc)
            return []

    def preparar_upload_pdf(
        self,
        *,
        content: bytes,
        filename: str,
        title: str,
        author: str,
        edition: str = "",
        upload_token: str | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
        """Valida autorização, tamanho, PDF, extrai páginas e deduplica por SHA-256."""
        if config.books_upload_token and upload_token != config.books_upload_token:
            raise PermissionError("Token de autorização inválido para cadastro de livros.")
        if not content:
            raise PdfExtractionError("O arquivo enviado está vazio.", code="empty_file")
        if len(content) > MAX_PDF_BYTES:
            raise PdfExtractionError(
                "O arquivo PDF excede o limite máximo de 50 MB.",
                code="file_too_large",
                action="Reduza o tamanho do PDF ou envie uma versão compactada.",
            )

        sha256 = hashlib.sha256(content).hexdigest()
        existing = self.repo.get_by_sha256(sha256)
        if existing:
            return existing, [], False

        importer = AcademicPaperImporter()
        paginas = importer.extrair_paginas_pdf(content)
        clean_title = title.strip() or Path(filename or "Livro").stem
        clean_author = author.strip() or "Autor não informado"
        clean_edition = edition.strip()
        book_id = str(uuid.uuid4())
        safe_name = _sanitizar_nome_pdf(filename)

        record, created = self.repo.create_or_get_by_sha256(
            book_id=book_id,
            sha256=sha256,
            title=clean_title,
            author=clean_author,
            edition=clean_edition,
            filename=safe_name,
            size_bytes=len(content),
            pages_total=len(paginas),
        )
        return record, (paginas if created else []), created

    def processar_ingestao_livro(
        self,
        *,
        book_id: str,
        content: bytes,
        paginas: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Executa armazenamento, registro no Supabase, embeddings 768d, Qdrant e verificação."""
        rec = self.repo.get_by_id(book_id)
        if not rec:
            raise RuntimeError(f"Registro de livro não encontrado: {book_id}")
        if rec["status"] == "AVAILABLE":
            return rec

        try:
            if not (self.supabase_url and self.supabase_write_key):
                raise RuntimeError("Credencial de escrita de livros não configurada no servidor.")
            if not (self.qdrant_url and self.qdrant_key and self.qdrant_collection):
                raise RuntimeError("Credenciais do Qdrant para livros não configuradas.")

            chunks = _gerar_chunks_com_paginas(paginas)
            if not chunks:
                raise PdfExtractionError(
                    "Nenhum trecho textual pôde ser segmentado do PDF.",
                    code="no_chunks",
                )
            self.repo.update_status(book_id, "STORING", chunks_total=len(chunks), error="", action_hint="")

            storage_path = rec.get("storage_path") or f"{book_id}/{rec['filename']}"
            if not rec.get("storage_path"):
                with self._supabase_write_client() as sb:
                    obj_url = f"{self.supabase_url}/storage/v1/object/{self.supabase_bucket}/{storage_path}"
                    up_resp = sb.post(
                        obj_url,
                        content=content,
                        headers={"Content-Type": "application/pdf", "x-upsert": "true"},
                    )
                    if up_resp.status_code >= 400:
                        raise RuntimeError(f"Falha ao armazenar PDF no Storage ({up_resp.status_code}): {up_resp.text[:200]}")
                self.repo.update_status(book_id, "INDEXING", storage_path=storage_path)
            else:
                self.repo.update_status(book_id, "INDEXING")

            # Garante coleção 768d no destino configurado (útil em bucket/coleção isolada de teste)
            with self._qdrant_client() as qd:
                col_resp = qd.get(f"{self.qdrant_url}/collections/{self.qdrant_collection}")
                if col_resp.status_code == 404:
                    qd.put(
                        f"{self.qdrant_url}/collections/{self.qdrant_collection}",
                        json={"vectors": {"size": 768, "distance": "Cosine"}},
                    ).raise_for_status()

            title_full = rec["title"]
            if rec.get("edition") and rec["edition"].lower() not in title_full.lower():
                title_full = f"{title_full} ({rec['edition']})"

            supabase_rows = []
            qdrant_points = []
            for ch in chunks:
                pt_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{book_id}:{ch['chunk_index']}"))
                vec = self._gerar_embedding_768(ch["content"])
                if vec is None:
                    raise RuntimeError("Não foi possível gerar embedding de 768 dimensões via Gemini.")
                supabase_rows.append({
                    "id": pt_id,
                    "book_id": book_id,
                    "title": title_full,
                    "author": rec["author"],
                    "content": ch["content"],
                    "chunk_index": ch["chunk_index"],
                })
                qdrant_points.append({
                    "id": pt_id,
                    "vector": vec,
                    "payload": {
                        "book_id": book_id,
                        "title": title_full,
                        "author": rec["author"],
                        "edition": rec.get("edition") or "",
                        "chunk_index": ch["chunk_index"],
                        "content": ch["content"],
                        "page": ch["page"],
                        "printed_page": ch["printed_page"],
                    },
                })

            with self._supabase_write_client() as sb:
                tbl_url = f"{self.supabase_url}/rest/v1/{self.supabase_table}"
                for i in range(0, len(supabase_rows), 50):
                    batch = supabase_rows[i : i + 50]
                    r_tbl = sb.post(
                        tbl_url,
                        json=batch,
                        headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
                    )
                    if r_tbl.status_code >= 400:
                        raise RuntimeError(f"Falha ao registrar trechos no Supabase ({r_tbl.status_code}): {r_tbl.text[:200]}")

            with self._qdrant_client() as qd:
                for i in range(0, len(qdrant_points), 50):
                    batch = qdrant_points[i : i + 50]
                    r_qd = qd.put(
                        f"{self.qdrant_url}/collections/{self.qdrant_collection}/points",
                        json={"points": batch},
                    )
                    if r_qd.status_code >= 400:
                        raise RuntimeError(f"Falha ao indexar trechos no Qdrant ({r_qd.status_code}): {r_qd.text[:200]}")

            self.repo.update_status(book_id, "VERIFYING", chunks_indexed=len(qdrant_points))
            verificado = self.consultar_trechos_livro(book_id, rec["title"], limite=1, incluir_adjacentes=False)
            if not verificado:
                raise RuntimeError("Indexação concluída, mas a verificação de leitura por book_id falhou.")

            return self.repo.update_status(book_id, "AVAILABLE", error="", action_hint="") or rec
        except PdfExtractionError as exc:
            return self.repo.update_status(book_id, "FAILED", error=str(exc), action_hint=exc.action) or rec
        except Exception as exc:
            logger.exception("Falha na ingestão do livro %s", book_id)
            return self.repo.update_status(
                book_id,
                "FAILED",
                error=str(exc),
                action_hint="Verifique as credenciais de escrita e tente reenviar.",
            ) or rec
