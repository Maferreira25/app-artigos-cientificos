from enum import Enum
from typing import List, Dict, Any, Optional, Literal
from pydantic import BaseModel, Field, field_validator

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
    origem: Optional[str] = None
    tribunal: str = Field(..., description="Tribunal de origem (ex: STF, STJ, TJSP)")
    processo: str = Field(..., description="Classe e número processual (ex: REsp 1.845.234/SP)")
    relator: str = Field(..., description="Nome do Ministro ou Desembargador Relator")
    data_julgamento: str = Field(..., description="Data do julgamento (AAAA-MM-DD)")
    ementa: str = Field(..., description="Texto oficial da ementa do julgado")
    trecho_fundamentacao: Optional[str] = Field(None, description="Trecho literal de fundamentação do voto")
    link_oficial: Optional[str] = Field(None, description="URL pública oficial do acórdão")

class ArtigoCientificoPesquisadoSchema(BaseModel):
    titulo: str = Field(..., description="Título do artigo científico ou obra doutrinária")
    autores: str = Field(..., description="Nome dos autores")
    ano: Optional[str] = Field(None, description="Ano de publicação")
    periodico_ou_repositorio: str = Field(..., description="Nome do periódico, repositório ou editora (ex: SciELO, BDJur/STJ, PUC)")
    doi_ou_url: Optional[str] = Field(None, description="Link DOI ou URL pública oficial")
    resumo_doutrinario: Optional[str] = Field(None, description="Resumo ou síntese das teses do artigo")
    fonte_pesquisa: str = Field("openalex", description="Base de dados de origem (openalex, crossref, bdjur, scielo)")
    id_citacao: Optional[str] = Field(None, description="Identificador estavel normalizado da fonte")
    trecho_evidencia: Optional[str] = Field(None, description="Trecho ou evidencia que sustenta o uso da fonte")
    origem: Optional[str] = Field(None, description="Origem efetiva da fonte no pipeline")
    verificada: bool = Field(False, description="Indica se a fonte foi validada pelo coletor")
    confianca: Optional[float] = Field(None, ge=0, le=1, description="Confianca normalizada na fonte")

class JurisprudenciaMcpPayloadSchema(BaseModel):
    tool_executada: str = Field(..., description="Nome da ferramenta MCP executada")
    parametros_consulta: Dict[str, Any] = Field(default_factory=dict, description="Parâmetros enviados à tool")
    tese_principal: str = Field(..., description="Síntese dogmática ou tese vinculante fixada")
    precedentes: List[PrecedenteJudicialSchema] = Field(default_factory=list, description="Lista de precedentes autênticos")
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
    diretrizes_refatoracao: List[DiretrizRefatoracaoSchema] = Field(default_factory=list)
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
    pontos_conteudo: List[str] = Field(default_factory=list)
    citation_ids: List[str] = Field(default_factory=list)
    dados_necessarios: List[str] = Field(default_factory=list)

class OutlineSectionSchema(BaseModel):
    titulo: str
    objetivo: str
    subsecoes: List[OutlineSubsectionSchema] = Field(default_factory=list)

class ResearchOutlineSchema(BaseModel):
    tese_central: str = ""
    problema_pesquisa: str = ""
    hipotese: str = ""
    metodologia_resumida: str = ""
    secoes: List[OutlineSectionSchema] = Field(default_factory=list)

class ExportIssueSchema(BaseModel):
    severidade: Literal["INFO", "WARNING", "ERROR"]
    pagina: Optional[int] = None
    elemento: str
    problema: str
    sugestao: str

class ExportValidationReportSchema(BaseModel):
    status: Literal["APROVADO", "APROVADO_COM_ALERTAS", "REPROVADO"]
    pagina_total: int = 0
    issues: List[ExportIssueSchema] = Field(default_factory=list)
    formato: str = "pdf"
    renderer: Optional[str] = None

class RefinementIterationSchema(BaseModel):
    ciclo: int
    score_antes: float
    score_depois: float
    deltas_por_criterio: Dict[str, float] = Field(default_factory=dict)
    problemas_corrigidos: List[str] = Field(default_factory=list)
    regressions: List[str] = Field(default_factory=list)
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


class NormaPlanaltoSchema(BaseModel):
    numero: str
    ano: str = ""
    url: str = ""
    ementa: str = ""
    dispositivos_alterados: List[str] = Field(default_factory=list)
    data_acesso: str = ""
    fonte: str = "planalto"


class BookEvidenceSchema(BaseModel):
    evidence_id: str
    book_id: str
    title: str
    author: str
    edition: str = ""
    chunk_index: int = 0
    page: Optional[int] = None
    printed_page: Optional[str] = None
    trecho: str = ""
    contexto_adjacente: str = ""
    argumento_sintese: str = ""
    secao_contribuicao: str = ""
    pertinente: bool = True


class DocumentoAcademicoState(BaseModel):
    """Estado global compartilhado entre os nós de agentes do pipeline."""
    titulo: str = ""
    tema: str = ""
    idioma: Literal["pt", "es"] = "pt"
    tipo_documento: TipoDocumentoEnum = TipoDocumentoEnum.ARTIGO_CIENTIFICO
    autores: List[str] = Field(default_factory=lambda: [
        "Pesquisador Acadêmico (Doutorando em Direito)",
        "Prof. Orientador Dr. (Docente Permanente do Programa de Pós-Graduação)"
    ])
    filiacoes: List[str] = Field(default_factory=lambda: [
        "Pontifícia Universidade Católica - Programa de Pós-Graduação Stricto Sensu em Direito",
        "Pontifícia Universidade Católica - Escola de Direito e Sociedade"
    ])
    resumo: str = ""
    palavras_chave: List[str] = Field(default_factory=list)
    titulo_en: str = ""
    abstract: str = ""
    keywords: List[str] = Field(default_factory=list)
    conclusao: str = ""
    problema_pesquisa: str = ""
    hipotese: str = ""
    marco_teorico: str = ""
    desenho_metodologico: str = ""
    dados_jurimetria: Dict[str, Any] = Field(default_factory=dict)
    precedentes_mcp: List[PrecedenteJudicialSchema] = Field(default_factory=list)
    artigos_pesquisados_web: List[ArtigoCientificoPesquisadoSchema] = Field(default_factory=list)
    referencias_registradas: List[ArtigoCientificoPesquisadoSchema] = Field(default_factory=list)
    estudos_empiricos_web: List[str] = Field(default_factory=list)
    normas_planalto: List[NormaPlanaltoSchema] = Field(default_factory=list)
    capitulos: Dict[str, str] = Field(default_factory=dict) # chave: titulo do capitulo/secao, valor: texto markdown
    pareceres_gates: Dict[str, ParecerRevisaoGeralSchema] = Field(default_factory=dict)
    gate_atual: GateAvaliadoEnum = GateAvaliadoEnum.GATE_1_EPISTEMICO
    status_geral: str = "EM_ANDAMENTO"
    refatoracao_pendente: bool = False
    ciclos_refinamento: int = 0
    outline: Optional[ResearchOutlineSchema] = None
    figuras: List[FigurePlanSchema] = Field(default_factory=list)
    livro_indicado_id: Optional[str] = None
    livro_indicado_titulo: str = ""
    livro_indicado_autor: str = ""
    livro_indicado_edicao: str = ""
    livro_consulta_status: str = ""
    livro_consulta_motivo: str = ""
    evidencias_livro: List[BookEvidenceSchema] = Field(default_factory=list)
    evidencias_acervo_geral: List[BookEvidenceSchema] = Field(default_factory=list)
    web_pesquisa_executada: bool = False
    web_pesquisa_pendencia: str = ""

