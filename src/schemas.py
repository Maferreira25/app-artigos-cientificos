from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, PrivateAttr, field_validator


class GateAvaliadoEnum(str, Enum):
    GATE_1_EPISTEMICO = "GATE_1_EPISTEMICO"
    GATE_2_BIBLIOGRAFICO = "GATE_2_BIBLIOGRAFICO"
    GATE_3_METODOLOGICO = "GATE_3_METODOLOGICO"
    GATE_4_REDACAO_SECCIONAL = "GATE_4_REDACAO_SECCIONAL"
    GATE_5_CITACOES_BANCA = "GATE_5_CITACOES_BANCA"
    GATE_6_HOMOLOGACAO_FINAL = "GATE_6_HOMOLOGACAO_FINAL"

class StatusDecisaoEnum(str, Enum):
    APROVADO = "APROVADO"
    APROVADO_COM_RESSALVAS_MENORES = "APROVADO_COM_RESSALVAS_MENORES"
    REJEITADO_EXIGE_REFATORACAO = "REJEITADO_EXIGE_REFATORACAO"
    BLOQUEIO_HUMAN_IN_THE_LOOP = "BLOQUEIO_HUMAN_IN_THE_LOOP"

class PrecedenteJudicialSchema(BaseModel):
    origem: str | None = None
    tribunal: str = Field(..., description="Tribunal de origem (ex: STF, STJ, TJSP)")
    processo: str = Field(..., description="Classe e número processual (ex: REsp 1.845.234/SP)")
    relator: str = Field(..., description="Nome do Ministro ou Desembargador Relator")
    data_julgamento: str = Field(..., description="Data do julgamento (AAAA-MM-DD)")
    ementa: str = Field(..., description="Texto oficial da ementa do julgado")
    trecho_fundamentacao: str | None = Field(None, description="Trecho literal de fundamentação do voto")
    link_oficial: str | None = Field(None, description="URL pública oficial do acórdão")
    nexus_id: int | None = Field(None, gt=0)
    nexus_campo: Literal["legal_thesis", "content"] | None = None

    @property
    def descricao_recorte(self) -> str:
        if self.origem == "nexus":
            tipo = "tese cadastrada" if self.nexus_campo == "legal_thesis" else "recorte de ementa"
            return f"Nexus Juris #{self.nexus_id}, {tipo}"
        return "ementa"

class ArtigoCientificoPesquisadoSchema(BaseModel):
    titulo: str = Field(..., description="Título do artigo científico ou obra doutrinária")
    autores: str = Field(..., description="Nome dos autores")
    ano: str | None = Field(None, description="Ano de publicação")
    periodico_ou_repositorio: str = Field(..., description="Nome do periódico, repositório ou editora (ex: SciELO, BDJur/STJ, PUC)")
    doi_ou_url: str | None = Field(None, description="Link DOI ou URL pública oficial")
    resumo_doutrinario: str | None = Field(None, description="Resumo ou síntese das teses do artigo")
    fonte_pesquisa: str = Field("openalex", description="Base de dados de origem (openalex, crossref, bdjur, scielo)")
    id_citacao: str | None = Field(None, description="Identificador estavel normalizado da fonte")
    trecho_evidencia: str | None = Field(None, description="Trecho ou evidencia que sustenta o uso da fonte")
    origem: str | None = Field(None, description="Origem efetiva da fonte no pipeline")
    verificada: bool = Field(False, description="Indica se a fonte foi validada pelo coletor")
    confianca: float | None = Field(None, ge=0, le=1, description="Confianca normalizada na fonte")

class JurisprudenciaMcpPayloadSchema(BaseModel):
    tool_executada: str = Field(..., description="Nome da ferramenta MCP executada")
    parametros_consulta: dict[str, Any] = Field(default_factory=dict, description="Parâmetros enviados à tool")
    tese_principal: str = Field(..., description="Síntese dogmática ou tese vinculante fixada")
    precedentes: list[PrecedenteJudicialSchema] = Field(default_factory=list, description="Lista de precedentes autênticos")
    pontos_cautela_distincoes: str = Field("", description="Pontos de cautela, divergências ou distinguishing")

class ScoresPorCriterioSchema(BaseModel):
    rigor_conceitual: float = Field(..., ge=0, le=100)
    coerencia_estrutural: float = Field(..., ge=0, le=100)
    ineditismo: float = Field(..., ge=0, le=100)
    fidelidade_metodologica: float = Field(..., ge=0, le=100)

class DiretrizRefatoracaoSchema(BaseModel):
    topico_ou_paragrafo: str = Field(..., description="Localização do problema no texto ou planejamento")
    problema_identificado: str = Field(..., description="Diagnóstico da falha técnica ou metodológica")
    instrucao_correcao: str = Field(..., description="Orientações detalhadas para correção pelo agente")

class ParecerRevisaoGeralSchema(BaseModel):
    gate_avaliado: GateAvaliadoEnum
    agente_submetido: str
    status_decisao: StatusDecisaoEnum
    score_global: float = Field(..., ge=0, le=100)
    scores_por_criterio: ScoresPorCriterioSchema
    diagnostico_critico: str
    diretrizes_refatoracao: list[DiretrizRefatoracaoSchema] = Field(default_factory=list)
    autorizacao_avanco: bool

    @field_validator("autorizacao_avanco")
    @classmethod
    def validar_autorizacao(cls, v: bool, info) -> bool:
        status = info.data.get("status_decisao")
        score = info.data.get("score_global")
        if status == StatusDecisaoEnum.REJEITADO_EXIGE_REFATORACAO and v:
            raise ValueError("Não é permitido autorizar avanço quando status é REJEITADO_EXIGE_REFATORACAO")
        if score is not None and score < 85.0 and v and status not in (StatusDecisaoEnum.APROVADO_COM_RESSALVAS_MENORES, StatusDecisaoEnum.APROVADO):
            raise ValueError(f"Score {score} inferior a 85 não pode autorizar avanço sem aprovação formal")
        return v

class TipoDocumentoEnum(str, Enum):
    ARTIGO_CIENTIFICO = "ARTIGO_CIENTIFICO"
    PROJETO_TESE = "PROJETO_TESE"

class OutlineSubsectionSchema(BaseModel):
    titulo: str
    objetivo: str
    pontos_conteudo: list[str] = Field(default_factory=list)
    citation_ids: list[str] = Field(default_factory=list)
    dados_necessarios: list[str] = Field(default_factory=list)

class OutlineSectionSchema(BaseModel):
    titulo: str
    objetivo: str
    subsecoes: list[OutlineSubsectionSchema] = Field(default_factory=list)

class ResearchOutlineSchema(BaseModel):
    tese_central: str = ""
    problema_pesquisa: str = ""
    hipotese: str = ""
    metodologia_resumida: str = ""
    secoes: list[OutlineSectionSchema] = Field(default_factory=list)

class ExportIssueSchema(BaseModel):
    severidade: Literal["INFO", "WARNING", "ERROR"]
    pagina: int | None = None
    elemento: str
    problema: str
    sugestao: str

class ExportValidationReportSchema(BaseModel):
    status: Literal["APROVADO", "APROVADO_COM_ALERTAS", "REPROVADO"]
    pagina_total: int = 0
    issues: list[ExportIssueSchema] = Field(default_factory=list)
    formato: str = "pdf"
    renderer: str | None = None

class RefinementIterationSchema(BaseModel):
    ciclo: int
    score_antes: float
    score_depois: float
    deltas_por_criterio: dict[str, float] = Field(default_factory=dict)
    problemas_corrigidos: list[str] = Field(default_factory=list)
    regressions: list[str] = Field(default_factory=list)
    aceito: bool

class FigurePlanSchema(BaseModel):
    figure_id: str
    titulo: str
    tipo: Literal["GRAFICO", "CRONOLOGIA", "FLUXOGRAMA", "DIAGRAMA", "TABELA"]
    fonte_dados: str
    objetivo: str
    secao_destino: str
    verificavel: bool = True

class FigureArtifactSchema(BaseModel):
    figure_id: str
    titulo: str
    caminho: str
    formato: Literal["svg"] = "svg"
    fonte_dados: str
    secao_destino: str


class ReferenciaUsuarioSchema(BaseModel):
    tipo: Literal["artigo", "lei", "livro"]
    titulo: str = Field(..., min_length=2, max_length=300)
    autor: str = Field("", max_length=240)
    ano: str = Field("", max_length=20)
    referencia: str = Field("", max_length=400)
    trecho: str = Field(..., min_length=10, max_length=8000)


class NormaPlanaltoSchema(BaseModel):
    numero: str
    ano: str = ""
    url: str = ""
    ementa: str = ""
    dispositivos_alterados: list[str] = Field(default_factory=list)
    artigos_chave: list[str] = Field(default_factory=list)
    data_acesso: str = ""
    fonte: str = "planalto"


class AmostraJudicialSchema(BaseModel):
    """Seleção explícita recebida do coletor. Cada id é uma decisão, não uma menção."""
    consulta: str
    tribunal: str
    periodo: str
    criterio: str
    indicador: str
    registros: list[str]
    exclusoes: dict[str, str] = Field(default_factory=dict)
    positivos: list[str]

    @field_validator("consulta", "tribunal", "periodo", "criterio", "indicador")
    @classmethod
    def validar_texto(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Campo amostral vazio")
        return value.strip()

    def calcular(self) -> dict:
        ids = set(self.registros)
        positivos = set(self.positivos)
        if any(not key or key != key.strip() for key in ids):
            raise ValueError("Identificador inválido")
        if not self.exclusoes.keys() <= ids or any(not v.strip() for v in self.exclusoes.values()):
            raise ValueError("Exclusão sem registro ou justificativa")
        incluidos = sorted(ids - self.exclusoes.keys())
        if not incluidos or not positivos.issubset(incluidos) or len(positivos) != len(self.positivos):
            raise ValueError("Denominador ou numerador inválido")
        return {"ids": incluidos, "n": len(incluidos), "positivos": len(positivos),
                "duplicados": len(self.registros) - len(ids),
                "percentual": round(100 * len(positivos) / len(incluidos), 2)}


class DadoEmpiricoSchema(BaseModel):
    documento_conferido: bool = False
    indicador: str
    valor: str
    fonte_institucional: str
    ano: str = ""
    url: str = ""
    trecho_literal: str = ""


class BookEvidenceSchema(BaseModel):
    evidence_id: str
    book_id: str
    title: str
    author: str
    edition: str = ""
    chunk_index: int = 0
    page: int | None = None
    printed_page: str | None = None
    trecho: str = ""
    contexto_adjacente: str = ""
    argumento_sintese: str = ""
    secao_contribuicao: str = ""
    pertinente: bool = True


class DocumentoAcademicoState(BaseModel):
    _retomada_revisao: tuple | None = PrivateAttr(default=None)
    """Estado global compartilhado entre os nós de agentes do pipeline."""
    titulo: str = ""
    tema: str = ""
    idioma: Literal["pt", "es"] = "pt"
    tipo_documento: TipoDocumentoEnum = TipoDocumentoEnum.ARTIGO_CIENTIFICO
    autores: list[str] = Field(default_factory=list)
    filiacoes: list[str] = Field(default_factory=list)
    metodo_solicitado: Literal["automatico", "documental", "jurimetria"] = "automatico"
    metodo_executado: Literal["documental", "jurimetria", "pendente"] = "pendente"
    amostra_judicial: AmostraJudicialSchema | None = None
    parecer_banca: str = ""
    plano_contribuicao: dict[str, str] = Field(default_factory=dict)
    matriz_evidencias: list[dict[str, str]] = Field(default_factory=list)
    revisoes_secoes: dict[str, str] = Field(default_factory=dict)
    erro_contribuicao: str = ""
    diagnostico_redacao: list[str] = Field(default_factory=list)
    selecao_bibliografica: dict[str, Any] = Field(default_factory=dict)
    historico_pareceres: list[ParecerRevisaoGeralSchema] = Field(default_factory=list)
    versao_avaliada: str = ""
    orientacao_revisao: str = ""
    resumo: str = ""
    palavras_chave: list[str] = Field(default_factory=list)
    titulo_en: str = ""
    abstract: str = ""
    keywords: list[str] = Field(default_factory=list)
    conclusao: str = ""
    problema_pesquisa: str = ""
    hipotese: str = ""
    marco_teorico: str = ""
    desenho_metodologico: str = ""
    dados_jurimetria: dict[str, Any] = Field(default_factory=dict)
    precedentes_mcp: list[PrecedenteJudicialSchema] = Field(default_factory=list)
    artigos_pesquisados_web: list[ArtigoCientificoPesquisadoSchema] = Field(default_factory=list)
    referencias_registradas: list[ArtigoCientificoPesquisadoSchema] = Field(default_factory=list)
    estudos_empiricos_web: list[str] = Field(default_factory=list)
    dados_empiricos_oficiais: list[DadoEmpiricoSchema] = Field(default_factory=list)
    normas_planalto: list[NormaPlanaltoSchema] = Field(default_factory=list)
    capitulos: dict[str, str] = Field(default_factory=dict) # chave: titulo do capitulo/secao, valor: texto markdown
    pareceres_gates: dict[str, ParecerRevisaoGeralSchema] = Field(default_factory=dict)
    gate_atual: GateAvaliadoEnum = GateAvaliadoEnum.GATE_1_EPISTEMICO
    status_geral: str = "EM_ANDAMENTO"
    refatoracao_pendente: bool = False
    ciclos_refinamento: int = 0
    outline: ResearchOutlineSchema | None = None
    figuras: list[FigurePlanSchema] = Field(default_factory=list)
    livro_indicado_id: str | None = None
    livro_indicado_titulo: str = ""
    livro_indicado_autor: str = ""
    livro_indicado_edicao: str = ""
    livro_consulta_status: str = ""
    livro_consulta_motivo: str = ""
    evidencias_livro: list[BookEvidenceSchema] = Field(default_factory=list)
    evidencias_acervo_geral: list[BookEvidenceSchema] = Field(default_factory=list)
    referencias_usuario: list[ReferenciaUsuarioSchema] = Field(default_factory=list)
    web_pesquisa_executada: bool = False
    web_pesquisa_pendencia: str = ""

