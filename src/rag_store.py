import logging
import re
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
import yaml

logger = logging.getLogger(__name__)

class RagStore:
    """Consulta o acervo remoto e guarda capturas de cada pesquisa em disco."""

    def __init__(
        self,
        storage_dir: Path | None = None,
        supabase_url: str | None = None,
        supabase_key: str | None = None,
        supabase_bucket: str | None = None,
        qdrant_url: str | None = None,
        qdrant_key: str | None = None,
        qdrant_collection: str | None = None,
        supabase_transport: httpx.BaseTransport | None = None,
        qdrant_transport: httpx.BaseTransport | None = None,
    ):
        from src.config import config

        self.storage_dir: Path | None = Path(storage_dir) if storage_dir is not None else None
        if self.storage_dir is not None:
            self.storage_dir.mkdir(parents=True, exist_ok=True)

        self.supabase_url = (supabase_url or config.supabase_url or "").rstrip("/")
        self.reader_uid = config.supabase_reader_uid if self.supabase_url == (config.supabase_url or "").rstrip("/") else ""
        self._access_token = ""
        self._expires = 0
        self.supabase_key = supabase_key or config.supabase_service_role_key or ""
        self.supabase_bucket = supabase_bucket or config.supabase_bucket or "corpus-rag"
        self.qdrant_url = (qdrant_url or config.qdrant_url or "").rstrip("/")
        self.qdrant_key = qdrant_key or config.qdrant_api_key or ""
        self.qdrant_collection = qdrant_collection or config.qdrant_collection or "jurisprudencia_rag"
        additional = [] if qdrant_collection else config.qdrant_additional_judicial_collections.split(",")
        self.judicial_collections = tuple(dict.fromkeys(
            [self.qdrant_collection] + [name.strip() for name in additional if name.strip()]))
        self.book_collection = "" if qdrant_collection else config.qdrant_book_collection.strip()
        if self.book_collection in self.judicial_collections:
            raise ValueError("A coleção de livros precisa ser distinta das coleções judiciais.")

        self._supabase_transport = supabase_transport
        self._qdrant_transport = qdrant_transport
        self._work_dir = self.storage_dir or config.corpus_dir / "trabalhos" / uuid.uuid4().hex
        self._local_fallback_dir: Path = self.storage_dir if self.storage_dir is not None else config.corpus_dir

    def _iter_local_markdown_files(self) -> list[Path]:
        """Lista arquivos Markdown locais no diretório de trabalho ou fallback (corpus/)."""
        if not self._local_fallback_dir.exists():
            return []
        arquivos = list(self._local_fallback_dir.glob("*.md"))
        if self.storage_dir is None:
            trabalhos_dir = self._local_fallback_dir / "trabalhos"
            if trabalhos_dir.exists():
                vistos = {p.name for p in arquivos}
                for p in trabalhos_dir.glob("*/*.md"):
                    if p.name not in vistos:
                        arquivos.append(p)
                        vistos.add(p.name)
        return arquivos

    @property
    def _is_remote_mode(self) -> bool:
        return self.storage_dir is None

    def _validar_credenciais_supabase(self) -> None:
        if not (self.supabase_url and self.supabase_key):
            raise RuntimeError(
                "Credenciais do Supabase ausentes: configure SUPABASE_URL e SUPABASE_READ_KEY."
            )

    def _supabase_client(self) -> httpx.Client:
        headers = {"apikey": self.supabase_key}
        if self.reader_uid:
            from src.config import config
            if not (self.supabase_url.startswith("https://") and self.supabase_key.startswith("sb_publishable_")
                    and config.supabase_reader_email and config.supabase_reader_password):
                raise RuntimeError("Configure HTTPS, a chave publicável e as credenciais da conta leitora.")
            if time.monotonic() >= self._expires:
                with httpx.Client(timeout=15, transport=self._supabase_transport) as auth:
                    res = auth.post(self.supabase_url + "/auth/v1/token", params={"grant_type":"password"},
                                    headers=headers, json={"email":config.supabase_reader_email,
                                                           "password":config.supabase_reader_password})
                res.raise_for_status()
                session = res.json()
                if session.get("user", {}).get("id") != self.reader_uid or not session.get("access_token"):
                    raise RuntimeError("O login não corresponde à conta leitora configurada.")
                self._access_token = session["access_token"]
                self._expires = time.monotonic() + max(0, int(session.get("expires_in", 0)) - 60)
            headers["Authorization"] = f"Bearer {self._access_token}"
        elif not self.supabase_key.startswith(("sb_publishable_", "sb_secret_")):
            headers["Authorization"] = f"Bearer {self.supabase_key}"
        return httpx.Client(headers=headers, timeout=15.0, transport=self._supabase_transport)

    def _qdrant_client(self) -> httpx.Client:
        headers = {
            "api-key": self.qdrant_key,
            "Content-Type": "application/json",
        }
        return httpx.Client(headers=headers, timeout=15.0, transport=self._qdrant_transport)

    def resumo_colecoes(self):
        """Contagem de pontos do Qdrant sem carregar textos ou vetores."""
        collections = {name: "Jurisprudência" for name in self.judicial_collections}
        if self.book_collection:
            collections[self.book_collection] = "Livros"
        rows = []
        with self._qdrant_client() as client:
            for name, kind in collections.items():
                count = None
                if self.qdrant_url and self.qdrant_key:
                    try:
                        response = client.get(f"{self.qdrant_url}/collections/{name}")
                        response.raise_for_status()
                        count = response.json()["result"]["points_count"]
                    except (httpx.HTTPError, ValueError, KeyError, TypeError):
                        logger.warning("Contagem indisponível para a coleção %s.", name)
                rows.append({"name": name, "type": kind, "points": count})
        return rows

    @staticmethod
    def _sanitizar_nome_arquivo(doc_id: str) -> str:
        raw_name = Path(doc_id).name
        if raw_name.lower().endswith(".md"):
            raw_name = raw_name[:-3]
        safe_name = re.sub(r"[^a-zA-Z0-9_\-]", "_", raw_name).strip("._")
        return f"{safe_name or 'documento'}.md"

    def salvar_documento(
        self,
        doc_id: str,
        metadata: dict[str, Any],
        content_markdown: str,
    ) -> Path | str:
        """Guarda o material desta pesquisa em disco, separado do acervo de consulta."""
        from src.utils.atomic_artifacts import substituir_artefato_atomico

        self._work_dir.mkdir(parents=True, exist_ok=True)
        path = self._work_dir / self._sanitizar_nome_arquivo(doc_id)
        header = yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False).strip()
        body = f"---\n{header}\n---\n\n{content_markdown.strip()}\n"
        substituir_artefato_atomico(path, lambda tmp: tmp.write_text(body, encoding="utf-8"))
        return path

    def carregar_documento(self, file_path_or_id: str | Path) -> tuple[dict[str, Any], str]:
        """Lê arquivo Markdown (remoto no Supabase ou local em teste) e extrai YAML + corpo."""
        if not self._is_remote_mode and self.storage_dir is not None:
            path = Path(file_path_or_id)
            if not path.is_file():
                candidate = self.storage_dir / (
                    str(file_path_or_id) if str(file_path_or_id).endswith(".md") else f"{file_path_or_id}.md"
                )
                if candidate.is_file():
                    path = candidate
                else:
                    raise FileNotFoundError(f"Documento não encontrado: {file_path_or_id}")
            return self.extrair_frontmatter_e_conteudo(path.read_text(encoding="utf-8"))

        self._validar_credenciais_supabase()
        file_name = str(file_path_or_id)
        if self.reader_uid:
            if not re.fullmatch(r"stj/[0-9]{4}/[\w.-]+\.md", file_name):
                raise ValueError("Informe o caminho stj/ano/arquivo.md.")
        else:
            file_name = self._sanitizar_nome_arquivo(file_name)
        obj_url = f"{self.supabase_url}/storage/v1/object/authenticated/{self.supabase_bucket}/{file_name}"
        with self._supabase_client() as sb:
            resp = sb.get(obj_url)
            if resp.status_code == 404:
                raise FileNotFoundError(f"Documento não encontrado no Supabase: {file_name}")
            if resp.status_code >= 400:
                raise RuntimeError(f"Erro ao ler Supabase ({resp.status_code}): {resp.text}")
            return self.extrair_frontmatter_e_conteudo(resp.text)

    @staticmethod
    def extrair_frontmatter_e_conteudo(text: str) -> tuple[dict[str, Any], str]:
        """Separa metadados YAML e conteúdo Markdown de uma string."""
        pattern = r"^---\s*\n(.*?)\n---\s*\n(.*)$"
        match = re.match(pattern, text, re.DOTALL)
        if match:
            yaml_raw = match.group(1)
            body = match.group(2)
            try:
                metadata = yaml.safe_load(yaml_raw) or {}
            except Exception as exc:
                logger.warning("Falha ao fazer parse do YAML frontmatter: %s", exc)
                metadata = {}
            return metadata, body.strip()
        return {}, text.strip()

    def listar_documentos(self) -> list[dict[str, Any]]:
        """Lista todos os documentos indexados no acervo (Supabase ou storage_dir de teste)."""
        if not self._is_remote_mode and self.storage_dir is not None:
            documentos = []
            for file in self.storage_dir.glob("*.md"):
                meta, body = self.carregar_documento(file)
                documentos.append({
                    "file_name": file.name,
                    "file_path": str(file),
                    "metadata": meta,
                    "preview": body[:200],
                })
            return documentos

        if not (self.supabase_url and self.supabase_key):
            logger.info("[RAG FALLBACK] Credenciais Supabase ausentes. Usando banco local em %s.", self._local_fallback_dir)
            return self._listar_documentos_locais()

        try:
            list_url = f"{self.supabase_url}/storage/v1/object/list/{self.supabase_bucket}"
            with self._supabase_client() as sb:
                prefix = "stj" if self.reader_uid else ""
                resp = sb.post(list_url, json={"prefix": prefix, "limit": 200})
                if resp.status_code >= 400:
                    logger.warning("Falha ao listar Supabase Storage (%s): %s. Ativando fallback local.", resp.status_code, resp.text)
                    return self._listar_documentos_locais()
                items = resp.json() if isinstance(resp.json(), list) else []
                if self.reader_uid:
                    years = [i["name"] for i in items if re.fullmatch(r"[0-9]{4}", i.get("name", ""))]
                    items = []
                    for year in sorted(years, reverse=True):
                        page = sb.post(list_url, json={"prefix": f"stj/{year}", "limit": 200-len(items)})
                        page.raise_for_status()
                        items.extend({"name": f"stj/{year}/{i['name']}"} for i in page.json()
                                     if re.fullmatch(r"[\w.-]+\.md", i.get("name", "")))
                        if len(items) >= 200:
                            break
        except Exception as exc:
            logger.warning("[RAG FALLBACK] Falha ao listar Supabase (%s). Ativando fallback local.", exc)
            return self._listar_documentos_locais()

        documentos = []
        for item in items:
            name = item.get("name", "")
            if not name.endswith(".md"):
                continue
            try:
                meta, body = self.carregar_documento(name)
                documentos.append({
                    "file_name": name,
                    "file_path": f"supabase://{self.supabase_bucket}/{name}",
                    "metadata": meta,
                    "preview": body[:200],
                })
            except Exception as exc:
                logger.warning("Falha ao carregar %s do Supabase: %s", name, exc)
        return self._listar_documentos_locais() if not documentos else documentos

    def _listar_documentos_locais(self) -> list[dict[str, Any]]:
        """Lista documentos Markdown do banco local de fallback."""
        documentos = []
        for file in self._iter_local_markdown_files():
            try:
                meta, body = self.extrair_frontmatter_e_conteudo(file.read_text(encoding="utf-8"))
                documentos.append({
                    "file_name": file.name,
                    "file_path": str(file),
                    "metadata": meta,
                    "preview": body[:200],
                })
            except Exception as exc:
                logger.debug("Ignorando arquivo local ilegível %s: %s", file, exc)
        return documentos

    def verificar_citacao_no_corpus(self, identificador_ou_termo: str) -> bool:
        """Verifica se um número de processo, tema ou termo chave consta no acervo RAG."""
        termo_limpo = identificador_ou_termo.strip().lower()
        if not termo_limpo:
            return False

        if not self._is_remote_mode and self.storage_dir is not None:
            for file in self.storage_dir.glob("*.md"):
                conteudo = file.read_text(encoding="utf-8").lower()
                if termo_limpo in conteudo:
                    return True
            return False

        if not (self.qdrant_url and self.qdrant_key):
            return any(termo_limpo in f.read_text(encoding="utf-8").lower() for f in self._iter_local_markdown_files())
        with self._qdrant_client() as client:
            for name in (*self.judicial_collections, self.book_collection):
                if not name:
                    continue
                fields = ["title", "author", "content"] if name == self.book_collection else ["content_text", "metadata"]
                for payload in self._payloads(client, name, {"limit": 200, "with_payload": fields}, paginate=False):
                    if any(termo_limpo in str(payload.get(field, "")).lower() for field in fields):
                        return True
        return False

    def _payloads(self, client, collection, query, *, paginate):
        query = {**query, "with_vector": False}
        url = f"{self.qdrant_url}/collections/{collection}/points/scroll"
        try:
            while True:
                response = client.post(url, json=query)
                response.raise_for_status()
                result = response.json()["result"]
                for point in result["points"]:
                    yield point.get("payload") or {}
                offset = result.get("next_page_offset")
                if not paginate or offset is None or offset == query.get("offset"):
                    return
                query["offset"] = offset
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 400 and "Index required" in exc.response.text:
                logger.debug("Coleção %s sem índice para o filtro solicitado; ignorando fallback.", collection)
            else:
                logger.warning("Consulta indisponível na coleção %s.", collection)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            logger.warning("Consulta indisponível na coleção %s.", collection)

    def identidades_no_acervo(self, keys):
        """Confere identidades na tabela do acervo pela sessão autenticada."""
        if self.storage_dir is not None or not self.reader_uid or not keys:
            return set()
        found = set()
        try:
            with self._supabase_client() as client:
                for court, kind, number, uf in keys:
                    formats = [number] if not uf else [f"{number} / {uf}", f"{number}/{uf}"]
                    response = client.get(self.supabase_url + "/rest/v1/jurisprudence", params={
                        "select": "source,process_class,process_number", "source": "eq." + court,
                        "process_class": "ilike." + kind, "limit": 1,
                        "process_number": "in.(" + ",".join(f'"{n}"' for n in formats) + ")"})
                    response.raise_for_status()
                    for row in response.json():
                        if (row.get("source") == court and str(row.get("process_class")).upper() == kind
                                and row.get("process_number") in formats):
                            found.add((court, kind, number, uf))
        except (httpx.HTTPError, ValueError, RuntimeError):
            logger.warning("Consulta autenticada à tabela jurisprudence indisponível.")
        return found

    def metadados_judiciais(self, tribunais):
        """Lê somente identidades de decisões, sem baixar os manuscritos do bucket."""
        if not tribunais:
            return
        if self.storage_dir is not None:
            for doc in self.listar_documentos():
                yield doc["metadata"]
            return
        if not self.qdrant_url or not self.qdrant_key:
            for file in self._iter_local_markdown_files():
                try:
                    meta, _ = self.extrair_frontmatter_e_conteudo(file.read_text(encoding="utf-8"))
                    if meta:
                        yield meta
                except Exception:
                    continue
            return
        query = {"limit": 200, "with_vector": False, "with_payload": ["metadata"],
                 "filter": {"must": [{"key": "metadata.tribunal", "match": {"any": sorted(tribunais)}}]}}
        with self._qdrant_client() as client:
            for name in self.judicial_collections:
                for payload in self._payloads(client, name, query, paginate=True):
                    if isinstance(payload.get("metadata"), dict):
                        yield payload["metadata"]

    def buscar_jurisprudencia_semantica(
        self,
        tema: str,
        *,
        limit: int = 5,
        source_filter: list[str] | None = None,
        embedding: list[float] | None = None,
    ) -> list[dict[str, Any]]:
        """Busca vetorial no Qdrant (768d) cruzando os IDs com a tabela jurisprudence no Supabase."""
        if self.storage_dir is not None or not (self.qdrant_url and self.qdrant_key and self.supabase_url):
            return []
        vec = embedding
        if vec is None:
            from src.books_catalog import BooksCatalogService

            vec = BooksCatalogService()._gerar_embedding_768(tema)
        if not vec:
            return []

        query: dict[str, Any] = {"vector": vec, "limit": limit, "with_payload": True}
        if source_filter:
            query["filter"] = {"must": [{"key": "source", "match": {"any": source_filter}}]}

        scores_por_id: dict[int, float] = {}
        try:
            with self._qdrant_client() as qc:
                for col in self.judicial_collections:
                    resp = qc.post(f"{self.qdrant_url}/collections/{col}/points/search", json=query)
                    if not resp.is_success:
                        continue
                    for hit in resp.json().get("result", []):
                        pid = hit.get("id")
                        if isinstance(pid, int):
                            score = float(hit.get("score") or 0.0)
                            if pid not in scores_por_id or score > scores_por_id[pid]:
                                scores_por_id[pid] = score
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return []

        if not scores_por_id:
            return []

        top_ids = sorted(scores_por_id, key=lambda pid: scores_por_id[pid], reverse=True)[:limit]
        ids_csv = ",".join(str(pid) for pid in top_ids)
        try:
            with self._supabase_client() as sc:
                res = sc.get(
                    f"{self.supabase_url}/rest/v1/jurisprudence",
                    params={
                        "id": f"in.({ids_csv})",
                        "select": (
                            "id,source,process_class,process_number,rapporteur,"
                            "judgment_date,legal_thesis,content,understanding_summary,document_url"
                        ),
                    },
                )
                res.raise_for_status()
                por_id = {row["id"]: row for row in res.json() if isinstance(row, dict) and "id" in row}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return []

        resultados: list[dict[str, Any]] = []
        for pid in top_ids:
            row = por_id.get(pid)
            if row:
                resultados.append({**row, "score": scores_por_id[pid]})
        return resultados

    def buscar_jurisprudencia_semantica_schemas(
        self,
        tema: str,
        *,
        limit: int = 5,
        source_filter: list[str] | None = None,
    ) -> list[Any]:
        """Prioriza o Nexus configurado e preserva as alternativas vetorial e local."""
        from src.config import config
        from src.nexus_juris import buscar
        from src.schemas import PrecedenteJudicialSchema

        if not isinstance(tema, str) or not tema.strip() or type(limit) is not int or limit < 1:
            return []
        if self._is_remote_mode and config.nexus_juris_env:
            casos = buscar(config.nexus_juris_env, tema, limit, source_filter)
            if casos:
                return casos

        precedentes: list[PrecedenteJudicialSchema] = []
        for row in self.buscar_jurisprudencia_semantica(tema, limit=limit, source_filter=source_filter):
            numero = str(row.get("process_number") or "").strip()
            if not numero:
                continue
            classe = str(row.get("process_class") or "").strip()
            tribunal = str(row.get("source") or "STJ").strip()
            ementa = str(
                row.get("legal_thesis") or row.get("understanding_summary") or row.get("content") or ""
            ).strip()[:1200]
            precedentes.append(
                PrecedenteJudicialSchema(
                    origem="oficial",
                    tribunal=tribunal,
                    processo=f"{classe} {numero}".strip(),
                    relator=str(row.get("rapporteur") or "").strip(),
                    data_julgamento=str(row.get("judgment_date") or "").strip(),
                    ementa=ementa,
                )
            )

        if not precedentes:
            precedentes = self._buscar_jurisprudencia_local(tema, limit=limit, source_filter=source_filter)
        return precedentes

    def _buscar_jurisprudencia_local(
        self,
        tema: str,
        *,
        limit: int = 5,
        source_filter: list[str] | None = None,
    ) -> list[Any]:
        """Fallback automático para o banco local em Markdown (corpus/) quando Qdrant/Supabase/MCP falharem."""
        from src.evidence import recovered_cases
        from src.schemas import PrecedenteJudicialSchema

        arquivos = self._iter_local_markdown_files()
        if not arquivos:
            return []

        logger.info("[RAG FALLBACK] Acionando banco local em %s (%d arquivos).", self._local_fallback_dir, len(arquivos))
        termos = [t for t in re.findall(r"[a-zA-ZÀ-ÿ0-9]{4,}", tema.lower()) if t not in {"para", "sobre", "como", "entre"}]
        allowed_courts = {s.upper() for s in source_filter} if source_filter else None

        candidatos: list[tuple[int, PrecedenteJudicialSchema]] = []
        vistos = set()

        for file in arquivos:
            try:
                raw_text = file.read_text(encoding="utf-8")
                meta, body = self.extrair_frontmatter_e_conteudo(raw_text)
            except Exception:
                continue

            if meta.get("tipo") == "doutrina_web" or file.name.startswith("web-doutrina"):
                continue

            texto_busca = f"{file.stem} {meta} {body}".lower()
            score = sum(1 for t in termos if t in texto_busca) if termos else 1

            processo_meta = str(meta.get("processo") or "").strip()
            tribunal_meta = str(meta.get("tribunal") or "").strip().upper()
            if processo_meta and tribunal_meta:
                if allowed_courts and tribunal_meta not in allowed_courts:
                    continue
                chave = (tribunal_meta, processo_meta)
                if meta.get("origem") == "nexus":
                    if chave in vistos or not score or not meta.get("nexus_id") or not meta.get("nexus_campo"):
                        continue
                    try:
                        prec = PrecedenteJudicialSchema(
                            origem="nexus", tribunal=tribunal_meta, processo=processo_meta,
                            nexus_id=meta["nexus_id"], nexus_campo=meta["nexus_campo"],
                            relator=meta.get("relator"), data_julgamento=meta.get("data_julgamento"),
                            ementa=body[:1200],
                        )
                    except ValueError:
                        continue
                    vistos.add(chave)
                    candidatos.append((score + 2, prec))
                    continue
                if chave not in vistos:
                    vistos.add(chave)
                    candidatos.append((
                        score + (2 if meta.get("tipo") == "acordao_precedente" else 0),
                        PrecedenteJudicialSchema(
                            origem="oficial",
                            tribunal=tribunal_meta,
                            processo=processo_meta,
                            relator=str(meta.get("relator") or ""),
                            data_julgamento=str(meta.get("data_julgamento") or ""),
                            ementa=body[:1200],
                            link_oficial=meta.get("link_oficial"),
                        ),
                    ))
                continue

            for prec in recovered_cases(body):
                if allowed_courts and prec.tribunal.upper() not in allowed_courts:
                    continue
                chave = (prec.tribunal.upper(), prec.processo)
                if chave not in vistos:
                    vistos.add(chave)
                    candidatos.append((score, prec))

        candidatos.sort(key=lambda item: item[0], reverse=True)
        return [prec for _, prec in candidatos[:limit]]
