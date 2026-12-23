from typing import Optional
from src.schemas import DocumentoAcademicoState
from src.mcp_client import JurisprudenciaMcpClient
from src.mcp_datajud import DataJudMcpClient
from src.llm import LlmClient
from src.config import model_for
from src.sanitizer import sanitizar_texto_academico, converter_dados_jurimetria_em_prosa

class MethodologyAgent:
    """Agente Metodológico: estrutura o desenho de pesquisa e jurimetria empírica via GPT-6.1 Sol."""

    def __init__(
        self,
        mcp_client: Optional[JurisprudenciaMcpClient] = None,
        llm_client: Optional[LlmClient] = None,
        datajud_client: Optional[DataJudMcpClient] = None,
    ):
        self.mcp_client = mcp_client or JurisprudenciaMcpClient()
        self.datajud_client = datajud_client or DataJudMcpClient()
        self.llm_client = llm_client or LlmClient()

    async def definir_metodologia(
        self,
        state: DocumentoAcademicoState
    ) -> DocumentoAcademicoState:
        """Estrutura a metodologia qualitativa e quantitativa e obtém estatísticas jurimétricas em prosa."""
        tema = state.tema or "Controvérsias Jurisprudenciais"

        # Coleta de jurimetria via MCP com sanitização
        jurimetria_raw = ""
        try:
            raw = await self.mcp_client.extrair_jurimetria(tema, tribunal="STJ")
            jurimetria_raw = sanitizar_texto_academico(raw)
        except Exception:
            jurimetria_raw = ""

        # Coleta de dados jurimétricos nacionais via DataJud CNJ (apenas quando endpoint remoto configurado)
        dados_cnj_prosa = ""
        if self.datajud_client.endpoint:
            try:
                dados_cnj_prosa = await self.datajud_client.gerar_painel_jurimetria_empirica(tema, tribunal="STJ")
            except Exception:
                dados_cnj_prosa = ""

        base_amostral = f"{jurimetria_raw}\n\n{dados_cnj_prosa}".strip()
        jurimetria_prosa = converter_dados_jurimetria_em_prosa(base_amostral, tema)

        state.dados_jurimetria = {
            "tribunal": "STJ",
            "amostra_coletada": jurimetria_raw
        }

        prompt = (
            f"Como metodólogo de pesquisa empírica em direito e jurimetria, redija a seção metodológica de um artigo científico de alto estrato (Qualis A) sobre:\n"
            f"'{tema}'\n\n"
            f"Síntese dos dados amostrais e empíricos coletados:\n{jurimetria_prosa[:1500]}\n\n"
            f"DIRETRIZES OBRIGATÓRIAS DE REDAÇÃO ACADÊMICA:\n"
            f"- Redija EXCLUSIVAMENTE em prosa dissertativa contínua e elegante, em parágrafos densos e articulados.\n"
            f"- É TERMINANTEMENTE PROIBIDO transcrever ementas brutas, acórdãos em caixa alta, ou notas de sistema como 'Nota de Cautela Jurimétrica' ou 'estimativa de amostra'.\n"
            f"- É TERMINANTEMENTE PROIBIDO usar marcadores mecânicos ('•', '-', '*'), tópicos ou listas no texto.\n"
            f"- Articule a abordagem metodológica híbrida (qualitativa dogmática e jurimetria descritiva), critérios de inclusão/exclusão temporal e a repercussão empírica das teses dos tribunais superiores."
        )
        system_prompt = "Você é o Agente Metodológico de um programa stricto sensu. Apresente critérios científicos claros e replicáveis em prosa contínua."

        try:
            texto_metodologia = await self.llm_client.generate(
                model=model_for('methodology'),
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.2,
                max_tokens=1800,
                fallback_model="openai/gpt-4o-mini"
            )
            state.desenho_metodologico = sanitizar_texto_academico(texto_metodologia)
        except Exception:
            state.desenho_metodologico = jurimetria_prosa

        return state
