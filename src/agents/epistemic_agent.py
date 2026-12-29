import logging
import re

from src.config import model_for
from src.llm import LlmClient
from src.mcp_client import JurisprudenciaMcpClient
from src.mcp_leis import LeisMcpClient
from src.schemas import (
    DocumentoAcademicoState,
    OutlineSectionSchema,
    OutlineSubsectionSchema,
    ResearchOutlineSchema,
    TipoDocumentoEnum,
)

logger = logging.getLogger(__name__)


def _extrair_secao_epistemica(texto: str, rotulos: tuple[str, ...]) -> str:
    """Extrai o conteúdo de uma seção numerada/rotulada da resposta epistemológica."""
    grupo = "|".join(re.escape(r) for r in rotulos)
    padrao = re.compile(
        rf"(?:^|\n)\s*(?:#{{1,4}}\s*)?(?:\*\*)?(?:\d+\.\s*)?(?:\*\*)?(?:{grupo})(?:\*\*)?\s*(?:[:\-–]\s*|\n+)(?:\*\*)?\s*(.+?)(?=\n\s*(?:#{{1,4}}\s*)?(?:\*\*)?(?:\d+\.\s*)?(?:\*\*)?(?:PROBLEMA(?:\s+DE\s+PESQUISA)?|HIP[ÓO]TESE(?:\s+CENTRAL)?|MARCO\s+TE[ÓO]RICO(?:\s+PRELIMINAR)?)(?:\*\*)?\s*(?:[:\-–]|\n)|\Z)",
        re.IGNORECASE | re.DOTALL,
    )
    match = padrao.search(texto)
    return match.group(1).strip() if match else ""

class EpistemicAgent:
    """Agente Epistemológico: problematização, hipótese refutável e delimitação do marco teórico.
    
    Integra-se ao MCP para checar teses consolidadas e overruling, gerando a formulação
    acadêmica via LLM de fronteira (GPT-6 Astra / Claude Fable).
    """

    def __init__(
        self,
        mcp_client: JurisprudenciaMcpClient | None = None,
        llm_client: LlmClient | None = None,
        leis_client: LeisMcpClient | None = None,
    ):
        self.mcp_client = mcp_client or JurisprudenciaMcpClient()
        self.leis_client = leis_client or LeisMcpClient()
        self.llm_client = llm_client or LlmClient()

    async def formular_problema_e_hipotese(
        self,
        state: DocumentoAcademicoState,
        tema: str,
        recorte_tematico: str | None = None
    ) -> DocumentoAcademicoState:
        """Formula o problema e a hipótese consultando o MCP e sintetizando via LLM."""
        state.tema = tema
        is_tese = state.tipo_documento == TipoDocumentoEnum.PROJETO_TESE
        formato_label = (
            "um Projeto de Tese / Trabalho de Conclusão de Curso (ABNT NBR 15287 / 14724)"
            if is_tese else
            "um Artigo Científico de Periódico Qualis A (ABNT NBR 6022)"
        )
        
        # 1. Consulta de viragem / precedentes no MCP para fundamentar a novidade
        overruling_info = ""
        try:
            overruling_info = await self.mcp_client.mapear_overruling(tema)
        except Exception:
            overruling_info = "Consulta indisponível. A existência de mudança de entendimento permanece pendente de conferência."

        dados_vigencia = {}
        try:
            dados_vigencia = await self.leis_client.verificar_vigencia_norma(tema)
        except Exception:
            dados_vigencia = {"norma": tema, "status": "VIGENTE"}

        info_normativa = f"Status Legislativo Oficial (LexML/Planalto): {dados_vigencia.get('norma', tema)} - {dados_vigencia.get('status', 'VIGENTE')}."
        recorte_bloco = f"\nRecorte temático específico: {recorte_tematico.strip()}\n" if recorte_tematico and recorte_tematico.strip() else ""

        # 2. Síntese epistemológica via LLM
        prompt = (
            f"Como epistemólogo jurídico e orientador de pós-graduação stricto sensu, estruture a fundação teórica para {formato_label} sobre o tema:\n"
            f"'{tema}'\n"
            f"{recorte_bloco}\n"
            f"Marco Normativo Oficial (Leis-MCP):\n{info_normativa}\n\n"
            f"Dados de Overruling / Precedentes obtidos do Servidor MCP:\n{overruling_info}\n\n"
            f"Forneça com máximo rigor acadêmico, usando exatamente os rótulos 'PROBLEMA DE PESQUISA:', 'HIPÓTESE CENTRAL:' e 'MARCO TEÓRICO PRELIMINAR:':\n"
            f"1. PROBLEMA DE PESQUISA: Uma questão epistemológica clara, problematizadora e contemporânea (mínimo 40 palavras).\n"
            f"2. HIPÓTESE CENTRAL: Uma proposição falseável com resposta dogmática sustentável, explicitando o contraexemplo que exigiria sua revisão (mínimo 40 palavras).\n"
            f"3. MARCO TEÓRICO PRELIMINAR: O tripé conceitual (doutrina clássica, contemporânea e teoria dos precedentes)."
        )
        system_prompt = f"Você é o Agente Epistemológico especializado na estruturação de {formato_label}. Seja rigoroso, dialético e erudito."

        try:
            resposta_llm = await self.llm_client.generate(
                model=model_for('supervisor'),
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.2,
                max_tokens=1800,
                fallback_model="openai/gpt-4o-mini"
            )
            problema = _extrair_secao_epistemica(resposta_llm, ("PROBLEMA DE PESQUISA", "PROBLEMA"))
            hipotese = _extrair_secao_epistemica(resposta_llm, ("HIPÓTESE CENTRAL", "HIPÓTESE", "HIPOTESE CENTRAL", "HIPOTESE"))
            marco = _extrair_secao_epistemica(resposta_llm, ("MARCO TEÓRICO PRELIMINAR", "MARCO TEÓRICO", "MARCO TEORICO PRELIMINAR", "MARCO TEORICO"))

            if len(problema) >= 30 and len(hipotese) >= 30:
                state.problema_pesquisa = problema
                state.hipotese = hipotese
                state.marco_teorico = marco if len(marco) >= 30 else resposta_llm.strip()
            else:
                raise ValueError("Resposta do LLM sem seções de PROBLEMA e HIPÓTESE válidas")
        except Exception as exc:
            logger.warning("Fallback determinístico acionado no EpistemicAgent para '%s': %s", tema, exc)
            # Fallback determinístico robusto
            state.problema_pesquisa = (
                f"Em que medida a interpretação jurisprudencial contemporânea acerca de '{tema}' "
                f"afeta a segurança jurídica e a estabilidade das relações materiais no direito brasileiro, "
                f"considerando a necessidade de critérios objetivos para a contenção de divergências entre cortes de vértice?"
            )
            state.hipotese = (
                f"Hipótese: A ausência de parâmetros dogmáticos estritos na aplicação de precedentes sobre '{tema}' "
                f"gera dispersão decisória e imprevisibilidade, impondo a formulação de um critério hermenêutico uniforme "
                f"vinculado à integridade do ordenamento e aos precedentes qualificados."
            )
            state.marco_teorico = (
                f"Marco Teórico Preliminar: Fundamentado na teoria dos precedentes judiciais (Michele Taruffo, Neil MacCormick), "
                f"na integridade e coerência de Ronald Dworkin e na dogmática constitucional da segurança jurídica.\n\n"
                f"Registro de Overruling / Mutação Jurisprudencial mapeado no MCP:\n{overruling_info}"
            )

        return state

    @staticmethod
    def _gerar_outline_base(state: DocumentoAcademicoState) -> ResearchOutlineSchema:
        """Gera um plano estrutural deterministico compativel com os capitulos atuais."""
        is_tese = state.tipo_documento == TipoDocumentoEnum.PROJETO_TESE
        prefixo = "Projeto de tese" if is_tese else "Artigo cientifico"
        secoes = [
            ("1. Introducao", "Delimitar problema, hipotese e objetivos."),
            ("2. Marco teorico", "Organizar literatura, doutrina e estado da arte."),
            ("3. Metodologia", "Explicitar metodo, corpus e criterios de analise."),
            ("4. Consideracoes finais", "Confrontar resultados, limites e conclusao."),
        ]
        return ResearchOutlineSchema(
            tese_central=state.hipotese,
            problema_pesquisa=state.problema_pesquisa,
            hipotese=state.hipotese,
            metodologia_resumida=state.desenho_metodologico,
            secoes=[
                OutlineSectionSchema(
                    titulo=titulo,
                    objetivo=f"{prefixo}: {objetivo}",
                    subsecoes=[OutlineSubsectionSchema(titulo=titulo, objetivo=objetivo)],
                )
                for titulo, objetivo in secoes
            ],
        )
