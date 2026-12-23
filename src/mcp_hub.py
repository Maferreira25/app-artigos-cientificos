from typing import Optional, Dict, Any
from src.mcp_client import JurisprudenciaMcpClient
from src.mcp_leis import LeisMcpClient
from src.mcp_academic import AcademicDiscoveryMcpClient
from src.mcp_datajud import DataJudMcpClient
from src.mcp_international import InternationalLegalMcpClient

class AcademicMcpHub:
    """
    Hub Unificado de Federação MCP para Artigos Científicos e Teses de Doutorado.
    Gerencia os conectores especializados e garante a separação de responsabilidades (SRP) por Gate.
    """

    def __init__(
        self,
        jurisprudencia: Optional[JurisprudenciaMcpClient] = None,
        leis: Optional[LeisMcpClient] = None,
        academic: Optional[AcademicDiscoveryMcpClient] = None,
        datajud: Optional[DataJudMcpClient] = None,
        international: Optional[InternationalLegalMcpClient] = None,
    ):
        self.jurisprudencia = jurisprudencia or JurisprudenciaMcpClient()
        self.leis = leis or LeisMcpClient()
        self.academic = academic or AcademicDiscoveryMcpClient()
        self.datajud = datajud or DataJudMcpClient()
        self.international = international or InternationalLegalMcpClient()

    def status_conectores(self) -> Dict[str, Dict[str, Any]]:
        """Retorna o status e atribuição funcional de cada servidor MCP no pipeline."""
        return {
            "jurisprudencia": {
                "nome": "JurisprudênciaIA MCP (STF/STJ)",
                "gates": [1, 2, 4, 5],
                "ativo": bool(self.jurisprudencia.endpoint),
                "url": self.jurisprudencia.endpoint or "Mock/Local",
                "funcao": "Precedentes qualificados, repetitivos e viragens jurisprudenciais"
            },
            "leis": {
                "nome": "Leis-MCP (LexML / Planalto)",
                "gates": [1, 4, 5],
                "ativo": bool(self.leis.endpoint),
                "url": self.leis.endpoint or "Base LexML Local",
                "funcao": "Texto exato ipsis litteris de leis federais e vigência normativa"
            },
            "academic": {
                "nome": "Academic-MCP (OpenAlex / Crossref / Semantic Scholar / Zotero)",
                "gates": [2, 5],
                "ativo": bool(self.academic.endpoint),
                "url": self.academic.endpoint or "OpenAlex & Crossref REST",
                "funcao": "Revisão sistemática PRISMA, acervo de 270M+ de artigos e validação de DOI"
            },
            "datajud": {
                "nome": "DataJud-MCP (CNJ - Base Nacional)",
                "gates": [3],
                "ativo": bool(self.datajud.endpoint),
                "url": self.datajud.endpoint or "Painel DataJud/CNJ",
                "funcao": "Jurimetria descritiva e volumetria empírica de processos"
            },
            "international": {
                "nome": "International-MCP (Corte IDH / CourtListener)",
                "gates": [2, 4],
                "ativo": bool(self.international.endpoint),
                "url": self.international.endpoint or "Repositório Convencional IDH",
                "funcao": "Controle de convencionalidade, Corte IDH e direito comparado"
            }
        }
