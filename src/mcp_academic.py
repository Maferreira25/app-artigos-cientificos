import json
import re
from typing import Any

import httpx

from src.config import config
from src.schemas import ArtigoCientificoPesquisadoSchema
from src.web_researcher import AcademicWebResearcher


class AcademicDiscoveryMcpClient:
    """
    Cliente MCP especializado em Acervos Acadêmicos Globais (OpenAlex, Semantic Scholar, Crossref e Zotero).
    Alocado especificamente para os Gates 2 (Revisão Bibliográfica PRISMA) e 5 (Auditoria de Citações e DOIs).
    """

    def __init__(
        self,
        mcp_url: str | None = None,
        bearer_token: str | None = None,
        timeout: float = 12.0,
        transport: httpx.AsyncBaseTransport | None = None
    ):
        self.mcp_url = mcp_url or config.mcp_academic_url
        self.bearer_token = bearer_token or config.mcp_bearer_token
        self.timeout = timeout
        self.transport = transport
        self.endpoint = (self.mcp_url.rstrip("/") + "/mcp") if self.mcp_url else None
        self.web_researcher = AcademicWebResearcher(timeout=timeout)
        self.headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "Academic-MCP-Client/1.0"
        }
        if self.bearer_token:
            self.headers["Authorization"] = f"Bearer {self.bearer_token}"

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        """Executa ferramenta no servidor MCP acadêmico remoto."""
        if not self.endpoint:
            raise RuntimeError("Servidor Academic-MCP remoto não configurado.")

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments}
        }

        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
            resp = await client.post(self.endpoint, json=payload, headers=self.headers)
            resp.raise_for_status()
            data = resp.json()

        if data.get("error"):
            raise RuntimeError(f"Erro Academic-MCP: {data['error'].get('message')}")

        result = data.get("result", {})
        contents = result.get("content", [])
        text_content = "\n".join(c.get("text", "") for c in contents if c.get("type") == "text")
        try:
            return json.loads(text_content)
        except Exception:
            return text_content

    async def buscar_artigos_openalex(self, tema: str, limite: int = 5) -> list[ArtigoCientificoPesquisadoSchema]:
        """Consulta o catálogo OpenAlex (270M+ publicações) via MCP ou via conector REST resiliente."""
        if self.endpoint:
            try:
                raw = await self.call_tool("search_openalex", {"query": tema, "limit": limite})
                if isinstance(raw, list):
                    artigos = []
                    for item in raw:
                        artigos.append(ArtigoCientificoPesquisadoSchema(
                            titulo=item.get("title", "Artigo Acadêmico"),
                            autores=item.get("authors", "Autor Acadêmico"),
                            ano=str(item.get("year", "2023")),
                            periodico_ou_repositorio=item.get("journal", "Revista Qualis A"),
                            doi_ou_url=item.get("doi", ""),
                            resumo_doutrinario=item.get("abstract", ""),
                            fonte_pesquisa="openalex-mcp"
                        ))
                    if artigos:
                        return artigos
            except Exception:
                pass

        # Fallback via conector de pesquisa web acadêmica
        return await self.web_researcher.pesquisar_openalex(tema, limite=limite)

    async def buscar_semantic_scholar(self, tema: str, limite: int = 5) -> list[ArtigoCientificoPesquisadoSchema]:
        """Consulta o grafo de citações e artigos fundamentais no Semantic Scholar."""
        if self.endpoint:
            try:
                raw = await self.call_tool("search_semantic_scholar", {"query": tema, "limit": limite})
                if isinstance(raw, list):
                    artigos = []
                    for item in raw:
                        artigos.append(ArtigoCientificoPesquisadoSchema(
                            titulo=item.get("title", ""),
                            autores=item.get("authors", ""),
                            ano=str(item.get("year", "2024")),
                            periodico_ou_repositorio=item.get("venue", "Periódico Científico"),
                            doi_ou_url=item.get("url", ""),
                            resumo_doutrinario=item.get("abstract", ""),
                            fonte_pesquisa="semantic-scholar-mcp"
                        ))
                    if artigos:
                        return artigos
            except Exception:
                pass

        # Fallback gracioso usando BDJur e repositórios abertos
        return await self.web_researcher.pesquisar_bdjur_stj(tema, limite=limite)

    async def validar_doi_crossref(self, doi: str) -> dict[str, Any]:
        """Valida a autenticidade de um DOI e recupera seus metadados editoriais oficiais (Crossref)."""
        doi_clean = doi.strip() if isinstance(doi, str) else ""
        if "doi.org/" in doi_clean:
            doi_clean = doi_clean.split("doi.org/")[-1].strip()
        if not doi_clean:
            return {"valido": False, "doi": "", "fonte": "crossref-indisponivel"}

        if self.endpoint:
            try:
                res = await self.call_tool("query_crossref_doi", {"doi": doi_clean})
                if isinstance(res, dict):
                    return res
            except Exception:
                pass

        referencia = await self.referencia_crossref(doi_clean)
        return {
            "valido": referencia is not None,
            "doi": doi_clean,
            "titulo": referencia.titulo if referencia else "",
            "periodico": referencia.periodico_ou_repositorio if referencia else "",
            "autores": referencia.autores if referencia else "",
            "fonte": "crossref-official" if referencia else "crossref-indisponivel",
        }

    async def referencia_crossref(self, doi: str) -> ArtigoCientificoPesquisadoSchema | None:
        """Confirma a identidade da obra. Metadados não comprovam resultados do estudo."""
        if (not isinstance(doi, str) or not re.fullmatch(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]{1,240}", doi)
                or any(p in ("", ".", "..") for p in doi.split("/"))):
            return None
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                resp = await client.get(f"https://api.crossref.org/works/{doi}")
                resp.raise_for_status()
                msg = resp.json()["message"]
            if msg["DOI"].casefold() != doi.casefold():
                return None
            if not all(isinstance(msg[k], list) for k in ("title", "container-title", "author")):
                return None
            titulo = msg["title"][0].strip()
            revista = msg["container-title"][0].strip()
            ano = str(msg["published"]["date-parts"][0][0])
            autores = []
            for a in msg["author"]:
                familia = a["family"].strip()
                if not familia:
                    return None
                autores.append(f"{familia}, {a.get('given') or ''}".rstrip(", "))
            if not (titulo and revista and autores and re.fullmatch(r"(?:19|20)\d{2}", ano)):
                return None
            return ArtigoCientificoPesquisadoSchema(
                titulo=titulo, autores="; ".join(autores), ano=ano, periodico_ou_repositorio=revista,
                doi_ou_url=f"https://doi.org/{doi}", fonte_pesquisa="crossref", verificada=True,
            )
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            return None

    async def consultar_zotero_local(self, termo: str) -> list[dict[str, Any]]:
        """Consulta a biblioteca pessoal local do pesquisador via ponte do Zotero (se ativa)."""
        if self.endpoint:
            try:
                res = await self.call_tool("query_zotero", {"search": termo})
                if isinstance(res, list):
                    return res
            except Exception:
                pass

        # Tentar porta padrão da API do Zotero Desktop local (porta 23119) com timeout curto
        try:
            async with httpx.AsyncClient(timeout=1.5, transport=self.transport) as client:
                r = await client.get(f"{config.mcp_zotero_url.rstrip('/')}/api/items", params={"q": termo})
                if r.status_code == 200:
                    data = r.json()
                    if isinstance(data, list):
                        return [{"titulo": d.get("data", {}).get("title"), "ano": d.get("data", {}).get("date")} for d in data[:3]]
        except Exception:
            pass

        return []
