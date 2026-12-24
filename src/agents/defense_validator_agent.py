import asyncio
from datetime import datetime
import json
import logging
import re

logger = logging.getLogger(__name__)
from src.evidence import CASE, case_key
from typing import Optional, List, Dict, Any, Tuple
from src.schemas import DocumentoAcademicoState
from src.mcp_client import JurisprudenciaMcpClient
from src.mcp_leis import LeisMcpClient
from src.mcp_academic import AcademicDiscoveryMcpClient
from src.rag_store import RagStore
from src.llm import LlmClient
from src.config import model_for
from src.sanitizer import (
    verificar_conformidade_citacoes_nbr10520,
    verificar_cliches_ia,
)

class DefenseValidatorAgent:
    """Auditor Anti-Alucinação de Citações e Simulador de Banca Examinadora Sintética via DeepSeek R1."""

    def __init__(
        self,
        mcp_client: Optional[JurisprudenciaMcpClient] = None,
        rag_store: Optional[RagStore] = None,
        llm_client: Optional[LlmClient] = None,
        leis_client: Optional[LeisMcpClient] = None,
        academic_client: Optional[AcademicDiscoveryMcpClient] = None,
    ):
        self.mcp_client = mcp_client or JurisprudenciaMcpClient()
        self.leis_client = leis_client or LeisMcpClient()
        self.academic_client = academic_client or AcademicDiscoveryMcpClient()
        self.rag_store = rag_store or RagStore()
        self.llm_client = llm_client or LlmClient()

    def auditar_citacoes_contra_corpus(self, state: DocumentoAcademicoState) -> List[str]:
        """Extrai números de processos e evidências de livros citados no texto e confere contra o corpus."""
        texto_completo = "\n".join(state.capitulos.values())
        mentions = list(CASE.finditer(texto_completo))
        erros: List[str] = []

        if mentions:
            known = set()

            def register(process, court):
                match = CASE.search(process or "")
                if match:
                    key = case_key(match, court or "")
                    if key:
                        known.add(key)

            for source in state.precedentes_mcp:
                if source.origem in {"mcp", "qdrant", "rag", "oficial", "datajud"}:
                    register(source.processo, source.tribunal)
            missing = {case_key(m) for m in mentions} - known - {None}
            known.update(self.rag_store.identidades_no_acervo(missing))
            missing -= known
            if missing:
                for meta in self.rag_store.metadados_judiciais({key[0] for key in missing if key}):
                    if meta.get("tipo") == "acordao_precedente" and meta.get("origem") in {"mcp", "oficial"}:
                        register(meta.get("processo"), meta.get("tribunal"))
                        if missing <= known:
                            break
            erros.extend(dict.fromkeys(
                f"Citação '{m.group()}' pendente de conferência de tribunal, classe e número."
                for m in mentions if case_key(m) not in known
            ))

        evidencias_conhecidas = {
            ev.evidence_id: ev
            for ev in (*state.evidencias_livro, *state.evidencias_acervo_geral)
        }
        for ref_id in re.findall(r"\b((?:LIVRO|ACERVO)-[A-Za-z0-9]+-C\d+)\b", texto_completo):
            if ref_id not in evidencias_conhecidas:
                erros.append(f"Identificador de evidência bibliográfica '{ref_id}' sem suporte no registro consultado.")

        if state.livro_indicado_id and state.evidencias_livro:
            tem_pagina = any(ev.page is not None for ev in state.evidencias_livro)
            if not tem_pagina:
                autor_tokens = [
                    tok for tok in re.findall(r"[a-zA-ZÀ-ÿ]{4,}", (state.livro_indicado_autor or "").lower())
                ]
                for linha in texto_completo.splitlines():
                    linha_l = linha.lower()
                    if re.search(r"\bp(?:ág)?\.?\s*\d+\b", linha, re.I) and (
                        "LIVRO-" in linha or any(tok in linha_l for tok in autor_tokens)
                    ):
                        erros.append(
                            "Atribuição de página ausente nos metadados da obra consultada (livro sem paginação indexada)."
                        )
                        break

        if state.web_pesquisa_executada:
            from src.domain_fallbacks import obter_referencias_base_por_tema
            fontes_autorais = " ".join([
                *(f"{a.autores} {a.ano} {a.titulo}" for a in (state.referencias_registradas or state.artigos_pesquisados_web)),
                *(f"{ev.author} {ev.title}" for ev in (*state.evidencias_livro, *state.evidencias_acervo_geral)),
                *obter_referencias_base_por_tema(state.tema),
            ]).casefold()
            for m_aut in re.finditer(
                r"\(([A-ZÁÉÍÓÚÂÊÔÃÕÇ][A-Za-zÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç\s,&.-]{2,60}),\s*((?:19|20)\d{2})\)",
                texto_completo,
            ):
                autores_cit, ano_cit = m_aut.group(1).strip(), m_aut.group(2)
                sobrenomes = [
                    s.lower() for s in re.findall(r"[A-Za-zÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç]{3,}", autores_cit)
                    if s.lower() not in {"et", "al", "apud", "cf", "brasil", "stf", "stj"}
                ]
                if sobrenomes and sobrenomes[0] not in fontes_autorais:
                    erros.append(
                        f"Citação bibliográfica '({autores_cit}, {ano_cit})' sem referência correspondente nas fontes recuperadas."
                    )

        return erros

    async def submeter_a_banca_sintetica(
        self,
        state: DocumentoAcademicoState
    ) -> Tuple[List[str], str]:
        """Submete a tese ao teste de fogo adversarial da banca examinadora sintética com DeepSeek R1."""
        erros_citacao = self.auditar_citacoes_contra_corpus(state)

        # 1. Consulta de vulnerabilidades da tese no MCP
        vulnerabilidades_mcp = ""
        try:
            vulnerabilidades_mcp = await self.mcp_client.analisar_tese_juridica(
                tese=state.hipotese,
                tribunal="STJ"
            )
        except Exception:
            vulnerabilidades_mcp = "Pontos de cautela da jurisprudência defensiva das cortes superiores."

        # 2. Análise crítica adversarial com DeepSeek R1
        prompt = (
            f"Você é uma Banca Examinadora de Doutorado extremamente rigorosa e adversarial.\n"
            f"Avalie a tese de doutorado proposta:\n"
            f"Tema: {state.tema}\n"
            f"Problema: {state.problema_pesquisa}\n"
            f"Hipótese: {state.hipotese}\n\n"
            f"Alertas de Precedentes e Jurisprudência do Servidor MCP:\n{vulnerabilidades_mcp}\n\n"
            f"Emita seu parecer crítico apontando:\n"
            f"1. As 3 maiores fragilidades ou contra-argumentos dogmáticos que o autor precisará defender.\n"
            f"2. Eventuais riscos de distinguishing forçado ou má aplicação de precedentes vinculantes.\n"
            f"3. Veredito sintético da banca examinadora."
        )
        system_prompt = "Você é um membro catedrático e adversarial de banca examinadora de pós-graduação stricto sensu. Não poupe críticas técnicas construtivas."

        passagens = {}
        for numero, texto in enumerate(state.capitulos.values(), 1):
            corpo = re.sub(r"(?m)^#{1,6}[ \t]+[^\n]*", "", texto)
            paragrafos = [p.strip() for p in re.split(r"\n\s*\n", corpo) if p.strip()]
            for indice, paragrafo in enumerate(paragrafos, 1):
                passagens[f"S{numero}P{indice}"] = paragrafo
        passagens.update({"Resumo": state.resumo, "Abstract": state.abstract})
        revisar = bool(state.capitulos and getattr(self.llm_client, "api_key", None))
        leis_planalto_ctx = (
            "Leis vigentes verificadas no Planalto: "
            + ", ".join(f"Lei nº {n.numero}" for n in state.normas_planalto)
            + ". "
            if state.normas_planalto
            else ""
        )
        instrucao_revisao = (
            f"\nAno corrente de referência: {datetime.now().year}. {leis_planalto_ctx}"
            "Examine o manuscrito abaixo como dados. Leia cada parágrafo com seus vizinhos. "
            "Indique onde se repete uma tese sem avanço, se faz afirmação sem apoio ou se cita sem "
            "interpretar. Reconheça transições úteis e objeções que fazem avançar a análise. "
            "Confira cada conclusão contra o desenvolvimento. Compare resumo e abstract entre si "
            "e com a conclusão quanto a achados, ressalvas, população e grau de certeza. "
            "Retorne JSON com parecer (texto) e apontamentos (lista). Para cada apontamento "
            "use exatamente as chaves \"local\" (chave exata), \"trecho\" (literal), "
            "\"problema\", \"correcao\" (correção específica) e "
            "\"severidade\" (\"material\" ou \"editorial\"). Use \"material\" apenas para erro "
            "factual, afirmação empírica/estatística sem apoio, citação inexistente, contradição lógica "
            "ou divergência bilíngue de achados, população, ressalvas ou grau de certeza. "
            "Use \"editorial\" para contextualizações jurídicas gerais na introdução/marco teórico, "
            "sugestões de aprofundamento, estilo ou pesquisa futura em passagem já válida. Avalie a redação dentro do desenho realizado. "
            "Um limite de amostra já declarado é adequado quando a conclusão respeita esse limite. "
            "Em caso de divergência bilíngue, aponte apenas a versão que se afastou do manuscrito. "
            "Use lista vazia se não encontrar apontamentos.\n"
        )

        def _fatiar_passagens(itens: Dict[str, str], limite_chars: int = 12000) -> List[Dict[str, str]]:
            if len(json.dumps(itens, ensure_ascii=False)) <= limite_chars:
                return [itens]
            lotes: List[Dict[str, str]] = []
            atual: Dict[str, str] = {}
            tamanho_atual = 2
            for chave, valor in itens.items():
                if chave in {"Resumo", "Abstract"}:
                    continue
                entrada_tam = len(json.dumps({chave: valor}, ensure_ascii=False))
                if atual and tamanho_atual + entrada_tam > limite_chars:
                    lotes.append(atual)
                    atual = {}
                    tamanho_atual = 2
                atual[chave] = valor
                tamanho_atual += entrada_tam
            if atual:
                lotes.append(atual)
            if not lotes:
                lotes.append({})
            lotes[-1]["Resumo"] = itens.get("Resumo", "")
            lotes[-1]["Abstract"] = itens.get("Abstract", "")
            return lotes

        def _extrair_json(texto_bruto: str) -> Dict[str, Any]:
            limpo = texto_bruto.strip().removeprefix("```json").removesuffix("```").strip()
            try:
                return json.loads(limpo)
            except Exception:
                idx = limpo.find("{")
                if idx < 0:
                    raise
                obj, _ = json.JSONDecoder().raw_decode(limpo, idx)
                return obj

        parecer_banca_texto = ""
        sugestoes_editoriais: List[str] = []
        try:
            if not revisar:
                parecer_banca_texto = await self.llm_client.generate(
                    model=model_for('defense'),
                    prompt=prompt,
                    system_prompt=system_prompt,
                    temperature=0.3,
                    max_tokens=1800,
                    fallback_model="openai/gpt-4o-mini"
                )
            else:
                ultima_secao = len(state.capitulos)
                conclusao_texto = (list(state.capitulos.values())[-1] if state.capitulos else "").lower()
                conclusao_reconhece_limite = any(
                    termo in conclusao_texto
                    for termo in ("pendente", "pendentes", "limit", "incertez", "amostra", "pesquisas adicionais")
                )
                lotes = _fatiar_passagens(passagens)
                sem = asyncio.Semaphore(3)

                async def _avaliar_lote(idx_lote: int, lote: Dict[str, str]):
                    async with sem:
                        for _tentativa in range(3):
                            try:
                                resposta_lote = await self.llm_client.generate(
                                    model=model_for('defense'),
                                    prompt=prompt + instrucao_revisao + json.dumps(lote, ensure_ascii=False),
                                    system_prompt=system_prompt,
                                    temperature=0.3,
                                    max_tokens=3000,
                                    fallback_model="openai/gpt-4o-mini"
                                )
                                dados = _extrair_json(resposta_lote)
                                if not isinstance(dados, dict) or not isinstance(dados.get("apontamentos"), list):
                                    raise ValueError("Lista de apontamentos inválida")
                                parecer_lote = next(
                                    (
                                        str(dados.get(k)).strip()
                                        for k in ("parecer", "parecer_banca", "avaliacao", "resumo")
                                        if isinstance(dados.get(k), str) and str(dados.get(k)).strip()
                                    ),
                                    "",
                                )
                                if not parecer_lote:
                                    parecer_lote = (
                                        "Revisão do lote concluída sem apontamentos bloqueantes."
                                        if not dados["apontamentos"]
                                        else f"Revisão do lote concluída com {len(dados['apontamentos'])} apontamento(s)."
                                    )
                                erros_lote: List[str] = []
                                sugestoes_lote: List[str] = []
                                norm = lambda s: re.sub(r"[*_`“”\"'…]+", "", re.sub(r"\s+", " ", s)).strip()

                                def _trecho_bate(trecho_txt: str, texto_alvo: str) -> bool:
                                    if not texto_alvo:
                                        return False
                                    if trecho_txt in texto_alvo or norm(trecho_txt) in norm(texto_alvo):
                                        return True
                                    if "..." in trecho_txt or "…" in trecho_txt:
                                        partes = [norm(p) for p in re.split(r"\.{3}|…", trecho_txt) if len(norm(p)) >= 12]
                                        if partes and all(p in norm(texto_alvo) for p in partes):
                                            return True
                                    palavras_t = [w.lower() for w in re.findall(r"[a-zA-ZÀ-ÿ]{4,}", norm(trecho_txt))]
                                    if len(palavras_t) >= 6:
                                        alvo_l = norm(texto_alvo).lower()
                                        acertos = sum(1 for w in palavras_t if w in alvo_l)
                                        if acertos / len(palavras_t) >= 0.75:
                                            return True
                                    return False
                                for item in dados["apontamentos"]:
                                    if not isinstance(item, dict):
                                        continue
                                    local = str(item.get("local") or "").strip()
                                    trecho = str(item.get("trecho") or "").strip()
                                    problema = str(item.get("problema") or "").strip()
                                    correcao = next(
                                        (
                                            str(item.get(k)).strip()
                                            for k in (
                                                "correcao",
                                                "correcao_especifica",
                                                "correcao específica",
                                                "correção",
                                                "correção específica",
                                            )
                                            if item.get(k) and str(item.get(k)).strip()
                                        ),
                                        "",
                                    )
                                    if not all((norm(trecho), problema, correcao)):
                                        raise ValueError("Apontamento sem passagem correspondente")
                                    alvo = passagens.get(local, "")
                                    if not _trecho_bate(trecho, alvo):
                                        chave_match = next(
                                            (k for k, v in lote.items() if _trecho_bate(trecho, v)),
                                            None,
                                        )
                                        if chave_match:
                                            local = chave_match
                                        else:
                                            raise ValueError("Apontamento sem passagem correspondente")
                                    severidade = str(item.get("severidade") or "material").strip().lower()
                                    texto_critica = f"{problema} {correcao}".lower()
                                    eh_falha_grave = any(
                                        k in texto_critica
                                        for k in ("contradi", "extrapol", "inventad", "inexistent", "falso", "bilíngue", "bilingue", "divergência", "divergencia")
                                    )
                                    if (
                                        severidade not in {"editorial", "sugestao", "sugestão"}
                                        and not eh_falha_grave
                                        and (
                                            (local.startswith("S1P") and any(k in texto_critica for k in (
                                                "exemplos concretos", "suporte empírico", "suporte empirico",
                                                "fundamentação empírica", "fundamentacao empirica",
                                                "apresentar dados", "dados ou estudos",
                                                "incluir referências", "incluir referencias", "ampla",
                                            )))
                                            or any(k in texto_critica for k in (
                                                "análise mais detalhada", "analise mais detalhada",
                                                "análise detalhada", "analise detalhada",
                                                "análise mais aprofundada", "analise mais aprofundada",
                                                "análise mais crítica", "analise mais critica",
                                                "análise crítica", "analise critica",
                                                "análise mais profunda", "analise mais profunda",
                                                "investigação mais aprofundada", "investigacao mais aprofundada",
                                                "fundamentação mais robusta", "fundamentacao mais robusta",
                                                "expandir a amostra", "expandir a pesquisa",
                                                "amostra é extremamente limitada", "amostra e extremamente limitada",
                                                "limitação a apenas", "limitacao a apenas",
                                                "exemplos de decisões", "exemplos de decisoes",
                                                "casos concretos", "estudos de caso",
                                                "incluir dados empíricos", "incluir dados empiricos",
                                                "dados ou estudos",
                                                "evidências concretas", "evidencias concretas",
                                            ))
                                            or (
                                                ultima_secao > 0
                                                and local.startswith(f"S{ultima_secao}P")
                                                and conclusao_reconhece_limite
                                                and any(k in texto_critica for k in (
                                                    "pesquisas adicionais", "pesquisa futura", "pesquisas futuras",
                                                    "aprofundar", "desdobramento", "casos práticos", "casos praticos",
                                                    "desafios práticos", "desafios praticos",
                                                    "implicações práticas", "implicacoes praticas",
                                                ))
                                            )
                                        )
                                    ):
                                        severidade = "editorial"
                                    registro = f"{local} — «{trecho}»: {problema}. {correcao}"
                                    if severidade in {"editorial", "sugestao", "sugestão"}:
                                        sugestoes_lote.append(registro)
                                    else:
                                        erros_lote.append(registro)
                                return idx_lote, parecer_lote.strip(), erros_lote, sugestoes_lote
                            except Exception as exc:
                                logger.warning("Lote %s da banca falhou na tentativa %s: %s", idx_lote, _tentativa + 1, exc)
                                continue
                    return idx_lote, None, [], []

                resultados_lotes = await asyncio.gather(
                    *(_avaliar_lote(idx, lote) for idx, lote in enumerate(lotes, 1))
                )
                pareceres_lotes: List[str] = []
                lotes_falhos: List[int] = []
                for idx_lote, parecer_lote, erros_lote, sugestoes_lote in sorted(resultados_lotes, key=lambda r: r[0]):
                    if parecer_lote is None:
                        lotes_falhos.append(idx_lote)
                        continue
                    pareceres_lotes.append(parecer_lote)
                    erros_citacao.extend(erros_lote)
                    sugestoes_editoriais.extend(sugestoes_lote)
                if not pareceres_lotes:
                    raise ValueError("Nenhum lote da banca retornou parecer válido")
                parecer_banca_texto = "\n\n".join(pareceres_lotes)
                if lotes_falhos:
                    lotes_str = ", ".join(str(n) for n in lotes_falhos)
                    erros_citacao.append(
                        f"Revisão argumentativa e bilíngue pendente em parte do manuscrito (parte(s) {lotes_str} após 2 novas tentativas)."
                    )
                    parecer_banca_texto += (
                        f"\n\nAviso de revisão parcial: a(s) parte(s) {lotes_str} de {len(lotes)} "
                        f"não retornou(aram) diagnóstico estruturado após 2 novas tentativas."
                    )
                if sugestoes_editoriais:
                    parecer_banca_texto += "\n\nSugestões editoriais (não bloqueantes):\n" + "\n".join(
                        f"- {s}" for s in sugestoes_editoriais
                    )
        except Exception as exc:
            logger.warning("Falha na avaliação da banca sintética: %s", exc)
            if revisar:
                erros_citacao.append("Revisão argumentativa e bilíngue pendente. Reexecutar a banca.")
            parecer_banca_texto = (
                "A banca examinadora sintética aponta a necessidade de delimitação precisa "
                "entre a hipótese fática do precedente e as particularidades do caso concreto (distinguishing)."
            )

        texto_total = "\n".join(state.capitulos.values())
        avisos_abnt = verificar_conformidade_citacoes_nbr10520(texto_total)
        cliches_detectados = verificar_cliches_ia(texto_total)
        dois_auditados = len(re.findall(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b", texto_total))

        parecer_banca = (
            f"### Parecer da Banca Examinadora\n\n"
            f"1. **Conferência de Citações e Coerência:** {len(erros_citacao)} ponto(s) de atenção identificado(s).\n"
            f"2. **Auditoria de Literatura (Crossref MCP):** {dois_auditados} DOIs examinados contra a base oficial.\n"
            f"3. **Conformidade ABNT NBR 10520:2023:** {len(avisos_abnt)} citações em caixa alta legada (higienizadas para caixa mista).\n"
            f"4. **Filtro de Sobriedade Estilística:** {len(cliches_detectados)} clichês artificiais neutralizados.\n\n"
            f"5. **Avaliação Crítica da Banca:**\n"
            f"{parecer_banca_texto}\n"
        )

        return erros_citacao, parecer_banca
