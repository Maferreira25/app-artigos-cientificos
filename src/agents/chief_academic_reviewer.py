import re

from src.sanitizer import calcular_proporcao_bullets, verificar_vazamentos
from src.schemas import (
    DiretrizRefatoracaoSchema,
    DocumentoAcademicoState,
    GateAvaliadoEnum,
    ParecerRevisaoGeralSchema,
    ScoresPorCriterioSchema,
    StatusDecisaoEnum,
)
from src.scientific_integrity import (
    erros_autor_ano,
    erros_dados,
    erros_estrutura,
    erros_metodo,
    indica_contradicao,
    manuscrito,
)


class ChiefAcademicReviewer:
    """Agente Revisor Geral (Supervisor / Chief Academic Auditor / Gatekeeper).
    
    Aplica a Matriz de Avaliação Multidimensional e controla os Quality Gates 1 a 6.
    Limiar eliminatório: 85/100 pontos.
    """

    def __init__(self, threshold: float = 85.0):
        self.threshold = max(85.0, threshold)

    def _calcular_score_e_status(
        self,
        scores: ScoresPorCriterioSchema,
        diretrizes: list[DiretrizRefatoracaoSchema],
        diagnostico: str,
        gate: GateAvaliadoEnum,
        agente: str
    ) -> ParecerRevisaoGeralSchema:
        score_global = round(
            (scores.rigor_conceitual + scores.coerencia_estrutural + scores.ineditismo + scores.fidelidade_metodologica) / 4.0,
            2
        )

        bloqueado = any(d.problema_identificado.startswith(
            ("MET-01", "DAD-01", "FON-01", "ARG-01", "JUR-01", "EXP-01")
        ) for d in diretrizes)
        if bloqueado:
            status = StatusDecisaoEnum.REJEITADO_EXIGE_REFATORACAO
            autorizacao = False
        elif score_global >= max(90.0, self.threshold) and not diretrizes:
            status = StatusDecisaoEnum.APROVADO
            autorizacao = True
        elif score_global >= self.threshold:
            status = StatusDecisaoEnum.APROVADO_COM_RESSALVAS_MENORES
            autorizacao = True
        else:
            status = StatusDecisaoEnum.REJEITADO_EXIGE_REFATORACAO
            autorizacao = False

        return ParecerRevisaoGeralSchema(
            gate_avaliado=gate,
            agente_submetido=agente,
            status_decisao=status,
            score_global=score_global,
            scores_por_criterio=scores,
            diagnostico_critico=diagnostico,
            diretrizes_refatoracao=diretrizes,
            autorizacao_avanco=autorizacao
        )

    def avaliar_gate_1_epistemico(self, state: DocumentoAcademicoState) -> ParecerRevisaoGeralSchema:
        """Avalia Gate 1: Problema, hipótese e ineditismo frente ao overruling jurisprudencial."""
        diretrizes: list[DiretrizRefatoracaoSchema] = []
        
        # Validação do problema
        if not state.problema_pesquisa or len(state.problema_pesquisa.strip()) < 30:
            diretrizes.append(DiretrizRefatoracaoSchema(
                topico_ou_paragrafo="Problema de Pesquisa",
                problema_identificado="Problema de pesquisa ausente, lacunar ou superficial.",
                instrucao_correcao="Formular uma pergunta epistemológica clara e delimitada focada na divergência jurisprudencial."
            ))
            
        # Validação da hipótese
        if not state.hipotese or len(state.hipotese.strip()) < 30:
            diretrizes.append(DiretrizRefatoracaoSchema(
                topico_ou_paragrafo="Hipótese de Trabalho",
                problema_identificado="Hipótese não especificada ou meramente descritiva.",
                instrucao_correcao="Enunciar hipótese falseável/refutável com solução dogmática proposta."
            ))

        # Indícios de delimitação e condições de refutação. O mérito depende da banca.
        len_prob = len((state.problema_pesquisa or "").strip())
        len_hip = len((state.hipotese or "").strip())
        pergunta = (state.problema_pesquisa or "").casefold()
        hipotese = (state.hipotese or "").casefold()
        bonus_prob = 3 * sum(m in pergunta for m in ("?", "entre ", "compatibilizar", "limite"))
        if re.search(r"\b(?:stf|stj|tj[a-z]{2}|trf[1-6]|(?:19|20)\d{2})\b", pergunta):
            bonus_prob += 3
        bonus_hip = 2 * sum(m in hipotese for m in (" se ", " caso ", "critério", "quando ", "sem "))

        if diretrizes:
            base = 55.0 + min(22.0, (len_prob + len_hip) / 10.0)
            scores = ScoresPorCriterioSchema(
                rigor_conceitual=round(min(82.0, base), 2),
                coerencia_estrutural=round(min(82.0, base + 2.0), 2),
                ineditismo=round(min(80.0, base - 1.0), 2),
                fidelidade_metodologica=round(min(84.0, base + 3.0), 2),
            )
            diag = "Gate 1 Reprovado: O problema ou hipótese não cumprem os requisitos epistemológicos de pós-graduação stricto sensu."
        else:
            scores = ScoresPorCriterioSchema(
                rigor_conceitual=round(min(99.5, 86.0 + bonus_prob * 1.2), 2),
                coerencia_estrutural=round(min(99.5, 86.0 + (bonus_prob + bonus_hip) * 0.6), 2),
                ineditismo=round(min(99.0, 85.0 + bonus_hip * 1.1), 2),
                fidelidade_metodologica=round(min(99.5, 86.0 + bonus_prob * 0.9), 2),
            )
            diag = "Problema e hipótese registrados para confronto com a literatura."

        return self._calcular_score_e_status(scores, diretrizes, diag, GateAvaliadoEnum.GATE_1_EPISTEMICO, "epistemic_agent")

    def avaliar_gate_2_bibliografico(self, state: DocumentoAcademicoState) -> ParecerRevisaoGeralSchema:
        """Avalia Gate 2: Revisão sistemática (PRISMA), tripé doutrinário e precedentes qualificados."""
        diretrizes: list[DiretrizRefatoracaoSchema] = []

        if not state.marco_teorico or len(state.marco_teorico.strip()) < 100:
            diretrizes.append(DiretrizRefatoracaoSchema(
                topico_ou_paragrafo="Marco Teórico e RSL",
                problema_identificado="Marco teórico insubsistente ou sem menção ao método de revisão sistemática.",
                instrucao_correcao="Apresentar o estado da arte com base no protocolo PRISMA e doutrina clássica e contemporânea."
            ))

        if len(state.precedentes_mcp) == 0:
            diretrizes.append(DiretrizRefatoracaoSchema(
                topico_ou_paragrafo="Corpus Jurisprudencial MCP",
                problema_identificado="Nenhum precedente vinculante ou qualificado indexado via MCP.",
                instrucao_correcao="Executar consulta ao JurisprudênciaIA MCP para incluir acórdãos do STF/STJ."
            ))

        if diretrizes:
            len_mt = len((state.marco_teorico or "").strip())
            base = 55.0 + min(22.0, len_mt / 15.0 + len(state.precedentes_mcp) * 4.0)
            scores = ScoresPorCriterioSchema(
                rigor_conceitual=round(min(82.0, base), 2),
                coerencia_estrutural=round(min(83.0, base + 2.0), 2),
                ineditismo=round(min(82.0, base + 1.0), 2),
                fidelidade_metodologica=round(min(80.0, base - 2.0), 2),
            )
            diag = "Gate 2 Reprovado: Ausência de base de precedentes autênticos ou marco teórico incompleto."
        else:
            bonus_mt = min(7.0, sum(1.5 for a in state.referencias_registradas
                                    if a.verificada and a.trecho_evidencia))
            bonus_prec = min(5.0, len(state.precedentes_mcp) * 1.5 + len(state.artigos_pesquisados_web) * 0.5)
            scores = ScoresPorCriterioSchema(
                rigor_conceitual=round(min(99.5, 90.0 + bonus_mt * 0.9 + bonus_prec * 0.5), 2),
                coerencia_estrutural=round(min(99.5, 90.0 + bonus_mt * 0.8), 2),
                ineditismo=round(min(99.0, 88.5 + bonus_prec), 2),
                fidelidade_metodologica=round(min(99.5, 90.5 + bonus_prec * 0.9), 2),
            )
            diag = "Marco teórico e registros jurisprudenciais disponíveis para análise."

        return self._calcular_score_e_status(scores, diretrizes, diag, GateAvaliadoEnum.GATE_2_BIBLIOGRAFICO, "literature_review_agent")

    def avaliar_gate_3_metodologico(self, state: DocumentoAcademicoState) -> ParecerRevisaoGeralSchema:
        """Avalia Gate 3: Metodologia e jurimetria empírica via MCP."""
        diretrizes: list[DiretrizRefatoracaoSchema] = []

        for erro in erros_metodo(state):
            diretrizes.append(DiretrizRefatoracaoSchema(
                topico_ou_paragrafo="Metodologia", problema_identificado=erro,
                instrucao_correcao="Conferir consulta, seleção, fontes e unidade de análise antes de declarar resultados."
            ))
        documentacao = state.selecao_bibliografica
        protocolo = (bool(documentacao.get("consulta")), bool(documentacao.get("bases")),
                     "excluidos_por_verificacao_ou_pertinencia" in documentacao,
                     bool(state.amostra_judicial or state.dados_jurimetria.get("fontes_documentais")))
        nota = 55.0 if diretrizes else 86.0 + 3.0 * sum(protocolo)
        scores = ScoresPorCriterioSchema(rigor_conceitual=nota, coerencia_estrutural=nota,
                                        ineditismo=nota, fidelidade_metodologica=nota)
        diag = (" ".join(d.problema_identificado for d in diretrizes)
                or f"Método {state.metodo_executado} compatível com os registros disponíveis.")

        return self._calcular_score_e_status(scores, diretrizes, diag, GateAvaliadoEnum.GATE_3_METODOLOGICO, "methodology_agent")

    def avaliar_gate_4_redacao_seccional(self, state: DocumentoAcademicoState) -> ParecerRevisaoGeralSchema:
        """Avalia Gate 4: Redação modular, transições dialéticas e sustentação dogmática."""
        diretrizes: list[DiretrizRefatoracaoSchema] = []

        erros = erros_estrutura(state) + erros_dados(state)
        if state.erro_contribuicao:
            erros.append(state.erro_contribuicao)
        for erro in erros:
            diretrizes.append(DiretrizRefatoracaoSchema(
                topico_ou_paragrafo="Desenvolvimento", problema_identificado=erro,
                instrucao_correcao="Diferenciar o argumento de cada seção e limitar os resultados aos dados conferidos."
            ))
        if len(state.capitulos) == 0:
            diretrizes.append(DiretrizRefatoracaoSchema(
                topico_ou_paragrafo="Capítulos Analíticos",
                problema_identificado="Nenhum capítulo ou seção redigida submetida para avaliação.",
                instrucao_correcao="Redigir as seções temáticas integrando a doutrina e as ementas do MCP."
            ))
        else:
            for titulo, texto in state.capitulos.items():
                if len(texto.strip()) < 150:
                    diretrizes.append(DiretrizRefatoracaoSchema(
                        topico_ou_paragrafo=f"Seção: {titulo}",
                        problema_identificado="Extensão ou densidade argumentativa insuficiente para padrão stricto sensu.",
                        instrucao_correcao="Expandir a discussão dialética confrontando posições antagônicas."
                    ))

            # 1. Auditoria de vazamentos de logs, prompts ou termos proibidos de depuração
            texto_completo = " ".join(state.capitulos.values())
            vazamentos = verificar_vazamentos(texto_completo)
            for vaz in vazamentos:
                diretrizes.append(DiretrizRefatoracaoSchema(
                    topico_ou_paragrafo="Higiene Acadêmica e Integridade Textual",
                    problema_identificado=vaz,
                    instrucao_correcao="Sanitizar o texto eliminando comandos literais de ferramentas, notas de API e logs do RAG."
                ))

            # 2. Checagem de formato esquemático / excesso de bullets no corpo do texto
            prop_bullets = calcular_proporcao_bullets(texto_completo)
            if prop_bullets > 0.15:
                diretrizes.append(DiretrizRefatoracaoSchema(
                    topico_ou_paragrafo="Estilo Redacional e Decoro Acadêmico",
                    problema_identificado=f"Excesso de marcadores de lista ({prop_bullets*100:.1f}% das linhas). Tom esquemático inadequado.",
                    instrucao_correcao="Reescrever o desenvolvimento estritamente em prosa dissertativa contínua e parágrafos coesos."
                ))

            # 3. Checagem da ordem sequencial dos capítulos (1. Introdução / Introducción deve ser o primeiro)
            titulos = list(state.capitulos.keys())
            if titulos and not ("1." in titulos[0] or "introdução" in titulos[0].lower() or "introducción" in titulos[0].lower() or "introducao" in titulos[0].lower()):
                diretrizes.append(DiretrizRefatoracaoSchema(
                    topico_ou_paragrafo="Arquitetura do Documento (ABNT NBR 6022)",
                    problema_identificado="A primeira seção do corpo textual não é a Introdução (ordem das seções subvertida).",
                    instrucao_correcao="Estruturar a progressão lógica iniciando obrigatoriamente pela Seção 1 (Introdução)."
                ))

        if diretrizes:
            penalidade = min(28.0, len(diretrizes) * 6.0)
            base = max(45.0, 80.0 - penalidade)
            scores = ScoresPorCriterioSchema(
                rigor_conceitual=round(base, 2),
                coerencia_estrutural=round(base, 2),
                ineditismo=round(min(82.0, base + 3.0), 2),
                fidelidade_metodologica=round(min(82.0, base + 2.0), 2),
            )
            diag = "Gate 4 Reprovado: Seções com desenvolvimento analítico aquém do esperado ou falhas estruturais/vazamentos detectados."
        else:
            texto = texto_completo.casefold()
            confronto = any(p in texto for p in ("objeção", "contra-argumento", "objeción"))
            aplicacao = any(p in texto for p in ("hipotétic", "contraexemplo", "contraejemplo"))
            limites = any(p in texto for p in ("limitaç", "limite", "limitaci"))
            precedente = any(p.processo and p.processo.casefold() in texto for p in state.precedentes_mcp)
            scores = ScoresPorCriterioSchema(
                rigor_conceitual=86 + 6 * confronto + 5 * precedente,
                coerencia_estrutural=86 + 5 * aplicacao + 5 * limites,
                ineditismo=85 + 5 * (confronto and aplicacao),
                fidelidade_metodologica=86 + 6 * limites + 5 * precedente,
            )
            diag = "Estrutura e indicadores examinados. A contribuição será avaliada pela banca."

        return self._calcular_score_e_status(scores, diretrizes, diag, GateAvaliadoEnum.GATE_4_REDACAO_SECCIONAL, "sectional_writer_agent")

    def avaliar_gate_5_citacoes_banca(self, state: DocumentoAcademicoState, audit_erros: list[str] | None = None) -> ParecerRevisaoGeralSchema:
        """Avalia Gate 5: Auditoria anti-alucinação de citações e crivo da banca sintética."""
        diretrizes: list[DiretrizRefatoracaoSchema] = []
        audit_erros = list(dict.fromkeys([*(audit_erros or []), *erros_estrutura(state), *erros_dados(state)]))
        if audit_erros:
            for erro in audit_erros:
                if erro.startswith(("Citação ", "Identificador de evidência", "Atribuição de página")):
                    erro = f"FON-01 {erro}"
                diretrizes.append(DiretrizRefatoracaoSchema(
                    topico_ou_paragrafo="Auditoria de Citações / Banca",
                    problema_identificado=erro,
                    instrucao_correcao="Revisar a passagem indicada e conferir seu fundamento no manuscrito ou na fonte."
                ))

        if diretrizes:
            graves = medios = leves = 0
            soma_pesos = 0.0
            for erro in audit_erros:
                txt = erro.lower()
                if indica_contradicao(txt) or "[material]" in txt or "revisão argumentativa e bilíngue pendente" in txt or txt.startswith(("fon-01", "met-01", "dad-01", "jur-01", "arg-01")) or any(k in txt for k in ("alucina", "inventad", "inexistent", "não consta", "nao consta", "extrapol", "divergência bilíngue", "divergencia bilingue", "falso")):
                    graves += 1
                    soma_pesos += 5.0
                elif any(k in txt for k in ("sem apoio", "sem interpretação", "sem interpretacao", "genérica", "generica", "vaga", "pendente")):
                    medios += 1
                    soma_pesos += 2.5
                else:
                    leves += 1
                    soma_pesos += 1.0
            fator_escala = max(1.0, len(state.capitulos) / 4.0)
            penalidade = min(45.0, (soma_pesos / fator_escala) * 4.5)
            base = max(45.0, 90.0 - penalidade)
            if graves:
                base = min(base, 45.0)
            scores = ScoresPorCriterioSchema(
                rigor_conceitual=round(base, 2),
                coerencia_estrutural=round(min(92.0, base + 2.0), 2),
                ineditismo=round(min(92.0, base + 3.0), 2),
                fidelidade_metodologica=round(max(40.0, base - 1.0), 2),
            )
            diag = (
                f"Avaliação proporcional ao tamanho do artigo ({len(state.capitulos)} seções; "
                f"{graves} ponto(s) grave(s), {medios} médio(s), {leves} leve(s)). "
                + "\n".join(audit_erros)
            )
        else:
            bonus_prec = min(5.0, len(state.precedentes_mcp) * 1.2)
            scores = ScoresPorCriterioSchema(
                rigor_conceitual=round(min(99.5, 90.0 + bonus_prec), 2),
                coerencia_estrutural=round(min(99.5, 91.0 + bonus_prec * 0.8), 2),
                ineditismo=round(min(99.0, 88.0 + bonus_prec * 0.9), 2),
                fidelidade_metodologica=round(min(99.5, 92.0 + bonus_prec), 2),
            )
            diag = "Nenhuma divergência detectada nas verificações executadas."

        return self._calcular_score_e_status(scores, diretrizes, diag, GateAvaliadoEnum.GATE_5_CITACOES_BANCA, "defense_validator_agent")

    def avaliar_gate_6_homologacao_final(self, state: DocumentoAcademicoState) -> ParecerRevisaoGeralSchema:
        """Avalia Gate 6: Homologação global e liberação para compilação final ABNT."""
        gates_anteriores = [
            GateAvaliadoEnum.GATE_1_EPISTEMICO.value,
            GateAvaliadoEnum.GATE_2_BIBLIOGRAFICO.value,
            GateAvaliadoEnum.GATE_3_METODOLOGICO.value,
            GateAvaliadoEnum.GATE_4_REDACAO_SECCIONAL.value,
            GateAvaliadoEnum.GATE_5_CITACOES_BANCA.value
        ]

        faltantes = [g for g in gates_anteriores if g not in state.pareceres_gates or not state.pareceres_gates[g].autorizacao_avanco]
        diretrizes: list[DiretrizRefatoracaoSchema] = []

        if faltantes:
            for f in faltantes:
                diretrizes.append(DiretrizRefatoracaoSchema(
                    topico_ou_paragrafo="Homologação Final",
                    problema_identificado=f"Gate prévio não aprovado ou pendente: {f}",
                    instrucao_correcao=f"Retornar ao gate {f} e obter parecer favorável do Revisor Geral."
                ))
        else:
            if state.metodo_executado != "pendente":
                erros = erros_metodo(state) + erros_autor_ano(state) + erros_estrutura(state) + erros_dados(state)
                if any(m in manuscrito(state).casefold() for m in (
                    "mini currículo aqui", "conclusão empírica pendente", "abstract pending review",
                    "resumo pendente de revisão", "pesquisador acadêmico (doutorando",
                )):
                    erros.append("EXP-01 Marcador editorial pendente no texto.")
                for erro in erros:
                    diretrizes.append(DiretrizRefatoracaoSchema(
                        topico_ou_paragrafo="Conferência final", problema_identificado=erro,
                        instrucao_correcao="Corrigir a passagem e repetir a auditoria."
                    ))
            # Se os 5 gates anteriores estão aprovados, valida vazamentos no texto real
            texto_consolidado = " ".join(state.capitulos.values()) + " " + (state.resumo or "") + " " + (state.desenho_metodologico or "")
            if texto_consolidado.strip():
                vazamentos_finais = verificar_vazamentos(texto_consolidado)
                for vaz in vazamentos_finais:
                    diretrizes.append(DiretrizRefatoracaoSchema(
                        topico_ou_paragrafo="Homologação Final - Higiene Normativa",
                        problema_identificado=vaz,
                        instrucao_correcao="Expurgar quaisquer vestígios de logs ou comandos antes da compilação gráfica."
                    ))
            if state.web_pesquisa_pendencia:
                diretrizes.append(DiretrizRefatoracaoSchema(
                    topico_ou_paragrafo="Pesquisa Web Obrigatória",
                    problema_identificado=state.web_pesquisa_pendencia,
                    instrucao_correcao="Não homologar automaticamente sem fonte web verificável e pertinente."
                ))
            if (state.web_pesquisa_executada or state.metodo_executado != "pendente") and (
                len((state.resumo or "").split()) < 100
                or len((state.abstract or "").split()) < 100
            ):
                diretrizes.append(DiretrizRefatoracaoSchema(
                    topico_ou_paragrafo="Resumo e abstract",
                    problema_identificado="Resumo em português ou abstract em inglês incompleto.",
                    instrucao_correcao="Redigir ambos a partir do manuscrito e conferir objetivo, método, resultados e limites.",
                ))

        if diretrizes:
            penalidade = min(30.0, len(diretrizes) * 6.0)
            base = max(40.0, 78.0 - penalidade)
            scores = ScoresPorCriterioSchema(
                rigor_conceitual=round(base, 2),
                coerencia_estrutural=round(base, 2),
                ineditismo=round(base, 2),
                fidelidade_metodologica=round(base, 2),
            )
            diag = "Gate 6 Reprovado: Impossível homologar compilação com etapas anteriores incompletas ou desconformidade ABNT NBR 6022."
        else:
            media_previa = sum(
                state.pareceres_gates[g].score_global for g in gates_anteriores
            ) / float(len(gates_anteriores))
            scores = ScoresPorCriterioSchema(
                rigor_conceitual=round(min(99.5, max(86.0, media_previa + 1.0)), 2),
                coerencia_estrutural=round(min(99.5, max(86.0, media_previa + 1.2)), 2),
                ineditismo=round(min(99.0, max(85.0, media_previa)), 2),
                fidelidade_metodologica=round(min(99.5, max(87.0, media_previa + 1.5)), 2),
            )
            diag = "Gate 6 Aprovado: Obra acadêmica integralmente homologada para exportação em PDF e DOCX ABNT."

        return self._calcular_score_e_status(scores, diretrizes, diag, GateAvaliadoEnum.GATE_6_HOMOLOGACAO_FINAL, "chief_academic_reviewer")

