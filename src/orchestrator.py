import logging
from collections.abc import Awaitable, Callable
from typing import Any, Literal

from src.agents.chief_academic_reviewer import ChiefAcademicReviewer
from src.agents.defense_validator_agent import DefenseValidatorAgent
from src.agents.epistemic_agent import EpistemicAgent
from src.agents.literature_review_agent import LiteratureReviewAgent
from src.agents.methodology_agent import MethodologyAgent
from src.agents.sectional_writer_agent import SectionalWriterAgent
from src.config import model_for
from src.llm import LlmClient
from src.mcp_client import JurisprudenciaMcpClient
from src.mcp_hub import AcademicMcpHub
from src.planalto_client import PlanaltoLegislationClient
from src.rag_store import RagStore
from src.schemas import (
    DocumentoAcademicoState,
    GateAvaliadoEnum,
    ParecerRevisaoGeralSchema,
    ReferenciaUsuarioSchema,
    TipoDocumentoEnum,
)
from src.scientific_integrity import manuscrito, versao_cientifica
from src.web_researcher import AcademicWebResearcher

logger = logging.getLogger(__name__)


class AcademicPipelineOrchestrator:
    """Orquestrador do Pipeline de Agentes com Supervisão e Quality Gates Eliminatórios."""

    def __init__(
        self,
        mcp_client: JurisprudenciaMcpClient | None = None,
        rag_store: RagStore | None = None,
        llm_client: LlmClient | None = None,
        threshold: float = 85.0,
        max_gate_retries: int = 1,
        mcp_hub: AcademicMcpHub | None = None,
    ):
        if mcp_hub:
            self.mcp_hub = mcp_hub
            self.mcp_client = mcp_hub.jurisprudencia
        else:
            self.mcp_client = mcp_client or JurisprudenciaMcpClient()
            self.mcp_hub = AcademicMcpHub(jurisprudencia=self.mcp_client)

        self.rag_store = rag_store or RagStore()
        self.llm_client = llm_client or LlmClient()
        self.web_researcher = AcademicWebResearcher()
        self.reviewer = ChiefAcademicReviewer(threshold=threshold)
        self.max_gate_retries = max(0, max_gate_retries)

        self.epistemic_agent = EpistemicAgent(
            mcp_client=self.mcp_hub.jurisprudencia,
            llm_client=self.llm_client,
            leis_client=self.mcp_hub.leis,
        )
        self.lit_review_agent = LiteratureReviewAgent(
            mcp_client=self.mcp_hub.jurisprudencia,
            rag_store=self.rag_store,
            llm_client=self.llm_client,
            web_researcher=self.web_researcher,
            academic_client=self.mcp_hub.academic,
            international_client=self.mcp_hub.international,
        )
        self.methodology_agent = MethodologyAgent(
            mcp_client=self.mcp_hub.jurisprudencia,
            llm_client=self.llm_client,
            datajud_client=self.mcp_hub.datajud,
        )
        self.writer_agent = SectionalWriterAgent(
            mcp_client=self.mcp_hub.jurisprudencia,
            llm_client=self.llm_client,
            rag_store=self.rag_store,
            web_researcher=self.web_researcher,
            leis_client=self.mcp_hub.leis,
            international_client=self.mcp_hub.international,
        )
        self.defense_agent = DefenseValidatorAgent(
            mcp_client=self.mcp_hub.jurisprudencia,
            rag_store=self.rag_store,
            llm_client=self.llm_client,
            leis_client=self.mcp_hub.leis,
            academic_client=self.mcp_hub.academic,
        )

    def _rotulo_modelo(self, model_name: str) -> str:
        return model_name if self.llm_client.api_key else "Offline"

    async def _executar_gate_com_retry(
        self,
        state: DocumentoAcademicoState,
        gate_enum: GateAvaliadoEnum,
        titulo_gate: str,
        model_name: str,
        fail_status: str,
        step_fn: Callable[[DocumentoAcademicoState, str], Awaitable[tuple[DocumentoAcademicoState, ParecerRevisaoGeralSchema]]],
        notify_fn: Callable[[str, str, str, ParecerRevisaoGeralSchema | None], None],
    ) -> tuple[DocumentoAcademicoState, bool]:
        """Executa um Gate com até `max_gate_retries` tentativas guiadas pelas diretrizes do Revisor."""
        diretrizes_texto = ""
        parecer: ParecerRevisaoGeralSchema | None = None

        for tentativa in range(self.max_gate_retries + 1):
            suffix = f" (Refatoração #{tentativa})" if tentativa > 0 else ""
            msg = f"[{titulo_gate}] ({self._rotulo_modelo(model_name)}){suffix}..."
            logger.info(msg)
            notify_fn(gate_enum.value, "RUNNING", msg, None)
            state.gate_atual = gate_enum

            state.orientacao_revisao = diretrizes_texto
            state, parecer = await step_fn(state, diretrizes_texto)
            state.historico_pareceres.append(parecer)
            state.pareceres_gates[gate_enum.value] = parecer

            if parecer.autorizacao_avanco:
                notify_fn(gate_enum.value, "DONE", parecer.diagnostico_critico, parecer)
                return state, True

            if tentativa < self.max_gate_retries:
                diretrizes_texto = "; ".join(
                    f"{d.topico_ou_paragrafo} [{d.problema_identificado}]: {d.instrucao_correcao}"
                    for d in parecer.diretrizes_refatoracao
                )
                logger.warning(
                    "%s reprovado (score %.2f). Iniciando retentativa guiada: %s",
                    gate_enum.value,
                    parecer.score_global,
                    diretrizes_texto,
                )
                notify_fn(gate_enum.value, "RETRYING", f"Refatorando conforme diretrizes: {diretrizes_texto}", parecer)

        assert parecer is not None
        notify_fn(gate_enum.value, "FAILED", parecer.diagnostico_critico, parecer)
        state.status_geral = fail_status
        state.refatoracao_pendente = True
        return state, False

    async def executar_pipeline_completo(
        self,
        titulo: str,
        tema: str,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
        tipo_documento: TipoDocumentoEnum = TipoDocumentoEnum.ARTIGO_CIENTIFICO,
        idioma: str = "pt",
        max_refinement_cycles: int = 3,
        book_id: str | None = None,
        metodo: Literal["automatico", "documental", "jurimetria"] = "automatico",
        referencias_usuario: list[ReferenciaUsuarioSchema] | None = None,
    ) -> DocumentoAcademicoState:
        """Executa a máquina de estados completa com supervisão passo a passo e melhoria incremental."""
        idioma_norm = "es" if str(idioma).lower() == "es" else "pt"
        state = DocumentoAcademicoState(
            titulo=titulo,
            tema=tema,
            tipo_documento=tipo_documento,
            idioma=idioma_norm,
            metodo_solicitado=metodo,
            livro_indicado_id=(book_id.strip() if book_id and book_id.strip() else None),
            referencias_usuario=list(referencias_usuario or []),
        )

        def _notify(gate: str, status: str, message: str, parecer: ParecerRevisaoGeralSchema | None = None):
            if progress_callback:
                payload: dict[str, Any] = {
                    "gate": gate,
                    "status": status,
                    "message": message,
                }
                if parecer:
                    payload["score"] = parecer.score_global
                    payload["decisao"] = parecer.status_decisao.value
                    payload["autorizado"] = parecer.autorizacao_avanco
                    payload["diagnostico"] = parecer.diagnostico_critico
                progress_callback(payload)

        async def _gate_1(s: DocumentoAcademicoState, diretrizes: str):
            s = await self.epistemic_agent.formular_problema_e_hipotese(s, tema, recorte_tematico=diretrizes or None)
            s.outline = self.epistemic_agent._gerar_outline_base(s)
            return s, self.reviewer.avaliar_gate_1_epistemico(s)

        async def _gate_2(s: DocumentoAcademicoState, _diretrizes: str):
            s = await self.lit_review_agent.conduzir_revisao_bibliografica(s)
            return s, self.reviewer.avaliar_gate_2_bibliografico(s)

        async def _gate_3(s: DocumentoAcademicoState, _diretrizes: str):
            s = await self.methodology_agent.definir_metodologia(s)
            return s, self.reviewer.avaliar_gate_3_metodologico(s)

        async def _gate_4(s: DocumentoAcademicoState, _diretrizes: str):
            s = await self.writer_agent.redigir_secoes(s)
            return s, self.reviewer.avaliar_gate_4_redacao_seccional(s)

        async def _gate_5(s: DocumentoAcademicoState, diretrizes: str):
            if diretrizes:
                s = await self.writer_agent.revisar_conforme_banca(s, diretrizes)
            texto = manuscrito(s)
            # A matriz também pode usar lei que não aparece numerada no corpo.
            texto += "\n" + "\n".join(v.get("referencia", "") for v in s.matriz_evidencias
                                      if v.get("fonte", "").startswith("L"))
            citadas = PlanaltoLegislationClient.extrair_leis_mencionadas(texto)
            erros_normas = []
            if citadas:
                try:
                    s.normas_planalto = await self.lit_review_agent.planalto_client.resolver_normas_citadas(
                        texto, s.normas_planalto
                    )
                except Exception:
                    erros_normas.append("JUR-01 Consulta ao Planalto indisponível. Repetir a conferência.")
                recuperadas = {n.numero for n in s.normas_planalto
                               if n.fonte != "planalto_cache" and n.url and (n.ementa or n.artigos_chave)}
                erros_normas.extend(f"JUR-01 Lei {num}/{ano} sem texto oficial conferido."
                                    for num, ano in citadas if f"{num}/{ano}" not in recuperadas)
            erros_citacao, s.parecer_banca = await self.defense_agent.submeter_a_banca_sintetica(s)
            erros_citacao.extend(erros_normas)
            return s, self.reviewer.avaliar_gate_5_citacoes_banca(s, audit_erros=erros_citacao)

        gates = [
            (GateAvaliadoEnum.GATE_1_EPISTEMICO, "Gate 1 - Epistemologia e Problematização", model_for('supervisor'), "REPROVADO_GATE_1", _gate_1),
            (GateAvaliadoEnum.GATE_2_BIBLIOGRAFICO, "Gate 2 - Revisão Bibliográfica RSL e MCP", model_for('literature'), "REPROVADO_GATE_2", _gate_2),
            (GateAvaliadoEnum.GATE_3_METODOLOGICO, "Gate 3 - Metodologia e Jurimetria Empírica", model_for('methodology'), "REPROVADO_GATE_3", _gate_3),
            (GateAvaliadoEnum.GATE_4_REDACAO_SECCIONAL, "Gate 4 - Redação Seccional Modular", model_for('writer'), "REPROVADO_GATE_4", _gate_4),
            (GateAvaliadoEnum.GATE_5_CITACOES_BANCA, "Gate 5 - Auditoria Anti-Alucinação e Banca", model_for('defense'), "REPROVADO_GATE_5", _gate_5),
        ]

        for gate_enum, titulo_gate, model_name, fail_status, step_fn in gates:
            state, ok = await self._executar_gate_com_retry(
                state, gate_enum, titulo_gate, model_name, fail_status, step_fn, _notify
            )
            if not ok:
                return state

        msg_g6 = f"[Gate 6] Homologação Final do Revisor Geral ({self._rotulo_modelo(model_for('supervisor'))})..."
        logger.info(msg_g6)
        _notify(GateAvaliadoEnum.GATE_6_HOMOLOGACAO_FINAL.value, "RUNNING", msg_g6)
        parecer_g6 = self.reviewer.avaliar_gate_6_homologacao_final(state)
        state.pareceres_gates[GateAvaliadoEnum.GATE_6_HOMOLOGACAO_FINAL.value] = parecer_g6
        state.historico_pareceres.append(parecer_g6)

        # Ciclo de melhoria incremental (máximo 3 ciclos) caso score < threshold (85.0)
        limite_ciclos = max(0, min(3, max_refinement_cycles))
        while (not parecer_g6.autorizacao_avanco or parecer_g6.score_global < self.reviewer.threshold) and state.ciclos_refinamento < limite_ciclos:
            state.ciclos_refinamento += 1
            msg_ciclo = (
                f"[Refinamento Incremental {state.ciclos_refinamento}/{limite_ciclos}] "
                f"Score {parecer_g6.score_global:.2f} < {self.reviewer.threshold:.1f}. "
                "Devolvendo para melhoria incremental nas 6 etapas..."
            )
            logger.warning(msg_ciclo)
            _notify(GateAvaliadoEnum.GATE_6_HOMOLOGACAO_FINAL.value, "RETRYING", msg_ciclo, parecer_g6)

            for gate_enum, titulo_gate, model_name, fail_status, step_fn in gates:
                state, ok_ciclo = await self._executar_gate_com_retry(
                    state, gate_enum, f"{titulo_gate} (Melhoria #{state.ciclos_refinamento})", model_name, fail_status, step_fn, _notify
                )
                if not ok_ciclo:
                    return state

            parecer_g6 = self.reviewer.avaliar_gate_6_homologacao_final(state)
            state.historico_pareceres.append(parecer_g6)
            state.pareceres_gates[GateAvaliadoEnum.GATE_6_HOMOLOGACAO_FINAL.value] = parecer_g6

        _notify(
            GateAvaliadoEnum.GATE_6_HOMOLOGACAO_FINAL.value,
            "DONE" if parecer_g6.autorizacao_avanco else "FAILED",
            parecer_g6.diagnostico_critico,
            parecer_g6,
        )
        if not parecer_g6.autorizacao_avanco:
            state.status_geral = "REPROVADO_GATE_6"
            state.refatoracao_pendente = True
            return state

        state.versao_avaliada = versao_cientifica(state)
        state.status_geral = "HOMOLOGADO_SUCESSO"
        state.refatoracao_pendente = False
        return state
