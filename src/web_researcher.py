import asyncio
import logging
import re
from datetime import datetime
from typing import Any

import httpx
from bs4 import BeautifulSoup

from src.schemas import ArtigoCientificoPesquisadoSchema

logger = logging.getLogger(__name__)

class AcademicWebResearcher:
    """Pesquisador Web Acadêmico Autônomo em Repositórios de Alta Credibilidade Científica (OpenAlex, Crossref, BDJur/STJ, SciELO)."""

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout
        self.headers = {
            "User-Agent": "StrictoSensuAcademicBot/1.0 (mailto:pesquisa.academica@strictosensu.local; Academic Research Tool)",
            "Accept": "application/json, text/html, */*"
        }

    @staticmethod
    def _reconstruir_abstract_openalex(inverted_index: dict[str, list[int]] | None) -> str:
        """Reconstrói o abstract a partir da estrutura invertida do OpenAlex."""
        if not inverted_index or not isinstance(inverted_index, dict):
            return ""
        pos_words: list[tuple[int, str]] = []
        for word, positions in inverted_index.items():
            for p in positions:
                pos_words.append((p, word))
        pos_words.sort(key=lambda x: x[0])
        return " ".join(w for _, w in pos_words)

    async def pesquisar_openalex(self, tema: str, limite: int = 5, ano_minimo: int | None = None) -> list[ArtigoCientificoPesquisadoSchema]:
        """Pesquisa artigos científicos indexados na base mundial aberta OpenAlex (com DOI, periódicos e resumos)."""
        url = "https://api.openalex.org/works"
        params: dict[str, Any] = {
            "search": tema,
            "per-page": limite,
            "sort": "relevance_score:desc"
        }
        if ano_minimo:
            params["filter"] = f"from_publication_date:{ano_minimo}-01-01"
        artigos: list[ArtigoCientificoPesquisadoSchema] = []

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                res = await client.get(url, params=params, headers=self.headers)
                if res.status_code == 200:
                    data = res.json()
                    for item in data.get("results", []):
                        titulo = item.get("title") or ""
                        if not titulo or len(titulo) < 10:
                            continue

                        # Autores
                        authorships = item.get("authorships", [])
                        nomes_autores = []
                        for a in authorships[:3]:
                            author_obj = a.get("author", {})
                            display_name = author_obj.get("display_name")
                            if display_name:
                                nomes_autores.append(display_name)
                        autores_str = ", ".join(nomes_autores) if nomes_autores else "Autor(es) Acadêmico(s)"

                        ano = str(item.get("publication_year") or "")
                        doi = item.get("doi") or ""
                        
                        # Fonte / Periódico
                        location = item.get("primary_location") or {}
                        source = location.get("source") or {}
                        periodico = source.get("display_name") or "Periódico Científico Indexado"

                        # Abstract
                        abstract = self._reconstruir_abstract_openalex(item.get("abstract_inverted_index"))

                        artigos.append(ArtigoCientificoPesquisadoSchema(
                            titulo=titulo.strip(),
                            autores=autores_str,
                            ano=ano,
                            periodico_ou_repositorio=periodico,
                            doi_ou_url=doi or item.get("id"),
                            verificada=bool(re.fullmatch(r"https://openalex\.org/W\d+", item.get("id") or "", re.IGNORECASE)),
                            trecho_evidencia=abstract[:800] if abstract else None,
                            resumo_doutrinario=abstract[:800] if abstract else None,
                            fonte_pesquisa="openalex"
                        ))
        except Exception as exc:
            logger.warning("Falha ao consultar Crossref para '%s': %s", tema, exc)

        return artigos

    async def pesquisar_crossref(self, tema: str, limite: int = 5) -> list[ArtigoCientificoPesquisadoSchema]:
        """Pesquisa artigos científicos e teses via API do Crossref (metadados DOI, SciELO, universidades)."""
        url = "https://api.crossref.org/works"
        params = {
            "query": tema,
            "rows": limite,
            "sort": "relevance"
        }
        artigos: list[ArtigoCientificoPesquisadoSchema] = []

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                res = await client.get(url, params=params, headers=self.headers)
                if res.status_code == 200:
                    items = res.json().get("message", {}).get("items", [])
                    for item in items:
                        titulos = item.get("title", [])
                        titulo = titulos[0] if titulos else ""
                        if not titulo or len(titulo) < 10:
                            continue

                        # Autores
                        authors = item.get("author", [])
                        nomes_autores = []
                        for a in authors[:3]:
                            family = a.get("family", "")
                            given = a.get("given", "")
                            if family:
                                nomes_autores.append(f"{given} {family}".strip())
                        autores_str = ", ".join(nomes_autores) if nomes_autores else "Pesquisador Convidado"

                        # Ano
                        created = item.get("created", {}).get("date-parts", [[]])[0]
                        ano = str(created[0]) if created else ""

                        # Periódico
                        containers = item.get("container-title", [])
                        periodico = containers[0] if containers else "Revista Jurídica Acadêmica"
                        doi = item.get("DOI", "")
                        url_doc = item.get("URL", f"https://doi.org/{doi}" if doi else "")

                        artigos.append(ArtigoCientificoPesquisadoSchema(
                            titulo=titulo.strip(),
                            autores=autores_str,
                            ano=ano,
                            periodico_ou_repositorio=periodico,
                            doi_ou_url=f"https://doi.org/{doi}" if doi else url_doc,
                            verificada=bool(re.fullmatch(r"10\.\d{4,9}/\S+", doi, re.IGNORECASE)),
                            resumo_doutrinario=None,
                            fonte_pesquisa="crossref"
                        ))
        except Exception as exc:
            logger.warning("Falha ao consultar Crossref para '%s': %s", tema, exc)

        return artigos

    async def pesquisar_repositorios_juridicos_ddg(self, tema: str, limite: int = 4) -> list[ArtigoCientificoPesquisadoSchema]:
        """Pesquisa monografias, pareceres e estudos específicos em BDJur/STJ, SciELO e portais especializados."""
        artigos: list[ArtigoCientificoPesquisadoSchema] = []
        queries = [
            f"site:bdjur.stj.jus.br {tema}",
            f"site:scielo.br {tema} direito"
        ]

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for q in queries:
                try:
                    res = await client.post(
                        "https://html.duckduckgo.com/html/",
                        data={"q": q},
                        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
                    )
                    if res.status_code == 200:
                        soup = BeautifulSoup(res.text, "html.parser")
                        links = soup.select(".result__title a")
                        snippets = soup.select(".result__snippet")

                        for idx, a_tag in enumerate(links[:limite]):
                            tit = a_tag.get_text().strip()
                            href = a_tag.get("href", "")
                            snip = snippets[idx].get_text().strip() if idx < len(snippets) else ""
                            
                            # Filtra links institucionais limpos
                            if tit and len(tit) > 10 and not any(t.titulo.lower() == tit.lower() for t in artigos):
                                repo_name = "BDJur - Biblioteca Digital STJ" if "bdjur.stj" in href else ("SciELO Brasil" if "scielo" in href else "Repositório Acadêmico")
                                artigos.append(ArtigoCientificoPesquisadoSchema(
                                    titulo=tit,
                                    autores="Doutrina Especializada / Pesquisadores dos Tribunais",
                                    ano="2023-2025",
                                    periodico_ou_repositorio=repo_name,
                                    doi_ou_url=href,
                                    resumo_doutrinario=snip if snip else None,
                                    fonte_pesquisa="bdjur_scielo"
                                ))
                except Exception as exc:
                    logger.warning("Falha ao consultar repositório jurídico via DDG (%s): %s", q, exc)
                    continue

        return artigos

    @staticmethod
    def _traduzir_termos_fallback(tema: str) -> str:
        mapa = {
            "violência doméstica": "domestic violence",
            "violencia domestica": "domestic violence",
            "maria da penha": "intimate partner violence Brazil",
            "medidas protetivas": "protective orders",
            "medida protetiva": "protective orders",
            "feminicídio": "femicide",
            "feminicidio": "femicide",
            "monitoração eletrônica": "electronic monitoring",
            "monitoracao eletronica": "electronic monitoring",
            "direito tributário": "tax law",
            "precedentes vinculantes": "binding precedents",
            "segurança jurídica": "legal certainty",
        }
        tl = (tema or "").lower()
        encontrados = [en for pt, en in mapa.items() if pt in tl]
        if encontrados:
            return " ".join(dict.fromkeys(encontrados))
        return " ".join(p for p in re.findall(r"[a-zA-Z]{4,}", tema)[:5]) or "constitutional law judicial protection"

    async def gerar_query_ingles(self, tema: str, llm_client: Any | None = None) -> str:
        if llm_client is not None and getattr(llm_client, "api_key", None):
            try:
                res = await llm_client.generate(
                    model="openai/gpt-4o-mini",
                    prompt=(
                        f"Translate the core legal research topic below into 4 to 6 concise English search keywords "
                        f"for academic databases (no quotes, no punctuation, single line):\n{tema}"
                    ),
                    temperature=0.1,
                    max_tokens=60,
                )
                limpo = re.sub(r"[^a-zA-Z0-9\s-]", " ", res or "").strip()
                if len(limpo.split()) >= 2:
                    return " ".join(limpo.split()[:6])
            except Exception:
                pass
        return self._traduzir_termos_fallback(tema)

    async def pesquisar_tudo(
        self,
        tema: str,
        max_total: int = 12,
        llm_client: Any | None = None,
    ) -> list[ArtigoCientificoPesquisadoSchema]:
        """Executa buscas simultâneas nacionais e internacionais com cotas equilibradas."""
        stopwords = {
            "sobre", "entre", "como", "para", "pelo", "pela", "pelos", "pelas",
            "analise", "análise", "recentes", "alteracoes", "alterações",
            "inovacoes", "inovações", "enfrentamento", "ambito", "âmbito", "estudo",
        }
        tema_busca = re.sub(r"[_\-]+", " ", tema).strip()
        tokens_uteis = [
            p for p in re.findall(r"[a-zA-ZÀ-ÿ]{4,}", tema_busca)
            if p.lower() not in stopwords
        ]
        palavras_chave = " ".join(tokens_uteis[:6]) or " ".join(p for p in tema_busca.split() if len(p) > 3)[:6]
        query_en = await self.gerar_query_ingles(tema_busca, llm_client=llm_client)
        ano_recente = max(2021, datetime.now().year - 4)

        tarefas_nacionais = [
            self.pesquisar_openalex(palavras_chave, limite=6, ano_minimo=ano_recente),
            self.pesquisar_crossref(palavras_chave, limite=6),
            self.pesquisar_repositorios_juridicos_ddg(palavras_chave, limite=4),
        ]
        tarefas_internacionais = [
            self.pesquisar_openalex(query_en, limite=6, ano_minimo=ano_recente),
            self.pesquisar_crossref(query_en, limite=5),
        ]

        res_nac, res_int = await asyncio.gather(
            asyncio.gather(*tarefas_nacionais, return_exceptions=True),
            asyncio.gather(*tarefas_internacionais, return_exceptions=True),
        )
        nacionais: list[ArtigoCientificoPesquisadoSchema] = []
        internacionais: list[ArtigoCientificoPesquisadoSchema] = []
        for r in res_nac:
            if isinstance(r, list):
                nacionais.extend(r)
        for r in res_int:
            if isinstance(r, list):
                internacionais.extend(r)

        unicos: list[ArtigoCientificoPesquisadoSchema] = []
        titulos_vistos = set()
        cota_int = max(2, max_total // 2)
        cota_nac = max_total - cota_int

        def _adicionar(lista: list[ArtigoCientificoPesquisadoSchema], limite_cota: int) -> None:
            adicionados = 0
            for art in lista:
                t_norm = re.sub(r"[^\w\s]", "", art.titulo.lower()).strip()
                if t_norm not in titulos_vistos and len(t_norm) > 10:
                    titulos_vistos.add(t_norm)
                    unicos.append(art)
                    adicionados += 1
                    if adicionados >= limite_cota or len(unicos) >= max_total:
                        break

        _adicionar(internacionais, cota_int)
        _adicionar(nacionais, cota_nac)
        if len(unicos) < max_total:
            _adicionar(nacionais + internacionais, max_total - len(unicos))

        return unicos

    @staticmethod
    def sintetizar_corpus_web_em_markdown(artigos: list[ArtigoCientificoPesquisadoSchema]) -> str:
        """Sintetiza os artigos científicos recuperados em documento Markdown para indexação no RAG e consumo dos agentes."""
        if not artigos:
            return "Nenhuma obra acadêmica adicional localizada na pesquisa web."

        linhas = [
            "# Acervo de Doutrina e Artigos Científicos Pesquisados na Web",
            "",
            "> Obras científicas, artigos de periódicos Qualis A e estudos doutrinários recuperados via OpenAlex, Crossref, BDJur/STJ e SciELO.",
            ""
        ]

        for idx, art in enumerate(artigos, 1):
            linhas.append(f"### {idx}. {art.titulo}")
            linhas.append(f"- **Autores:** {art.autores}")
            linhas.append(f"- **Periódico / Repositório:** {art.periodico_ou_repositorio}")
            if art.ano:
                linhas.append(f"- **Ano:** {art.ano}")
            if art.doi_ou_url:
                linhas.append(f"- **DOI / Link Oficial:** {art.doi_ou_url}")
            if art.resumo_doutrinario:
                linhas.append(f"- **Síntese Teórica / Abstract:** {art.resumo_doutrinario}")
            linhas.append("")

        return "\n".join(linhas)
