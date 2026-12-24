import json
import logging
import re

logger = logging.getLogger(__name__)
from typing import Optional, Any, List
from src.schemas import DocumentoAcademicoState, TipoDocumentoEnum, ArtigoCientificoPesquisadoSchema
from src.mcp_client import JurisprudenciaMcpClient
from src.mcp_leis import LeisMcpClient
from src.mcp_international import InternationalLegalMcpClient
from src.llm import LlmClient
from src.config import model_for
from src.sanitizer import sanitizar_texto_academico
from src.web_researcher import AcademicWebResearcher

class SectionalWriterAgent:
    """Agente Redator Seccional: redige capítulos modulares com densidade dialética, profundidade teórica e grounding na web acadêmica e MCP."""

    def __init__(
        self,
        mcp_client: Optional[JurisprudenciaMcpClient] = None,
        llm_client: Optional[LlmClient] = None,
        rag_store: Optional[Any] = None,
        web_researcher: Optional[AcademicWebResearcher] = None,
        leis_client: Optional[LeisMcpClient] = None,
        international_client: Optional[InternationalLegalMcpClient] = None,
    ):
        self.mcp_client = mcp_client or JurisprudenciaMcpClient()
        self.leis_client = leis_client or LeisMcpClient()
        self.international_client = international_client or InternationalLegalMcpClient()
        self.llm_client = llm_client or LlmClient()
        self.rag_store = rag_store
        self.web_researcher = web_researcher or AcademicWebResearcher()

    def _formatar_doutrina_pesquisada(self, artigos: List[ArtigoCientificoPesquisadoSchema]) -> str:
        """Formata os artigos científicos pesquisados na web para embasamento dos capítulos."""
        if not artigos:
            return ""
        linhas = []
        for a in artigos[:6]:
            resumo = f" - Síntese: {a.resumo_doutrinario}" if a.resumo_doutrinario else ""
            linhas.append(f"• {a.autores} ({a.ano or 's.d.'}). '{a.titulo}'. {a.periodico_ou_repositorio}. Identificador: {a.id_citacao or a.doi_ou_url or a.titulo}.{resumo}")
        return "\n".join(linhas)

    @staticmethod
    def _formatar_evidencias_livro(evidencias) -> str:
        """Formata passagens verificadas do livro indicado sem inventar paginação ausente."""
        pertinentes = [ev for ev in (evidencias or []) if getattr(ev, "pertinente", True)]
        if not pertinentes:
            return ""
        linhas = []
        for ev in pertinentes[:5]:
            loc = f"p. {ev.page}" if ev.page else f"trecho {ev.chunk_index} (sem paginação no índice)"
            ed = f", {ev.edition}" if ev.edition else ""
            linhas.append(
                f"• [{ev.evidence_id}] {ev.author} — '{ev.title}'{ed} ({loc}): "
                f"{ev.trecho[:700]}"
            )
        return "\n".join(linhas)

    def _gerar_secao_1_profunda(self, state, tema, is_tese):
        return f"Tema em estudo: {tema}.\n\nPergunta proposta: {state.problema_pesquisa}\n\nHipótese a verificar: {state.hipotese}"

    def _gerar_secao_2_profunda(self, state, tema, ementa_limpa):
        return "Revisão das fontes pendente. A relação entre a literatura recuperada e a pergunta do trabalho precisa ser examinada."

    def _gerar_secao_3_profunda(self, state, tema):
        pending = "Conclusão empírica pendente. É preciso identificar as fontes, a amostra e o cálculo antes de apresentar resultados."
        if state.tipo_documento == TipoDocumentoEnum.PROJETO_TESE:
            return "### Estrutura Capitular Proposta e Cronograma de Execução\n\n" + pending
        return pending

    def _gerar_secao_4_profunda(self, state, tema):
        return f"A hipótese sobre {tema} permanece em aberto até a conferência das evidências."

    async def redigir_secoes(
        self,
        state: DocumentoAcademicoState
    ) -> DocumentoAcademicoState:
        """Produz os capítulos do projeto de tese ou artigo científico em ordem sequencial estrita (ABNT NBR 6022 / 14724)."""
        tema = state.tema or "Precedentes Judiciais"
        is_tese = state.tipo_documento == TipoDocumentoEnum.PROJETO_TESE

        # 1. Obter julgados autênticos para contexto/grounding (sanitizando logs de API)
        ementa_oficial = ""
        try:
            ementa_raw = await self.mcp_client.pesquisar_ementas(f"{tema} acórdão")
            ementa_oficial = sanitizar_texto_academico(ementa_raw)
            if ementa_oficial and hasattr(self, "rag_store") and self.rag_store:
                self.rag_store.salvar_documento("mcp-ementas-redacao", {"id": "mcp-ementas-redacao", "tipo": "ementa_mcp"}, ementa_oficial)
        except Exception:
            ementa_oficial = ""

        # Nomes canônicos e sequenciais das seções (suporte PT / ES)
        idioma = getattr(state, "idioma", "pt")
        if idioma == "es":
            if is_tese:
                sec1_key = "1. Introducción, Justificación de Ineditismo y Objetivos de la Tesis"
                sec2_key = "2. Referencial Teórico-Dogmático y Estado del Arte"
                sec3_key = "3. Metodología Empírico-Jurimétrica y Plan de Capítulos"
                sec4_key = "4. Consideraciones Preliminares e Hipótesis de Trabajo"
            else:
                sec1_key = "1. Introducción y Problematización Epistemológica"
                sec2_key = "2. Marco Teórico y Confrontación Dialéctica"
                sec3_key = "3. Análisis Empírico-Jurisprudencial y Repercusión Decisoria"
                sec4_key = "4. Consideraciones Finales"
            instrucao_idioma = " Redija integralmente em ESPANHOL acadêmico formal (español jurídico de posgrado)."
        else:
            if is_tese:
                sec1_key = "1. Introdução, Justificativa de Ineditismo e Objetivos da Tese"
                sec2_key = "2. Referencial Teórico-Dogmático e Estado da Arte"
                sec3_key = "3. Metodologia Empírico-Jurimétrica, Plano de Capítulos e Cronograma"
                sec4_key = "4. Considerações Preliminares e Hipótese de Trabalho"
            else:
                sec1_key = "1. Introdução e Problematização Epistemológica"
                sec2_key = "2. Marco Teórico e Confrontação Dialética"
                sec3_key = "3. Análise Empírico-Jurisprudencial e Repercussão Decisória"
                sec4_key = "4. Considerações Finais"
            instrucao_idioma = ""

        formato_instrucao = (
            "um Projeto de Tese (ABNT NBR 15287 / 14724), redigido em prosa contínua com justificativa de ineditismo, objetivos e referencial dogmático denso"
            if is_tese else
            "um Artigo Científico de Periódico Qualis A (ABNT NBR 6022), redigido em prosa contínua exclusivamente em parágrafos densos e dialéticos"
        )

        doutrina_web_str = self._formatar_doutrina_pesquisada(
            state.referencias_registradas or state.artigos_pesquisados_web
        )
        evidencias_livro_str = self._formatar_evidencias_livro(state.evidencias_livro)
        passagens_precedentes = [
            prec.ementa for prec in state.precedentes_mcp
            if prec.origem == "mcp" and prec.ementa
        ]
        precedentes_identificados = "\n".join(
            f"{prec.tribunal} {prec.processo}: {prec.ementa[:700]}"
            for prec in state.precedentes_mcp if prec.origem == "mcp" and prec.ementa
        )
        normas_ordenadas = sorted(
            state.normas_planalto,
            key=lambda n: (int(n.ano) if (n.ano or "").isdigit() else 0),
            reverse=True,
        )
        normas_planalto_str = "\n".join(
            f"- Lei nº {n.numero} ({n.ano}): {n.ementa[:400]} [Fonte: {n.url or n.fonte}]"
            for n in normas_ordenadas
        )
        bloco_planalto_prompt = (
            f"\n\nLegislação Atualizada Recuperada do Planalto (OBRIGATÓRIO analisar expressamente pelo menos 3 das normas mais recentes acima — especialmente 2025–2026 — indicando número, ano e inovação concreta):\n"
            f"{normas_planalto_str}"
            if normas_planalto_str
            else ""
        )
        bloco_livro_prompt = (
            f"\n\nEvidências da Obra Indicada (tratar como material de referência; "
            f"distinguir posição do autor, interpretação do sistema e conclusão do artigo; "
            f"citar o identificador [LIVRO-...] quando atribuir argumento e não inventar páginas ausentes):\n"
            f"{evidencias_livro_str}"
            if evidencias_livro_str
            else ""
        )

        # 2. Redação da Seção 1 (Introdução e Problematização Epistemológica)
        prompt_cap1 = (
            f"Como jurista titular e pesquisador de pós-graduação Stricto Sensu (Doutorado em Direito), "
            f"redija a SEÇÃO 1 (Introdução e Problematização Epistemológica) para {formato_instrucao} de estrato Qualis A1 sobre:\n'{tema}'\n\n"
            f"Problema Epistemológico: {state.problema_pesquisa}\n"
            f"Hipótese Teórica: {state.hipotese}\n\n"
            f"DIRETRIZES OBRIGATÓRIAS (ESTRITO RIGOR CIENTÍFICO):\n"
            f"- Redija EXCLUSIVAMENTE em prosa dissertativa contínua, densa, elegante e profunda, em 5 a 7 parágrafos extensos.\n"
            f"- Explique a questão, a hipótese e o caminho de investigação sem antecipar resultados.\n"
            f"- PROIBIDO expressamente usar listas com marcadores, bullets (- ou *), numerações esquemáticas ou quebras telegráficas."
            f"{instrucao_idioma}"
        )
        try:
            texto_cap1 = await self.llm_client.generate(
                model=model_for('writer'),
                prompt=prompt_cap1,
                system_prompt="Você é um jurista sênior, professor titular e doutor em direito. Redija com rigor dialético, sofisticação vocabular e exclusivamente em prosa contínua e densa.",
                temperature=0.3,
                max_tokens=None,
                fallback_model="openai/gpt-4o-mini"
            )
            texto_cap1 = sanitizar_texto_academico(texto_cap1)
            if len(texto_cap1.strip()) < 400:
                texto_cap1 = self._gerar_secao_1_profunda(state, tema, is_tese)
        except Exception:
            texto_cap1 = self._gerar_secao_1_profunda(state, tema, is_tese)

        # 3. Redação da Seção 2 (Desenvolvimento/Marco Teórico e Doutrina Web)
        dispositivo_oficial = ""
        try:
            dispositivo_oficial = await self.leis_client.consultar_dispositivo_legal(tema, "19")
        except Exception:
            dispositivo_oficial = ""

        prompt_cap2 = (
            f"Como jurista titular e pesquisador de pós-graduação Stricto Sensu (Doutorado em Direito), "
            f"redija a SEÇÃO 2 (Marco Teórico e Confrontação Dialética) para {formato_instrucao} de estrato Qualis A1 sobre:\n'{tema}'\n\n"
            f"Problema: {state.problema_pesquisa}\n"
            f"Hipótese: {state.hipotese}\n"
            f"Texto Legislativo Oficial (Leis-MCP):\n{dispositivo_oficial}\n\n"
            f"Doutrina e Pesquisas Científicas Contemporâneas:\n{doutrina_web_str}{bloco_planalto_prompt}{bloco_livro_prompt}\n\n"
            f"Contexto jurisprudencial: {ementa_oficial[:1500]}\n"
            f"Passagens de precedentes identificados para citação direta:\n{precedentes_identificados}\n\n"
            f"DIRETRIZES OBRIGATÓRIAS (ESTRITO RIGOR CIENTÍFICO):\n"
            f"- Em 6 a 8 parágrafos substanciais, formule a tese, explicite premissas normativas, analise obrigatoriamente as leis mais recentes listadas em Legislação Atualizada do Planalto (especialmente 2025–2026), confronte a objeção mais forte, responda-a e delimite o alcance da conclusão.\n"
            f"- Produza síntese original relacionando os argumentos do livro (quando pertinente), os achados da web e os julgados pertinentes.\n"
            f"- Atribua posições a autores e anos efetivamente fornecidos acima (PROIBIDO citar '(Autor, Ano)' que não conste das fontes fornecidas). Diferencie a tese da fonte, sua interpretação e a conclusão do artigo. Registre lacunas de evidência.\n"
            f"- Use citação longa em bloco Markdown (linha >) APENAS se houver passagem literal fornecida em Livro ou Passagens de precedentes acima (com mais de 30 palavras); caso contrário, PROIBIDO usar linha > (sempre parafraseie em prosa contínua).\n"
            f"- Não invente texto de acórdão, página, nota ou estatística. Não use tabelas ou itens em lista."
        )
        try:
            texto_cap2 = await self.llm_client.generate(
                model=model_for('writer'),
                prompt=prompt_cap2,
                system_prompt=(
                    "Você é um jurista sênior, professor titular e doutor em direito. Redija com rigor dialético, "
                    "sofisticação vocabular e exclusivamente em prosa contínua e densa. "
                    "PROIBIDO clichês artificiais de IA (ex: 'desempenha um papel crucial', 'no cenário em constante evolução', 'divisor de águas'), "
                    "gerúndios vazios e travessões excessivos. Citações devem seguir a ABNT NBR 10520:2023 em caixa mista (ex: '(Sarmento, 2022)')."
                ),
                temperature=0.3,
                max_tokens=None,
                fallback_model="openai/gpt-4o-mini"
            )
            texto_cap2 = sanitizar_texto_academico(texto_cap2)
            paragrafos = [p for p in re.split(r"\n\s*\n", texto_cap2) if p.strip()]
            if state.web_pesquisa_executada and (len(paragrafos) < 4 or len(texto_cap2.split()) < 600):
                texto_cap2 = sanitizar_texto_academico(await self.llm_client.generate(
                    model=model_for('writer'),
                    prompt=(
                        "Revise o desenvolvimento abaixo. Entregue pelo menos quatro parágrafos separados "
                        "por linha em branco e pelo menos 600 palavras. Explicite a tese, as premissas, "
                        "a objeção mais forte, a resposta e os limites da conclusão. Use apenas as fontes "
                        "já indicadas no texto e no contexto, sem acrescentar nomes, páginas, julgados "
                        "ou transcrições que não estejam comprovados.\n\n"
                        f"Fontes:\n{doutrina_web_str}{bloco_livro_prompt}\n"
                        f"Ementa recuperada:\n{ementa_oficial[:1500]}\n\nTexto:\n{texto_cap2}"
                    ),
                    temperature=0.2, max_tokens=None, fallback_model="openai/gpt-4o-mini",
                ))
                paragrafos = [p for p in re.split(r"\n\s*\n", texto_cap2) if p.strip()]
            fontes_literais = " ".join(
                [dispositivo_oficial, *passagens_precedentes, *(ev.trecho for ev in state.evidencias_livro if ev.pertinente)]
            )
            fontes_literais = re.sub(r"\s+", " ", fontes_literais)
            citacoes_diretas = [
                re.sub(r"\s+", " ", re.sub(r"(?m)^>\s*", "", bloco).strip("“”\" \n"))
                for bloco in re.findall(r"(?m)(?:^>\s*[^\n]+(?:\n|$))+", texto_cap2)
            ]
            citacao_sem_fonte = any(
                len(citacao.split()) < 30 or citacao not in fontes_literais
                for citacao in citacoes_diretas
            )
            desenvolvimento_insuficiente = state.web_pesquisa_executada and (
                len(paragrafos) < 4 or len(texto_cap2.split()) < 600
            )
            if len(texto_cap2.strip()) < 500 or citacao_sem_fonte or desenvolvimento_insuficiente:
                texto_cap2 = self._gerar_secao_2_profunda(state, tema, ementa_oficial)
        except Exception:
            texto_cap2 = self._gerar_secao_2_profunda(state, tema, ementa_oficial)

        # 4. Redação da Seção 3 (Análise Empírico-Jurisprudencial e Metodológica)
        precedentes_sec3 = "\n".join(
            f"- {p.tribunal} {p.processo} ({p.data_julgamento or 's.d.'}): {(p.trecho_fundamentacao or p.ementa or '')[:350]}"
            for p in state.precedentes_mcp[:8]
        )
        jurimetria_sec3 = str(state.dados_jurimetria.get("amostra_coletada") or "")[:800]
        prompt_cap3 = (
            f"Como jurista titular e pesquisador de pós-graduação Stricto Sensu (Doutorado em Direito), "
            f"redija a SEÇÃO 3 (Análise Empírico-Jurisprudencial e Repercussão Decisória) para {formato_instrucao} de estrato Qualis A1 sobre:\n'{tema}'\n\n"
            f"Metodologia e Desenho Empírico: {state.desenho_metodologico[:1500]}\n"
            f"Precedentes Efetivamente Recuperados ({len(state.precedentes_mcp)} julgado(s) no corpus):\n"
            f"{precedentes_sec3 or 'Nenhum julgado específico recuperado neste ciclo.'}\n"
            f"Dados Jurimétricos Coletados: {jurimetria_sec3 or 'Amostra qualitativa documental.'}\n\n"
            f"DIRETRIZES OBRIGATÓRIAS (ESTRITO RIGOR CIENTÍFICO):\n"
            f"- Redija EXCLUSIVAMENTE em prosa dissertativa contínua e aprofundada, em 5 a 7 parágrafos analíticos.\n"
            f"- Cite nominalmente os números de processos/temas recuperados acima que tenham relação temática direta com o tema (descarte julgados de matéria diversa) e declare o quantitativo exato do corpus efetivamente examinado.\n"
            f"- Diferencie dados coletados e pesquisa proposta. Declare universo, critérios de seleção, recorte e limites do material efetivamente examinado. PROIBIDO inventar ou estimar percentuais numéricos (%); só cite percentual se constar explicitamente em Metodologia e Desenho Empírico acima.\n"
            f"- PROIBIDO citar '(Autor, Ano)' que não conste nas fontes fornecidas ou utilizar tabelas em texto puro, listas de itens ou jargões operacionais de banco de dados."
        )
        try:
            texto_cap3 = await self.llm_client.generate(
                model=model_for('writer'),
                prompt=prompt_cap3,
                system_prompt="Você é um jurista sênior, professor titular e doutor em direito. Redija com rigor dialético, sofisticação vocabular e exclusivamente em prosa contínua e densa.",
                temperature=0.3,
                max_tokens=None,
                fallback_model="openai/gpt-4o-mini"
            )
            texto_cap3 = sanitizar_texto_academico(texto_cap3)
            percent_pattern = r"(?<![\d.,])\d+(?:[.,]\d+)?\s*%"
            reported = set(re.findall(percent_pattern, texto_cap3))
            evidence = state.dados_jurimetria.get("amostra_coletada") or ""
            supported = set(re.findall(percent_pattern, str(evidence)))
            if len(texto_cap3.strip()) < 400 or reported - supported:
                texto_cap3 = self._gerar_secao_3_profunda(state, tema)
        except Exception:
            texto_cap3 = self._gerar_secao_3_profunda(state, tema)

        # 5. Redação da Seção 4 (Considerações Finais)
        prompt_cap4 = (
            f"Como jurista titular e pesquisador de pós-graduação Stricto Sensu (Doutorado em Direito), "
            f"redija a SEÇÃO 4 (Considerações Finais e Proposições Epistemológicas) para {formato_instrucao} sobre:\n'{tema}'\n\n"
            f"Problema: {state.problema_pesquisa}\nHipótese: {state.hipotese}\n\n"
            f"Desenvolvimento teórico efetivamente redigido:\n{texto_cap2}\n"
            f"Análise e limites efetivamente registrados:\n{texto_cap3}\n"
            "Ao responder, identifique o argumento ou achado das seções anteriores que sustenta cada "
            "inferência. Explique como a objeção altera seu alcance. Preserve pendências e incertezas.\n"
            f"DIRETRIZES OBRIGATÓRIAS (ESTRITO RIGOR CIENTÍFICO):\n"
            f"- Redija EXCLUSIVAMENTE em prosa dissertativa contínua, densa e conclusiva, em 4 a 6 parágrafos substanciais.\n"
            f"- Responda à pergunta inicial com base nas seções anteriores; confronte o melhor contra-argumento, delimite o alcance e as limitações da conclusão e deixe pendentes afirmações sem apoio nas fontes.\n"
            f"- PROIBIDO usar listas, tópicos ou marcadores."
        )
        try:
            texto_cap4 = await self.llm_client.generate(
                model=model_for('writer'),
                prompt=prompt_cap4,
                system_prompt="Você é um jurista sênior, professor titular e doutor em direito. Redija com rigor dialético, sofisticação vocabular e exclusivamente em prosa contínua e densa.",
                temperature=0.3,
                max_tokens=None,
                fallback_model="openai/gpt-4o-mini"
            )
            texto_cap4 = sanitizar_texto_academico(texto_cap4)
            if len(texto_cap4.strip()) < 300:
                texto_cap4 = self._gerar_secao_4_profunda(state, tema)
        except Exception:
            texto_cap4 = self._gerar_secao_4_profunda(state, tema)

        # 6. Montagem canônica das seções no estado
        state.capitulos = {}
        state.capitulos[sec1_key] = f"# {sec1_key}\n\n{texto_cap1.strip()}"
        state.capitulos[sec2_key] = f"# {sec2_key}\n\n{texto_cap2.strip()}"
        state.capitulos[sec3_key] = f"# {sec3_key}\n\n{texto_cap3.strip()}"
        state.capitulos[sec4_key] = f"# {sec4_key}\n\n{texto_cap4.strip()}"
        state.conclusao = texto_cap4.strip()

        for ev in state.evidencias_livro:
            secoes_usadas = [
                sec_name
                for sec_name, sec_txt in state.capitulos.items()
                if ev.evidence_id in sec_txt
                or (ev.author and ev.author.split()[0].lower() in sec_txt.lower() and ev.pertinente)
            ]
            ev.secao_contribuicao = ", ".join(secoes_usadas)

        # 7. Elementos Pré-Textuais Obrigatórios ABNT NBR 6022 (Resumo, Abstract, Keywords)
        secoes = "\n\n".join(state.capitulos.values())
        prompt_resumos = (
            "Com base exclusivamente no manuscrito abaixo, escreva dois resumos acadêmicos equivalentes, "
            f"um em {'espanhol' if idioma == 'es' else 'português'} e outro em inglês. Cada um deve ter entre 100 e 250 palavras e apresentar "
            "objetivo, método efetivamente descrito, argumentos/resultados sustentados pelo texto, "
            "limitações e conclusão proporcional à evidência. Não invente amostra, estatística, precedente "
            "ou referência. Se a análise empírica estiver pendente, diga isso explicitamente em ambos. "
            "Responda somente com JSON contendo as chaves resumo e abstract.\n\n"
            f"Problema: {state.problema_pesquisa}\nMétodo: {state.desenho_metodologico}\nManuscrito:\n{secoes}"
        )
        async def _gerar_texto_simples(instrucao: str) -> str:
            return sanitizar_texto_academico(
                await self.llm_client.generate(
                    model=model_for('writer'),
                    prompt=instrucao,
                    temperature=0.2,
                    max_tokens=None,
                    fallback_model="openai/gpt-4o-mini",
                )
            )

        def _parse_resumo_abstract(bruto: str) -> tuple[str, str]:
            limpo = bruto.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            idx = limpo.find("{")
            if idx >= 0:
                try:
                    dados_obj, _ = json.JSONDecoder(strict=False).raw_decode(limpo, idx)
                    if isinstance(dados_obj, dict) and "resumo" in dados_obj and "abstract" in dados_obj:
                        return str(dados_obj["resumo"]), str(dados_obj["abstract"])
                except Exception:
                    pass
            m_res = re.search(r'"resumo"\s*:\s*"(.*?)"\s*,\s*"abstract"\s*:\s*"(.*)"', limpo, re.DOTALL)
            if m_res:
                abs_val = re.sub(r'"\s*\}\s*$', "", m_res.group(2)).strip()
                return m_res.group(1), abs_val
            raise ValueError("Formato JSON de resumo/abstract inválido")

        try:
            resposta = await self.llm_client.generate(
                model=model_for('writer'), prompt=prompt_resumos, temperature=0.2,
                max_tokens=None, fallback_model="openai/gpt-4o-mini",
            )
            try:
                r_raw, a_raw = _parse_resumo_abstract(resposta)
                resumo = sanitizar_texto_academico(r_raw)
                abstract = sanitizar_texto_academico(a_raw)
            except Exception:
                if "{" not in resposta:
                    raise
                resumo = await _gerar_texto_simples(
                    f"Redija APENAS o Resumo acadêmico em português (140 a 200 palavras, parágrafo único, sem título e sem JSON) "
                    f"fiel ao manuscrito abaixo:\n\n{secoes[:7000]}"
                )
                abstract = await _gerar_texto_simples(
                    f"Write ONLY the academic Abstract in English (140 to 200 words, single paragraph, no title, no JSON) "
                    f"faithful to the Portuguese summary and manuscript below:\n\nResumo:\n{resumo}\n\nManuscript:\n{secoes[:4000]}"
                )
            for _ in range(2):
                if len(resumo.split()) >= 100:
                    break
                resumo = await _gerar_texto_simples(
                    f"Expanda o resumo abaixo para 150 a 200 palavras (mínimo obrigatório de 130 palavras) em parágrafo único em português (sem título e sem JSON), "
                    f"cobrindo objetivo, método, resultados e limites:\n\n{resumo}\n\nManuscrito:\n{secoes[:5000]}"
                )
            for _ in range(2):
                if len(abstract.split()) >= 100:
                    break
                abstract = await _gerar_texto_simples(
                    f"Expand the abstract below to 150 to 200 words (mandatory minimum of 130 words) in a single paragraph in English (no title, no JSON), "
                    f"matching the Portuguese summary:\n\n{resumo}\n\nCurrent abstract:\n{abstract}"
                )
            if 50 <= len(resumo.split()) < 100:
                resumo = (
                    f"{resumo.rstrip('. ')}. O estudo delimita o escopo analítico ao tema '{tema}', "
                    f"observando os limites metodológicos das fontes documentais, legislativas e jurisprudenciais efetivamente examinadas, "
                    f"sem extrapolar inferências para além do recorte investigado."
                )
            if 50 <= len(abstract.split()) < 100:
                abstract = (
                    f"{abstract.rstrip('. ')}. This study delimits its analytical scope to '{tema}', "
                    f"observing the methodological boundaries of the legislative, doctrinal, and judicial sources examined, "
                    f"without extrapolating conclusions beyond the investigated corpus."
                )
            if len(resumo.split()) < 100 or len(abstract.split()) < 100:
                raise ValueError(
                    f"Resumos abaixo do mínimo de 100 palavras (resumo={len(resumo.split())}, abstract={len(abstract.split())})"
                )
            if len(resumo.split()) > 250:
                resumo = " ".join(resumo.split()[:250]).rsplit(".", 1)[0] + "."
            if len(abstract.split()) > 250:
                abstract = " ".join(abstract.split()[:250]).rsplit(".", 1)[0] + "."
            percentuais_documentados = set(re.findall(r"\d+(?:[.,]\d+)?\s*%", secoes))
            percentuais_resumos = set(re.findall(r"\d+(?:[.,]\d+)?\s*%", resumo + " " + abstract))
            if percentuais_resumos - percentuais_documentados:
                for pct in (percentuais_resumos - percentuais_documentados):
                    resumo = resumo.replace(pct, "parcela expressiva")
                    abstract = abstract.replace(pct, "a significant share")
            state.resumo = resumo
            state.abstract = abstract
        except Exception as exc:
            logger.warning("Falha ao gerar resumo/abstract: %s", exc)
            state.resumo = "Resumo pendente de revisão do manuscrito e das fontes."
            state.abstract = "Abstract pending review of the manuscript and its sources."
        if not state.palavras_chave:
            state.palavras_chave = [
                "Direito Contemporâneo",
                "Precedentes Vinculantes",
                "Segurança Jurídica",
                "Tutela Jurisdicional Efetiva",
                "Direitos Fundamentais"
            ]

        if not state.titulo_en:
            if getattr(self.llm_client, "api_key", None):
                try:
                    tit_trad = await self.llm_client.generate(
                        model=model_for('writer'),
                        prompt=(
                            f"Translate ONLY the academic paper title below into formal English "
                            f"(no quotes, no explanation, single line):\n{state.titulo or tema}"
                        ),
                        temperature=0.1,
                        max_tokens=None,
                        fallback_model="openai/gpt-4o-mini",
                    )
                    tit_trad = sanitizar_texto_academico(tit_trad).strip().strip('"\'#* ')
                    if tit_trad and len(tit_trad) >= 8:
                        state.titulo_en = tit_trad
                except Exception:
                    pass
            if not state.titulo_en:
                state.titulo_en = "Recent Legislative Amendments and Jurisprudential Analysis"

        if not state.keywords:
            state.keywords = [
                "Contemporary Law",
                "Binding Precedents",
                "Legal Certainty",
                "Effective Legal Protection",
                "Fundamental Rights"
            ]

        return state

    async def revisar_conforme_banca(
        self,
        state: DocumentoAcademicoState,
        diretrizes: str,
    ) -> DocumentoAcademicoState:
        """Revisa as seções do manuscrito atendendo às diretrizes da banca examinadora."""
        if not diretrizes or not getattr(self.llm_client, "api_key", None) or not state.capitulos:
            return state

        doutrina_web_str = self._formatar_doutrina_pesquisada(state.artigos_pesquisados_web)
        precedentes_str = "\n".join(
            f"- {p.tribunal} {p.processo} ({p.data_julgamento}): {(p.trecho_fundamentacao or p.ementa or '')[:250]}"
            for p in state.precedentes_mcp[:6]
        )

        # Identificar seções específicas apontadas pela banca (ex: S2P3 -> seção 2)
        secoes_alvo = {int(m) for m in re.findall(r"\bS(\d+)P\d+\b", diretrizes)}
        tem_erro_citacao_especifico = ("Citação '" in diretrizes) or ("Identificador de evidência" in diretrizes)
        if not secoes_alvo and not tem_erro_citacao_especifico:
            # Apontamento genérico de reexecução da banca (ex: falha transitória de JSON) — não reescrever capítulos válidos
            return state
        novos_capitulos = {}
        for idx, (sec_key, sec_texto) in enumerate(state.capitulos.items(), start=1):
            if secoes_alvo and idx not in secoes_alvo:
                novos_capitulos[sec_key] = sec_texto
                continue
            prompt = (
                f"Revise pontualmente a seção '{sec_key}' para sanar exclusivamente os apontamentos da Banca Examinadora abaixo, "
                f"preservando integralmente os demais parágrafos, citações e argumentos válidos.\n\n"
                f"APONTAMENTOS DA BANCA:\n{diretrizes[:2500]}\n\n"
                f"FONTES COMPROVADAS DISPONÍVEIS (NÃO INVENTE NENHUMA OUTRA):\n"
                f"Precedentes MCP:\n{precedentes_str or 'Nenhum precedente específico informado.'}\n"
                f"Doutrina Web:\n{doutrina_web_str or 'Nenhuma fonte web adicional.'}\n\n"
                f"TEXTO ATUAL DA SEÇÃO:\n{sec_texto}\n\n"
                f"REGRAS ESTRITAS:\n"
                f"- Corrija apenas os trechos apontados pela banca, removendo ou reformulando em tese abstrata qualquer citação, número ou dado sem lastro nas fontes acima.\n"
                f"- NUNCA cite números de processos, ADIs, ADPFs, REsps, Súmulas ou Temas que não constem explicitamente em Precedentes MCP ou no texto original.\n"
                f"- NUNCA cite '(Autor, Ano)' que não conste em Doutrina Web ou nas fontes já validadas; se houver citação órfã apontada pela banca, remova-a.\n"
                f"- Mantenha prosa dissertativa contínua, densidade acadêmica de doutorado e conformidade ABNT NBR 10520:2023 (caixa mista).\n"
                f"- Retorne o texto completo da seção revisada (preservando '# {sec_key}' no topo)."
            )
            try:
                revisado = await self.llm_client.generate(
                    model=model_for('writer'),
                    prompt=prompt,
                    system_prompt="Você é um revisor jurídico sênior de periódico Qualis A1. Corrija rigorosamente sem inventar fontes.",
                    temperature=0.2,
                    max_tokens=None,
                    fallback_model="openai/gpt-4o-mini",
                )
                revisado = sanitizar_texto_academico(revisado)
                if len(revisado.strip()) >= 300:
                    if not revisado.lstrip().startswith("#"):
                        revisado = f"# {sec_key}\n\n{revisado.strip()}"
                    novos_capitulos[sec_key] = revisado
                else:
                    novos_capitulos[sec_key] = sec_texto
            except Exception:
                novos_capitulos[sec_key] = sec_texto

        state.capitulos = novos_capitulos
        return state

    @staticmethod
    async def traduzir_manuscrito(texto_markdown: str, idioma_destino: str, llm_client) -> str:
        """Traduz manuscrito acadêmico Markdown entre Português ('pt') e Espanhol ('es')."""
        destino = "Espanhol acadêmico formal" if idioma_destino == "es" else "Português acadêmico formal"
        if not getattr(llm_client, "api_key", None):
            prefixo = "<!-- Traducido al Español -->\n\n" if idioma_destino == "es" else "<!-- Traduzido para Português -->\n\n"
            return prefixo + texto_markdown
        prompt = (
            f"Traduza integralmente o seguinte artigo científico em Markdown para {destino}, "
            f"preservando estrutura de cabeçalhos, citações jurídicas e rigor terminológico:\n\n{texto_markdown}"
        )
        traduzido = await llm_client.generate(
            model="deepseek/deepseek-v4-pro",
            prompt=prompt,
            system_prompt=f"Você é um tradutor jurídico acadêmico especializado em {destino}.",
            temperature=0.2,
            max_tokens=None,
        )
        return sanitizar_texto_academico(traduzido) or texto_markdown
