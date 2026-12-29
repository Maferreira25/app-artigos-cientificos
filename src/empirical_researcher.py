"""Conector de dados empíricos quantitativos em fontes oficiais e estudos acadêmicos."""
import asyncio
import logging
import re

import httpx
from bs4 import BeautifulSoup

from src.schemas import DadoEmpiricoSchema

logger = logging.getLogger(__name__)

_PADRAO_NUMERICO = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:%|(?:por cento|milh(?:ão|ões)|mil|casos|mulheres|processos|medidas|reincid[êe]ncia)\b)",
    re.IGNORECASE,
)


class OfficialEmpiricalResearcher:
    """Coleta indicadores quantitativos verificáveis em fontes oficiais (Ipea, CNJ, FBSP, Ministério da Saúde, NBER)."""

    def __init__(
        self,
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.timeout = timeout
        self.transport = transport
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/json,*/*",
        }

    @staticmethod
    def _identificar_fonte(url: str, titulo: str) -> str:
        alvo = f"{url} {titulo}".lower()
        if "ipea.gov" in alvo or "atlas" in alvo:
            return "Ipea / Atlas da Violência"
        if "cnj.jus" in alvo:
            return "Conselho Nacional de Justiça (CNJ)"
        if "forumseguranca" in alvo or "fbsp" in alvo:
            return "Fórum Brasileiro de Segurança Pública (FBSP)"
        if "saude" in alvo or "datasus" in alvo:
            return "Ministério da Saúde"
        if "nber.org" in alvo:
            return "NBER Working Paper"
        return "Fonte Oficial / Estudo Empírico"

    @staticmethod
    def _extrair_ano(texto: str) -> str:
        m = re.search(r"\b(201\d|202\d)\b", texto or "")
        return m.group(1) if m else ""

    async def pesquisar_dados_empiricos(self, tema: str, limite: int = 6) -> list[DadoEmpiricoSchema]:
        """Busca trechos com dados quantitativos reais em bases oficiais e estudos empíricos."""
        if not tema or not tema.strip():
            return []

        termos = " ".join(
            [w for w in re.findall(r"[a-zA-ZÀ-ÿ]{4,}", tema) if w.lower() not in {"sobre", "análise", "analise", "recentes", "alterações", "alteracoes", "inovações", "inovacoes"}][:5]
        )
        queries = [
            f"(site:ipea.gov.br OR site:forumseguranca.org.br OR site:cnj.jus.br) {termos}",
            f"site:gov.br/saude {termos} estatísticas dados",
        ]
        if any(k in tema.lower() for k in ("violência", "violencia", "maria da penha", "mulher", "doméstica", "domestica")):
            queries.append("site:nber.org intimate partner violence protection orders")

        dados: list[DadoEmpiricoSchema] = []
        vistos: set[str] = set()

        async with httpx.AsyncClient(timeout=min(self.timeout, 10.0), transport=self.transport) as client:
            async def _consultar_query(q: str) -> list[DadoEmpiricoSchema]:
                itens: list[DadoEmpiricoSchema] = []
                try:
                    resp = await client.post(
                        "https://html.duckduckgo.com/html/",
                        data={"q": q},
                        headers=self.headers,
                    )
                    if resp.status_code != 200:
                        return itens
                    soup = BeautifulSoup(resp.text, "html.parser")
                    links = soup.select(".result__title a")
                    snippets = soup.select(".result__snippet")
                    for idx, a_tag in enumerate(links[:5]):
                        titulo = a_tag.get_text(" ", strip=True)
                        href = (a_tag.get("href") or "").strip()
                        snip = snippets[idx].get_text(" ", strip=True) if idx < len(snippets) else ""
                        m_num = _PADRAO_NUMERICO.search(snip)
                        if not m_num:
                            continue
                        itens.append(DadoEmpiricoSchema(
                            indicador=titulo[:140],
                            valor=m_num.group(0),
                            fonte_institucional=self._identificar_fonte(href, titulo),
                            ano=self._extrair_ano(f"{titulo} {snip}"),
                            url=href,
                            trecho_literal=snip[:450],
                        ))
                except Exception as exc:
                    logger.debug("Falha ao consultar dados empíricos (%s): %s", q, exc)
                return itens

            lotes = await asyncio.gather(*(_consultar_query(q) for q in queries))
            for lote in lotes:
                for item in lote:
                    chave = f"{item.indicador.lower()[:60]}|{item.valor.lower()}"
                    if chave in vistos:
                        continue
                    vistos.add(chave)
                    dados.append(item)
                    if len(dados) >= limite:
                        return dados

        return dados
