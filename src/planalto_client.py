"""Cliente de busca legislativa automática no Portal da Legislação do Planalto e API oficial LexML."""
import asyncio
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from urllib.parse import unquote

import httpx
from bs4 import BeautifulSoup

from src.schemas import NormaPlanaltoSchema

logger = logging.getLogger(__name__)

_MESES_ABNT = (
    "jan.", "fev.", "mar.", "abr.", "maio", "jun.",
    "jul.", "ago.", "set.", "out.", "nov.", "dez.",
)

_PERIODOS_ATO: tuple[tuple[int, int, str], ...] = (
    (2023, 2026, "_ato2023-2026"),
    (2019, 2022, "_ato2019-2022"),
    (2015, 2018, "_ato2015-2018"),
    (2011, 2014, "_ato2011-2014"),
    (2007, 2010, "_ato2007-2010"),
    (2004, 2006, "_ato2004-2006"),
    (2003, 2006, "_ato2003-2006"),
)


def _data_acesso_abnt() -> str:
    hoje = datetime.now()
    return f"{hoje.day} {_MESES_ABNT[hoje.month - 1]} {hoje.year}"


class PlanaltoLegislationClient:
    """Consulta normas consolidadas no Planalto, extrai leis alteradoras recentes e usa LexML como backup."""

    def __init__(
        self,
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.timeout = timeout
        self.transport = transport
        self._cache_html: dict[str, str] = {}
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        }

    @staticmethod
    def _decodificar_html(resp: httpx.Response) -> str:
        raw = resp.content or b""
        if not raw:
            return ""
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            return raw.decode("utf-16", errors="replace")
        if raw.startswith(b"\xef\xbb\xbf"):
            return raw.decode("utf-8-sig", errors="replace")
        declared = (resp.encoding or "").lower()
        head = raw[:1024].decode("ascii", errors="ignore").lower()
        if "iso-8859-1" in head or "windows-1252" in head:
            return raw.decode("cp1252", errors="replace")
        if declared and declared not in ("utf-8", "utf8"):
            return raw.decode(declared, errors="replace")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("cp1252", errors="replace")

    @staticmethod
    def construir_urls_planalto(numero: str, ano: str) -> list[str]:
        num_limpo = re.sub(r"[^\d]", "", numero)
        if not num_limpo or not ano.isdigit():
            return []
        ano_int = int(ano)
        urls: list[str] = []
        for ini, fim, ato in _PERIODOS_ATO:
            if ini <= ano_int <= fim:
                urls.append(f"https://www.planalto.gov.br/ccivil_03/{ato}/{ano}/lei/l{num_limpo}.htm")
                urls.append(f"https://www.planalto.gov.br/ccivil_03/{ato}/{ano}/lei/L{num_limpo}.htm")
        if ano_int < 2003:
            urls.append(f"https://www.planalto.gov.br/ccivil_03/leis/l{num_limpo}.htm")
            urls.append(f"https://www.planalto.gov.br/ccivil_03/leis/{ano}/l{num_limpo}.htm")
        return list(dict.fromkeys(urls))

    @staticmethod
    def extrair_leis_mencionadas(texto: str) -> list[tuple[str, str]]:
        """Extrai pares (numero, ano) de referências como 'Lei nº 11.340/2006' ou 'Lei nº 15.383, de 2026'."""
        if not texto:
            return []
        encontradas: list[tuple[str, str]] = []
        padrao = re.compile(
            r"Lei\s+(?:n[º°\.]*\s*)?(\d{1,2}\.?\d{3})\s*(?:/|,\s*de\s*(?:\d{1,2}\s+de\s+[a-zç]+\s+de\s+)?)\s*(\d{4})",
            re.IGNORECASE,
        )
        for m in padrao.finditer(texto):
            num_raw, ano = m.group(1), m.group(2)
            digits = re.sub(r"[^\d]", "", num_raw)
            if len(digits) >= 4:
                num_fmt = f"{digits[:-3]}.{digits[-3:]}"
                par = (num_fmt, ano)
                if par not in encontradas:
                    encontradas.append(par)
        return encontradas

    @classmethod
    def extrair_leis_alteradoras(cls, html: str, ano_minimo: int = 2021) -> list[tuple[str, str]]:
        """Extrai leis alteradoras recentes a partir do texto consolidado do Planalto."""
        if not html:
            return []
        soup = BeautifulSoup(html, "html.parser")
        texto = soup.get_text(" ", strip=True)
        padrao_alt = re.compile(
            r"\((?:Inclu[íi]d[oa]|Reda[çc][ãa]o dada|Acrescid[oa]|Alterad[oa]|Vig[êe]ncia|Vide)\s+pel[oa]\s+"
            r"Lei\s+(?:n[º°\.]*\s*)?(\d{1,2}\.?\d{3})\s*(?:,|/)\s*(?:de\s*)?(\d{4})\)",
            re.IGNORECASE,
        )
        encontradas: list[tuple[str, str]] = []
        for m in padrao_alt.finditer(texto):
            digits = re.sub(r"[^\d]", "", m.group(1))
            ano = m.group(2)
            if len(digits) >= 4 and ano.isdigit() and int(ano) >= ano_minimo:
                par = (f"{digits[:-3]}.{digits[-3:]}", ano)
                if par not in encontradas:
                    encontradas.append(par)
        # Fallback caso o HTML contenha menções fora de parênteses padrão
        for num_fmt, ano in cls.extrair_leis_mencionadas(texto):
            if ano.isdigit() and int(ano) >= ano_minimo and (num_fmt, ano) not in encontradas:
                encontradas.append((num_fmt, ano))
        encontradas.sort(key=lambda x: (int(x[1]), int(x[0].replace(".", ""))), reverse=True)
        return encontradas

    @staticmethod
    def extrair_ementa_planalto(html: str) -> str:
        """Extrai a ementa oficial da página HTML de uma lei no Planalto."""
        if not html:
            return ""
        soup = BeautifulSoup(html, "html.parser")
        for cls_name in ("ementa", "MsoNormal"):
            for p in soup.find_all("p", class_=cls_name):
                txt = re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
                if 25 <= len(txt) <= 1200 and any(
                    v in txt.lower() for v in ("altera", "institui", "cria", "dispõe", "estabelece", "acrescenta", "tipifica")
                ):
                    return txt
        for p in soup.find_all("p"):
            txt = re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
            if 25 <= len(txt) <= 1200 and any(
                txt.lower().startswith(v) for v in ("altera ", "institui ", "cria ", "dispõe ", "estabelece ", "acrescenta ")
            ):
                return txt
        return ""

    @staticmethod
    def extrair_artigos_chave_planalto(html: str, limite_chars: int = 1600) -> list[str]:
        """Extrai os principais dispositivos normativos (Art. 1º, 2º, etc.) da página da lei no Planalto."""
        if not html:
            return []
        soup = BeautifulSoup(html, "html.parser")
        artigos: list[str] = []
        total = 0
        for p in soup.find_all("p"):
            txt = re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
            if not txt or len(txt) < 20:
                continue
            eh_artigo = bool(re.match(r"^[“\"']?Art\.\s*\d+", txt, re.IGNORECASE)) or bool(
                re.match(r"^(?:§\s*\d+|Parágrafo único|[IVXLCDM]+\s*[–-])", txt, re.IGNORECASE)
            )
            if not eh_artigo:
                continue
            if "entra em vigor na data de sua publicação" in txt.lower() and len(txt) < 120:
                continue
            if total + len(txt) > limite_chars:
                break
            artigos.append(txt[:500])
            total += len(txt[:500])
            if len(artigos) >= 6:
                break
        return artigos

    async def _fetch_html(self, client: httpx.AsyncClient, url: str) -> str | None:
        if url in self._cache_html:
            return self._cache_html[url]
        try:
            resp = await client.get(url, headers=self.headers, follow_redirects=True)
            if resp.status_code == 200:
                html = self._decodificar_html(resp)
                if html and ("presidência da república" in html.lower() or "casa civil" in html.lower() or "art." in html.lower()):
                    self._cache_html[url] = html
                    return html
        except Exception as exc:
            logger.debug("Falha ao acessar Planalto (%s): %s", url, exc)
        return None

    async def _buscar_urls_planalto_ddg(self, client: httpx.AsyncClient, query: str, limite: int = 5) -> list[str]:
        urls: list[str] = []
        try:
            resp = await client.post(
                "https://html.duckduckgo.com/html/",
                data={"q": f"site:planalto.gov.br/ccivil_03 {query}"},
                headers={"User-Agent": self.headers["User-Agent"]},
            )
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "html.parser")
                for a in soup.select(".result__title a"):
                    href = unquote(a.get("href") or "")
                    m = re.search(r"(https?://(?:www\.)?planalto\.gov\.br/ccivil_03/[^\s&\"']+?\.htm)", href, re.IGNORECASE)
                    if m:
                        u = m.group(1)
                        if u not in urls:
                            urls.append(u)
                            if len(urls) >= limite:
                                break
        except Exception as exc:
            logger.debug("Falha na busca DDG para Planalto (%s): %s", query, exc)
        return urls

    async def _buscar_lexml_backup(
        self,
        client: httpx.AsyncClient,
        termos: str,
        ano_minimo: int,
        limite: int = 5,
    ) -> list[NormaPlanaltoSchema]:
        """Fallback oficial via API SRU do LexML caso o Planalto esteja indisponível."""
        normas: list[NormaPlanaltoSchema] = []
        try:
            resp = await client.get(
                "https://www.lexml.gov.br/busca/SRU",
                params={
                    "operation": "searchRetrieve",
                    "version": "1.1",
                    "query": f'urn any "lei" and dc.title any "{termos}"',
                    "maximumRecords": str(limite * 2),
                },
                headers={"Accept": "application/xml"},
            )
            if resp.status_code != 200 or not resp.text.strip():
                return []
            root = ET.fromstring(resp.text)
            data_hoje = _data_acesso_abnt()
            for rec in root.iter():
                if not rec.tag.endswith("recordData"):
                    continue
                texto_rec = " ".join(rec.itertext())
                for num_fmt, ano in self.extrair_leis_mencionadas(texto_rec):
                    if ano.isdigit() and int(ano) >= ano_minimo:
                        normas.append(NormaPlanaltoSchema(
                            numero=f"{num_fmt}/{ano}",
                            ano=ano,
                            url="",
                            ementa=re.sub(r"\s+", " ", texto_rec).strip()[:400],
                            data_acesso=data_hoje,
                            fonte="lexml",
                        ))
                        if len(normas) >= limite:
                            return normas
        except Exception as exc:
            logger.debug("Fallback LexML indisponível: %s", exc)
        return normas

    async def buscar_normas_recentes(
        self,
        tema: str,
        normas_citadas: list[str] | None = None,
        ano_minimo: int = 2023,
        limite: int = 10,
    ) -> list[NormaPlanaltoSchema]:
        """Descobre leis recentes relacionadas ao tema diretamente no Planalto (e LexML como backup)."""
        if not tema and not normas_citadas:
            return []

        texto_base = f"{tema} {' '.join(normas_citadas or [])}"
        leis_base = self.extrair_leis_mencionadas(texto_base)
        termos_limpos = " ".join(
            [w for w in re.findall(r"[a-zA-ZÀ-ÿ]{4,}", tema) if w.lower() not in {"sobre", "analise", "análise", "recentes", "alteracoes", "alterações", "inovacoes", "inovações", "lei"}][:5]
        )

        candidatas: list[tuple[str, str]] = []
        alteradoras_diretas: set[tuple[str, str]] = set()
        urls_descobertas: dict[tuple[str, str], str] = {}
        data_hoje = _data_acesso_abnt()
        normas: list[NormaPlanaltoSchema] = []

        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
            # 1. Inspeciona normas-base citadas para extrair leis alteradoras recentes
            for num, ano in leis_base[:3]:
                urls_base = self.construir_urls_planalto(num, ano)
                if not urls_base:
                    urls_base = await self._buscar_urls_planalto_ddg(client, f"Lei {num} {ano}", limite=2)
                for u in urls_base:
                    html = await self._fetch_html(client, u)
                    if html:
                        urls_descobertas[(num, ano)] = u
                        ementa_base = self.extrair_ementa_planalto(html)
                        normas.append(NormaPlanaltoSchema(
                            numero=f"{num}/{ano}",
                            ano=ano,
                            url=u,
                            ementa=ementa_base,
                            artigos_chave=self.extrair_artigos_chave_planalto(html),
                            data_acesso=data_hoje,
                            fonte="planalto",
                        ))
                        for alt in self.extrair_leis_alteradoras(html, ano_minimo=ano_minimo):
                            alteradoras_diretas.add(alt)
                            if alt not in candidatas and alt != (num, ano):
                                candidatas.append(alt)
                        break

            # 2. Busca temática complementar no Planalto para leis recentes avulsas (2024-2026+)
            if termos_limpos:
                urls_ddg = await self._buscar_urls_planalto_ddg(
                    client, f"{termos_limpos} _ato2023-2026", limite=6
                )
                for u in urls_ddg:
                    m_lei = re.search(r"/(\d{4})/lei/l(\d+)\.htm", u, re.IGNORECASE)
                    if m_lei:
                        ano_u, digits_u = m_lei.group(1), m_lei.group(2)
                        if len(digits_u) >= 4 and int(ano_u) >= ano_minimo:
                            par = (f"{digits_u[:-3]}.{digits_u[-3:]}", ano_u)
                            urls_descobertas[par] = u
                            if par not in candidatas:
                                candidatas.append(par)

            # 3. Busca ementa oficial de cada lei recente encontrada (com semáforo para evitar sobrecarga)
            sem = asyncio.Semaphore(4)

            async def _carregar_norma(num: str, ano: str) -> NormaPlanaltoSchema | None:
                async with sem:
                    possiveis = [urls_descobertas[(num, ano)]] if (num, ano) in urls_descobertas else self.construir_urls_planalto(num, ano)
                    for u in possiveis:
                        html = await self._fetch_html(client, u)
                        if html:
                            return NormaPlanaltoSchema(
                                numero=f"{num}/{ano}",
                                ano=ano,
                                url=u,
                                ementa=self.extrair_ementa_planalto(html),
                                artigos_chave=self.extrair_artigos_chave_planalto(html),
                                data_acesso=data_hoje,
                                fonte="planalto",
                            )
                    return None

            resultados = await asyncio.gather(
                *(_carregar_norma(n, a) for n, a in candidatas[:limite])
            )
            termos_check = [w.lower() for w in re.findall(r"[a-zA-ZÀ-ÿ]{5,}", termos_limpos)]
            vistas = {n.numero for n in normas}
            for item in resultados:
                if not item or item.numero in vistas:
                    continue
                em_l = (item.ementa or "").lower()
                # Se veio de busca aberta DDG (nao citada como alteradora da norma-base), exige aderencia minima na ementa
                if (item.numero.split("/")[0], item.ano) not in alteradoras_diretas and em_l and termos_check and not any(t in em_l for t in termos_check) and "11.340" not in em_l:
                    if any(u.endswith(f"l{item.numero.split('/')[0].replace('.', '')}.htm") for u in urls_descobertas.values()):
                        continue
                vistas.add(item.numero)
                normas.append(item)

            # 4. Backup oficial via LexML se nenhuma norma recente tiver sido obtida do Planalto
            if not any(n.ano.isdigit() and int(n.ano) >= ano_minimo for n in normas) and termos_limpos:
                for item in await self._buscar_lexml_backup(client, termos_limpos, ano_minimo=ano_minimo, limite=5):
                    if item.numero not in vistas:
                        vistas.add(item.numero)
                        normas.append(item)

        return normas

    async def resolver_normas_citadas(
        self,
        texto: str,
        normas_existentes: list[NormaPlanaltoSchema] | None = None,
    ) -> list[NormaPlanaltoSchema]:
        """Garante que todas as leis citadas no texto tenham metadados e URL oficial do Planalto."""
        resultado = list(normas_existentes or [])
        if not texto:
            return resultado
        copias = {n.numero: n for n in resultado if n.fonte == "planalto_cache"}
        vistas = {n.numero for n in resultado if n.numero not in copias and n.url and (n.ementa or n.artigos_chave)}
        pendentes = [
            (num, ano)
            for num, ano in self.extrair_leis_mencionadas(texto)
            if f"{num}/{ano}" not in vistas
        ]
        if not pendentes:
            return resultado

        data_hoje = _data_acesso_abnt()
        sem = asyncio.Semaphore(4)
        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
            async def _resolver(num: str, ano: str) -> NormaPlanaltoSchema | None:
                async with sem:
                    urls = self.construir_urls_planalto(num, ano)
                    if not urls:
                        urls = await self._buscar_urls_planalto_ddg(client, f"Lei {num} {ano}", limite=2)
                    for u in urls:
                        if f"{num}/{ano}" in copias:
                            self._cache_html.pop(u, None)
                        html = await self._fetch_html(client, u)
                        if html:
                            return NormaPlanaltoSchema(
                                numero=f"{num}/{ano}",
                                ano=ano,
                                url=u,
                                ementa=self.extrair_ementa_planalto(html),
                                artigos_chave=self.extrair_artigos_chave_planalto(html),
                                data_acesso=data_hoje,
                                fonte="planalto",
                            )
                    return None

            resolvidas = await asyncio.gather(*(_resolver(n, a) for n, a in pendentes[:10]))
            for item in resolvidas:
                if item and item.numero not in vistas and (item.ementa or item.artigos_chave):
                    anterior = copias.get(item.numero)
                    if anterior and (anterior.artigos_chave != item.artigos_chave or anterior.ementa != item.ementa):
                        # O texto que sustentou a redação mudou. Exigir nova análise.
                        continue
                    vistas.add(item.numero)
                    resultado = [n for n in resultado if n.numero != item.numero]
                    resultado.append(item)
        return resultado
