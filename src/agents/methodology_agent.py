
from src.config import model_for
from src.llm import LlmClient
from src.mcp_client import JurisprudenciaMcpClient
from src.mcp_datajud import DataJudMcpClient
from src.sanitizer import sanitizar_texto_academico
from src.schemas import AmostraJudicialSchema, DocumentoAcademicoState


class MethodologyAgent:
    """Agente Metodológico: estrutura o desenho de pesquisa e jurimetria empírica via GPT-6.1 Sol."""

    def __init__(
        self,
        mcp_client: JurisprudenciaMcpClient | None = None,
        llm_client: LlmClient | None = None,
        datajud_client: DataJudMcpClient | None = None,
    ):
        self.mcp_client = mcp_client or JurisprudenciaMcpClient()
        self.datajud_client = datajud_client or DataJudMcpClient()
        self.llm_client = llm_client or LlmClient()

    async def definir_metodologia(
        self,
        state: DocumentoAcademicoState
    ) -> DocumentoAcademicoState:
        """Define o desenho a partir das fontes e da amostra efetivamente recuperadas."""
        tema = state.tema or "Controvérsias Jurisprudenciais"

        # Texto agregado (MCP ou DataJud) não identifica as unidades de análise.
        state.amostra_judicial = None
        state.metodo_executado = "documental"
        state.dados_jurimetria = {"tribunal": "STJ", "consulta": tema, "amostra_coletada": ""}
        dados = state.dados_jurimetria
        if state.metodo_solicitado != "documental":
            try:
                raw = await self.mcp_client.extrair_jurimetria(tema, tribunal="STJ")
                amostra = AmostraJudicialSchema.model_validate_json(raw)
                if amostra.tribunal.upper() != "STJ" or amostra.consulta != tema.strip():
                    raise ValueError("Amostra de outra consulta")
                resultado = amostra.calcular()
            except (ValueError, TypeError):
                dados["mcp"] = "Sem amostra estruturada reproduzível"
            except Exception:
                dados["mcp"] = "Coleta indisponível"
            else:
                state.amostra_judicial = amostra
                state.metodo_executado = "jurimetria"
                dados["resultado"] = resultado
                dados["amostra_coletada"] = (
                    f"{amostra.tribunal}, {amostra.periodo}, por decisão. Critério: {amostra.criterio}. "
                    f"{amostra.indicador}: {resultado['positivos']} de {resultado['n']} "
                    f"({resultado['percentual']:g}%). Duplicados: {resultado['duplicados']}. "
                    f"Excluídos: {len(amostra.exclusoes)}."
                )
            if getattr(self.datajud_client, "endpoint", None):
                try:
                    painel = await self.datajud_client.gerar_painel_jurimetria_empirica(tema, tribunal="STJ")
                    dados["datajud"] = sanitizar_texto_academico(painel or "")
                except Exception:
                    dados["datajud"] = "Consulta indisponível"

        if state.metodo_solicitado == "jurimetria" and not state.amostra_judicial:
            state.metodo_executado = "pendente"
            state.desenho_metodologico = ""
            return state

        fontes = [p.processo for p in state.precedentes_mcp]
        fontes.extend(n.numero for n in state.normas_planalto)
        fontes.extend(a.titulo for a in (state.referencias_registradas or state.artigos_pesquisados_web) if a.verificada)
        fontes.extend(ev.title for ev in (*state.evidencias_livro, *state.evidencias_acervo_geral) if ev.pertinente)
        dados["fontes_documentais"] = list(dict.fromkeys(s for s in fontes if s.strip()))
        protocolo = dados["amostra_coletada"] or (
            "Pesquisa qualitativa bibliográfica e documental limitada às fontes recuperadas. "
            "Examinar fundamentos e exceções pertinentes ao problema e excluir referências sem suporte. "
            "O recorte documental não permite estimar frequências nem generalizar tendências judiciais."
        )
        prompt = (
            f"Redija em prosa clara o método {state.metodo_executado} do estudo sobre {tema}. "
            f"Protocolo: {protocolo} Fontes disponíveis: {dados['fontes_documentais'][:30]}. "
            "Indique seleção, exclusões e limitações. Não acrescente coletas, recortes ou resultados. "
            "Em pesquisa documental não declare jurimetria, amostragem própria ou análise estatística. "
            f"Orientação de revisão: {state.orientacao_revisao}"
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
            state.desenho_metodologico = sanitizar_texto_academico(texto_metodologia) or protocolo
        except Exception:
            state.desenho_metodologico = protocolo

        return state
