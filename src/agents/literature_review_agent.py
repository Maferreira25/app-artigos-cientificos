import re
from typing import Optional, List
from src.schemas import (
    DocumentoAcademicoState,
    PrecedenteJudicialSchema,
    ArtigoCientificoPesquisadoSchema,
    BookEvidenceSchema,
)
from src.mcp_client import JurisprudenciaMcpClient
from src.mcp_academic import AcademicDiscoveryMcpClient
from src.mcp_international import InternationalLegalMcpClient
from src.rag_store import RagStore
from src.llm import LlmClient
from src.config import model_for
from src.evidence import recovered_cases
from src.web_researcher import AcademicWebResearcher
from src.books_catalog import BooksCatalogService
from src.planalto_client import PlanaltoLegislationClient

class LiteratureReviewAgent:
    """Agente de Revisão da Literatura: executa RSL (protocolo PRISMA), pesquisa profunda na web acadêmica (OpenAlex/Crossref/SciELO) e integra precedentes do MCP."""

    def __init__(
        self,
        mcp_client: Optional[JurisprudenciaMcpClient] = None,
        rag_store: Optional[RagStore] = None,
        llm_client: Optional[LlmClient] = None,
        web_researcher: Optional[AcademicWebResearcher] = None,
        books_catalog: Optional[BooksCatalogService] = None,
        academic_client: Optional[AcademicDiscoveryMcpClient] = None,
        international_client: Optional[InternationalLegalMcpClient] = None,
        planalto_client: Optional[PlanaltoLegislationClient] = None,
    ):
        self.mcp_client = mcp_client or JurisprudenciaMcpClient()
        self.rag_store = rag_store or RagStore()
        self.llm_client = llm_client or LlmClient()
        self.web_researcher = web_researcher or AcademicWebResearcher()
        self.books_catalog = books_catalog or BooksCatalogService()
        self.academic_client = academic_client or AcademicDiscoveryMcpClient()
        self.international_client = international_client or InternationalLegalMcpClient()
        self.planalto_client = planalto_client or PlanaltoLegislationClient()

    @staticmethod
    def _termos_consulta(tema: str, problema: str) -> List[str]:
        stopwords = {"para", "sobre", "como", "entre", "qual", "quais", "medida", "direito", "analise", "análise"}
        tokens = re.findall(r"[a-zA-ZÀ-ÿ]{4,}", f"{tema} {problema}".lower())
        return [t for t in dict.fromkeys(tokens) if t not in stopwords]

    @classmethod
    def _filtrar_fontes_web_pertinentes(
        cls,
        artigos: List[ArtigoCientificoPesquisadoSchema],
        tema: str,
        problema: str,
    ) -> List[ArtigoCientificoPesquisadoSchema]:
        """Mantém apenas fontes web verificáveis (DOI/URL canônica) e ordena por aderência temática e atualidade."""
        termos = cls._termos_consulta(tema, problema)
        ranqueados: List[tuple[int, int, ArtigoCientificoPesquisadoSchema]] = []
        for a in artigos:
            tem_identidade = bool((a.doi_ou_url or "").strip().startswith(("http://", "https://", "10.")))
            if not (a.verificada or tem_identidade):
                continue
            texto = f"{a.titulo} {a.resumo_doutrinario or ''} {a.trecho_evidencia or ''}".lower()
            hits = sum(1 for t in termos if t in texto) if termos else 1
            if not termos or hits >= 1:
                ano_num = int(m.group(0)) if (m := re.search(r"\d{4}", a.ano or "")) else 0
                ranqueados.append((hits, ano_num, a))
        ranqueados.sort(key=lambda item: (item[0], item[1]), reverse=True)
        filtrados = [item[2] for item in ranqueados]
        recentes = [
            a for a in filtrados
            if (m := re.search(r"\d{4}", a.ano or "")) and int(m.group(0)) >= 2021
        ]
        if len(recentes) >= 2:
            return recentes
        return filtrados

    async def conduzir_revisao_bibliografica(
        self,
        state: DocumentoAcademicoState
    ) -> DocumentoAcademicoState:
        """Executa 3 consultas independentes (web obrigatória, acervo geral, livro indicado por ID) + MCP."""
        tema = state.tema or "Precedentes Judiciais e Segurança Jurídica"
        consulta_base = f"{tema} {state.problema_pesquisa or ''}".strip()

        # 1. Consulta obrigatória na Web Acadêmica (OpenAlex, Crossref, BDJur/STJ, SciELO)
        artigos_web: List[ArtigoCientificoPesquisadoSchema] = []
        state.web_pesquisa_executada = True
        state.web_pesquisa_pendencia = ""
        try:
            artigos_web = await self.web_researcher.pesquisar_tudo(tema, max_total=8)
            artigos_web = self._normalizar_referencias(artigos_web)
            artigos_validos = self._filtrar_fontes_web_pertinentes(artigos_web, tema, state.problema_pesquisa)
            state.artigos_pesquisados_web = artigos_validos
            state.referencias_registradas = list(artigos_validos)
            if not artigos_validos:
                state.web_pesquisa_pendencia = (
                    "Nenhuma fonte web verificável e pertinente foi recuperada após as tentativas previstas."
                )

            if state.artigos_pesquisados_web:
                texto_web_md = self.web_researcher.sintetizar_corpus_web_em_markdown(state.artigos_pesquisados_web)
                self.rag_store.salvar_documento(
                    "web-doutrina-pesquisada",
                    {"id": "web-doutrina-pesquisada", "tipo": "doutrina_web", "total": len(state.artigos_pesquisados_web)},
                    texto_web_md
                )
        except Exception as exc:
            artigos_web = []
            state.web_pesquisa_pendencia = f"Falha na pesquisa web obrigatória: {exc}"

        # Consulta de jurisprudência convencional da Corte IDH e tratados internacionais
        try:
            corte_idh_md = await self.international_client.pesquisar_corte_idh(tema)
            self.rag_store.salvar_documento(
                "corte-idh-precedentes",
                {"id": "corte-idh-precedentes", "tipo": "jurisprudencia_internacional", "tema": tema},
                corte_idh_md
            )
        except Exception:
            pass

        # Busca legislativa automática no Portal da Legislação do Planalto (evita cegueira legislativa)
        try:
            normas_recentes = await self.planalto_client.buscar_normas_recentes(
                tema=tema,
                normas_citadas=[state.titulo, state.problema_pesquisa, state.marco_teorico],
            )
            state.normas_planalto = normas_recentes
            if normas_recentes:
                linhas_planalto = ["# Legislação Atualizada (Portal do Planalto)\n"]
                for n in normas_recentes:
                    linhas_planalto.append(f"- **Lei nº {n.numero}** ({n.ano}): {n.ementa} [{n.url}]")
                self.rag_store.salvar_documento(
                    "planalto-legislacao-recente",
                    {"id": "planalto-legislacao-recente", "tipo": "legislacao", "total": len(normas_recentes)},
                    "\n".join(linhas_planalto),
                )
        except Exception:
            state.normas_planalto = []

        # 2. Busca temática geral no acervo de livros (sem restringir ao livro indicado)
        state.evidencias_acervo_geral = []
        try:
            gerais = self.books_catalog.buscar_acervo_tematico(
                consulta_base,
                limite=4,
                exclude_book_id=state.livro_indicado_id,
            )
            for item in gerais:
                state.evidencias_acervo_geral.append(BookEvidenceSchema(
                    evidence_id=f"ACERVO-{str(item.get('book_id', ''))[:8]}-C{item.get('chunk_index', 0)}",
                    book_id=str(item.get("book_id") or ""),
                    title=str(item.get("title") or ""),
                    author=str(item.get("author") or ""),
                    edition=str(item.get("edition") or ""),
                    chunk_index=int(item.get("chunk_index") or 0),
                    page=item.get("page"),
                    trecho=str(item.get("content") or ""),
                ))
        except Exception:
            state.evidencias_acervo_geral = []

        # 3. Leitura dirigida por ID na obra indicada (quando selecionada)
        state.evidencias_livro = []
        if state.livro_indicado_id:
            try:
                livro_info = self.books_catalog.obter_livro(state.livro_indicado_id)
                if livro_info:
                    state.livro_indicado_titulo = livro_info.get("title", "")
                    state.livro_indicado_autor = livro_info.get("author", "")
                    state.livro_indicado_edicao = livro_info.get("edition", "")
                trechos = self.books_catalog.consultar_trechos_livro(
                    state.livro_indicado_id,
                    consulta_base,
                    limite=5,
                    incluir_adjacentes=True,
                )
                termos = self._termos_consulta(tema, state.problema_pesquisa)
                pertinentes_count = 0
                for tr in trechos:
                    txt_l = str(tr.get("content") or "").lower()
                    hits = sum(1 for t in termos if t in txt_l)
                    is_pert = hits >= 1 if termos else True
                    if is_pert:
                        pertinentes_count += 1
                    state.evidencias_livro.append(BookEvidenceSchema(
                        evidence_id=str(tr["evidence_id"]),
                        book_id=str(tr["book_id"]),
                        title=str(tr.get("title") or state.livro_indicado_titulo),
                        author=str(tr.get("author") or state.livro_indicado_autor),
                        edition=str(tr.get("edition") or state.livro_indicado_edicao),
                        chunk_index=int(tr.get("chunk_index") or 0),
                        page=tr.get("page"),
                        printed_page=tr.get("printed_page"),
                        trecho=str(tr.get("content") or ""),
                        contexto_adjacente=str(tr.get("adjacent_context") or ""),
                        pertinente=is_pert,
                    ))
                if not trechos:
                    state.livro_consulta_status = "CONSULTADO_SEM_CONTRIBUICAO"
                    state.livro_consulta_motivo = "Consulta por trechos não localizou passagens na obra indicada."
                elif pertinentes_count == 0:
                    state.livro_consulta_status = "CONSULTADO_SEM_CONTRIBUICAO"
                    state.livro_consulta_motivo = (
                        "Consulta por trechos realizada (não leitura integral); as passagens recuperadas "
                        "não apresentam relação direta com o problema de pesquisa, dispensando citação forçada."
                    )
                else:
                    state.livro_consulta_status = "CONSULTADO_COM_CONTRIBUICAO"
                    state.livro_consulta_motivo = (
                        f"Consulta por trechos e contexto adjacente (não leitura integral) recuperou "
                        f"{pertinentes_count} passagem(ns) pertinente(s) ao problema."
                    )
            except Exception as exc:
                state.livro_consulta_status = "FALHA_TECNICA"
                state.livro_consulta_motivo = f"Falha técnica ao consultar a obra indicada (retomável): {exc}"
        else:
            state.livro_consulta_status = "NAO_INDICADO"
            state.livro_consulta_motivo = "Nenhuma obra específica foi indicada para este artigo."

        # 2. Obter linha do tempo histórica de julgados via MCP
        timeline_raw = ""
        try:
            timeline_raw = await self.mcp_client.obter_linha_do_tempo(tema)
        except Exception:
            timeline_raw = ""

        # 3. Obter precedentes vinculantes/qualificados via MCP
        teses_raw = ""
        try:
            teses_raw = await self.mcp_client.buscar_teses_vinculantes(tema)
        except Exception:
            teses_raw = ""

        # 4. Adicionar precedentes ao estado e ao repositório local RAG em Markdown com YAML
        precedentes_iniciais = recovered_cases(teses_raw)
        try:
            termos_jur = cls_termos = self._termos_consulta(tema, state.problema_pesquisa)
            for prec_rag in self.rag_store.buscar_jurisprudencia_semantica_schemas(tema, limit=5):
                texto_prec = f"{prec_rag.ementa} {prec_rag.trecho_fundamentacao}".lower()
                if termos_jur and not any(t in texto_prec for t in termos_jur):
                    continue
                if prec_rag not in precedentes_iniciais:
                    precedentes_iniciais.append(prec_rag)
        except Exception:
            pass

        for prec in precedentes_iniciais:
            if prec not in state.precedentes_mcp:
                state.precedentes_mcp.append(prec)

            doc_id = re.sub(r"[^\w\-]", "-", f"{prec.tribunal}-{prec.processo}").lower().strip("-")
            doc_meta = {
                "id": doc_id,
                "tipo": "acordao_precedente",
                "tribunal": prec.tribunal,
                "processo": prec.processo,
                "relator": prec.relator,
                "data_julgamento": prec.data_julgamento,
                "origem": prec.origem,
                "fonte_mcp": "JurisprudênciaIA"
            }
            doc_body = f"# {prec.processo}\n\n## Ementa\n{prec.ementa}\n\n## Fundamentação\n{prec.trecho_fundamentacao}"
            self.rag_store.salvar_documento(doc_id, doc_meta, doc_body)

        if teses_raw:
            self.rag_store.salvar_documento("mcp-teses-vinculantes", {"id": "mcp-teses-vinculantes", "tipo": "teses_mcp"}, teses_raw)
        if timeline_raw:
            self.rag_store.salvar_documento("mcp-timeline-precedentes", {"id": "mcp-timeline-precedentes", "tipo": "timeline_mcp"}, timeline_raw)

        # 5. Síntese do Estado da Arte via LLM integrando Doutrina Web, Livro Indicado e Precedentes MCP
        resumo_artigos_web = "\n".join([f"- {a.autores} ({a.ano}). '{a.titulo}'. Publicado em: {a.periodico_ou_repositorio}. Resumo: {a.resumo_doutrinario or 'Estudo aprofundado.'}" for a in state.artigos_pesquisados_web[:5]])
        evidencias_livro_str = "\n".join([
            f"- [{ev.evidence_id}] {ev.author} — '{ev.title}' ({'p. ' + str(ev.page) if ev.page else 'trecho ' + str(ev.chunk_index)}): {ev.trecho[:400]}"
            for ev in state.evidencias_livro if ev.pertinente
        ])
        bloco_livro = f"\n\nTrechos Pertinentes da Obra Indicada:\n{evidencias_livro_str}" if evidencias_livro_str else ""

        prompt = (
            f"Como especialista em metodologia e revisão sistemática de literatura (protocolo PRISMA), elabore o estado da arte e marco doutrinário sobre:\n"
            f"'{tema}'\n\n"
            f"Doutrina e Artigos Científicos Recuperados da Web (OpenAlex / Crossref / SciELO / BDJur):\n"
            f"{resumo_artigos_web}{bloco_livro}\n\n"
            f"Precedentes e Linha do Tempo obtidos do Servidor MCP:\n"
            f"{timeline_raw[:1500]}\n\nTeses Vinculantes:\n{teses_raw[:1500]}\n\n"
            f"Estruture o texto com densidade acadêmica de doutorado, em parágrafos contínuos:\n"
            f"1. Tripé Doutrinário: Doutrina clássica, contemporânea e comparada.\n"
            f"2. Evolução Histórica dos Precedentes e Inovações Normativas.\n"
            f"3. Síntese do Estado da Arte sob a ótica da integridade do ordenamento."
        )
        system_prompt = "Você é o Agente de Literatura de um programa de pós-graduação stricto sensu. Produza um texto denso e bem fundamentado."

        try:
            texto_rsl = await self.llm_client.generate(
                model=model_for('literature'),
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.25,
                max_tokens=1800,
                fallback_model="openai/gpt-4o-mini"
            )
            state.marco_teorico = texto_rsl
        except Exception:
            state.marco_teorico = "Síntese da literatura pendente de revisão das fontes recuperadas."

        return state

    @staticmethod
    def _normalizar_referencias(
        artigos: List[ArtigoCientificoPesquisadoSchema],
    ) -> List[ArtigoCientificoPesquisadoSchema]:
        """Deduplica fontes e registra sua proveniencia sem descartar fontes validas."""
        resultado: List[ArtigoCientificoPesquisadoSchema] = []
        vistos = set()
        for artigo in artigos:
            chave = (artigo.doi_ou_url or "").strip().lower()
            if not chave:
                chave = " ".join((artigo.titulo or "").lower().split())
            if not chave or chave in vistos:
                continue
            vistos.add(chave)
            if artigo.id_citacao is None:
                artigo.id_citacao = chave[:160]
            if artigo.origem is None:
                artigo.origem = artigo.fonte_pesquisa
            resultado.append(artigo)
        return resultado
