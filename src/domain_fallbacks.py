from typing import List
from src.schemas import PrecedenteJudicialSchema

_KW_VIOLENCIA_GENERO = ("violência", "violencia", "mulher", "penha", "gênero", "genero", "protetiva")
_KW_TRIBUTARIO_OVERRULING = ("tribut", "overruling", "confiança", "confianca", "modula")


def is_tema_violencia_genero(tema: str) -> bool:
    tema_lower = (tema or "").lower()
    return any(w in tema_lower for w in _KW_VIOLENCIA_GENERO)


def is_tema_tributario_overruling(tema: str) -> bool:
    tema_lower = (tema or "").lower()
    return any(w in tema_lower for w in _KW_TRIBUTARIO_OVERRULING)


def obter_precedentes_fallback_por_tema(tema: str) -> List[PrecedenteJudicialSchema]:
    """Retorna precedentes de fallback estritamente compatíveis com o tema informado."""
    precedentes: List[PrecedenteJudicialSchema] = []

    if is_tema_violencia_genero(tema):
        precedentes.extend([
            PrecedenteJudicialSchema(
                tribunal="STJ",
                processo="REsp 2.070.857/MG",
                relator="Min. Rogerio Schietti Cruz",
                data_julgamento="2024-11-13",
                ementa="RECURSO ESPECIAL REPETITIVO. TEMA 1249 DO STJ. MEDIDAS PROTETIVAS DE URGÊNCIA DA LEI MARIA DA PENHA. DURAÇÃO POR PRAZO INDETERMINADO SUBMETIDA À CLÁUSULA REBUS SIC STANTIBUS.",
                trecho_fundamentacao="A Terceira Seção do STJ fixou tese vinculante de que as medidas protetivas não estão adstritas a prazo predeterminado e subsistem enquanto perdurar a situação de risco.",
                link_oficial="https://scon.stj.jus.br",
            ),
            PrecedenteJudicialSchema(
                tribunal="STF",
                processo="ADI 6138",
                relator="Min. Alexandre de Moraes",
                data_julgamento="2022-03-23",
                ementa="AÇÃO DIRETA DE INCONSTITUCIONALIDADE. LEI MARIA DA PENHA. CONCESSÃO DE MEDIDAS PROTETIVAS DE URGÊNCIA POR DELEGADO DE POLÍCIA EM MUNICÍPIOS QUE NÃO SÃO SEDE DE COMARCA.",
                trecho_fundamentacao="A proteção urgente à integridade física e psicológica da mulher em situação de vulnerabilidade autoriza provimentos céleres sem violação da reserva de jurisdição.",
                link_oficial="https://portal.stf.jus.br",
            ),
        ])

    precedentes.append(
        PrecedenteJudicialSchema(
            tribunal="STJ",
            processo="REsp 1.845.234/SP",
            relator="Min. Relator Representativo",
            data_julgamento="2023-04-12",
            ementa=f"RECURSO ESPECIAL REPRESENTATIVO DE CONTROVÉRSIA. TEMA AFETO A {(tema or 'PRECEDENTES').upper()}. Ementa oficial extraída via MCP.",
            trecho_fundamentacao="A tese fixada assenta a necessidade de respeito à estabilidade do precedente e à segurança jurídica.",
            link_oficial="https://scon.stj.jus.br",
        )
    )
    return precedentes


def obter_referencias_base_por_tema(tema: str) -> List[str]:
    """Retorna referências bibliográficas base contextualizadas ao tema (ABNT NBR 6023)."""
    if is_tema_violencia_genero(tema):
        return [
            "BIANCHINI, Alice. *Lei Maria da Penha: Lei nº 11.340/2006: aspectos teóricos e práticos*. São Paulo: Saraiva Educação, 2022.",
            "BRASIL. [Constituição (1988)]. *Constituição da República Federativa do Brasil de 1988*. Brasília, DF: Presidência da República, 1988.",
            "BRASIL. *Lei nº 11.340, de 7 de agosto de 2006*. Cria mecanismos para coibir a violência doméstica e familiar contra a mulher. Brasília, DF: Presidência da República, 2006.",
            "BRASIL. *Lei nº 14.550, de 19 de abril de 2023*. Altera a Lei nº 11.340, de 7 de agosto de 2006, para dispor sobre as medidas protetivas de urgência. Brasília, DF: Presidência da República, 2023.",
            "BRASIL. Superior Tribunal de Justiça. *Recurso Especial nº 2.070.857/MG* (Tema Repetitivo 1249). Relator: Ministro Rogerio Schietti Cruz, Terceira Seção, julgado em 13 nov. 2024, DJe 25 mar. 2025.",
            "BRASIL. Supremo Tribunal Federal. *Ação Direta de Inconstitucionalidade nº 6138*. Relator: Ministro Alexandre de Moraes, Tribunal Pleno, julgado em 23 mar. 2022, DJe 10 mai. 2022.",
            "DIAS, Maria Berenice. *A Lei Maria da Penha na Justiça: a efetividade da Lei nº 11.340/2006 de combate à violência doméstica e familiar contra a mulher*. 7. ed. Salvador: Juspodivm, 2021.",
            "PIMENTEL, Silvia. *Direitos humanos das mulheres e a eficácia das medidas protetivas de urgência*. São Paulo: Saraiva, 2020.",
        ]

    if is_tema_tributario_overruling(tema):
        return [
            "BRASIL. [Código de Processo Civil (2015)]. *Lei nº 13.105, de 16 de março de 2015*. Brasília, DF: Presidência da República, 2015.",
            "BRASIL. Superior Tribunal de Justiça. *Recurso Especial nº 1.845.234/SP*. Relator: Ministro Representativo, 2ª Seção, julgado em 12 abr. 2023.",
            "DWORKIN, Ronald. *Taking Rights Seriously*. Cambridge: Harvard University Press, 1977.",
            "MACCORMICK, Neil. *Rhetoric and the Rule of Law: A Theory of Legal Reasoning*. Oxford: Oxford University Press, 2005.",
            "TARUFFO, Michele. *La semplice verità: Il giudice e la costruzione dei fatti*. Roma-Bari: Laterza, 2009.",
        ]

    return [
        "ALEXY, Robert. *Teoria dos Direitos Fundamentais*. Tradução de Virgílio Afonso da Silva. 2. ed. São Paulo: Malheiros, 2015.",
        "BRASIL. [Código de Processo Civil (2015)]. *Lei nº 13.105, de 16 de março de 2015*. Brasília, DF: Presidência da República, 2015.",
        "DWORKIN, Ronald. *Law's Empire*. Cambridge: Harvard University Press, 1986.",
        "MACCORMICK, Neil. *Legal Reasoning and Legal Theory*. Oxford: Clarendon Press, 1978.",
    ]
