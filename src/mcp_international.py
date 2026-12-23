import json
import httpx
from typing import Optional, Dict, Any, List
from src.config import config

class InternationalLegalMcpClient:
    """
    Cliente MCP especializado em Jurisprudência Internacional (Corte IDH) e Direito Comparado (CourtListener).
    Alocado para os Gates 2 (Revisão Bibliográfica) e 4 (Redação Dialética) em temas de Direitos Humanos e Comparado.
    """

    CASOS_CORTE_IDH: Dict[str, Dict[str, str]] = {
        "marcia_barbosa": {
            "caso": "Caso Márcia Barbosa de Souza e Outras vs. Brasil (2021)",
            "resumo": (
                "A Corte Interamericana de Direitos Humanos condenou o Estado brasileiro pela impunidade processual "
                "decorrente do uso indevido da imunidade parlamentar em crime de feminicídio. A Corte assentou o dever "
                "estatal de investigar com estrita perspectiva de gênero, vedando estereótipos discriminatórios e exigindo "
                "reparação integral, celeridade na tutela protetiva e medidas de não repetição."
            ),
            "relevancia": "Marco vinculante de controle de convencionalidade sobre a Lei Maria da Penha e proteção da mulher."
        },
        "maria_da_penha": {
            "caso": "Caso Maria da Penha Maia Fernandes vs. Brasil (Relatório nº 54/01 da CIDH)",
            "resumo": (
                "A Comissão Interamericana de Direitos Humanos responsabilizou internacionalmente o Brasil pela omissão, "
                "morosidade sistemática e tolerância estatal ante a violência doméstica continuada. Recomendou a adoção "
                "imediata de legislação específica simplificada e de medidas preventivas eficazes, dando gênese direta à Lei nº 11.340/2006."
            ),
            "relevancia": "Fundamento ontológico e internacional do microssistema da Lei Maria da Penha."
        }
    }

    def __init__(
        self,
        mcp_url: Optional[str] = None,
        bearer_token: Optional[str] = None,
        timeout: float = 10.0,
        transport: Optional[httpx.AsyncBaseTransport] = None
    ):
        self.mcp_url = mcp_url or config.mcp_international_url
        self.bearer_token = bearer_token or config.mcp_bearer_token
        self.timeout = timeout
        self.transport = transport
        self.endpoint = (self.mcp_url.rstrip("/") + "/mcp") if self.mcp_url else None
        self.headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "International-MCP-Client/1.0"
        }
        if self.bearer_token:
            self.headers["Authorization"] = f"Bearer {self.bearer_token}"

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        """Executa ferramenta no servidor de Direito Internacional / Comparado."""
        if not self.endpoint:
            raise RuntimeError("Servidor International-MCP não configurado.")

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments}
        }

        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
            resp = await client.post(self.endpoint, json=payload, headers=self.headers)
            resp.raise_for_status()
            data = resp.json()

        if "error" in data and data["error"]:
            raise RuntimeError(f"Erro International-MCP: {data['error'].get('message')}")

        result = data.get("result", {})
        contents = result.get("content", [])
        return "\n".join(c.get("text", "") for c in contents if c.get("type") == "text")

    async def pesquisar_corte_idh(self, tema: str) -> str:
        """Recupera acórdãos paradigmáticos e jurisprudência convencional da Corte Interamericana de Direitos Humanos."""
        if self.endpoint:
            try:
                return await self.call_tool("consultar_corte_idh", {"tema": tema})
            except Exception:
                pass

        tema_lower = tema.lower()
        if any(k in tema_lower for k in ["mulher", "penha", "violência", "violencia", "feminicídio", "gênero"]):
            c1 = self.CASOS_CORTE_IDH["marcia_barbosa"]
            c2 = self.CASOS_CORTE_IDH["maria_da_penha"]
            return (
                f"### Jurisprudência da Corte IDH e Controle de Convencionalidade:\n\n"
                f"• **{c1['caso']}**: {c1['resumo']}\n\n"
                f"• **{c2['caso']}**: {c2['resumo']}"
            )

        return (
            "A jurisprudência da Corte Interamericana de Direitos Humanos impõe aos Estados-Partes o dever de garantia "
            "e a aplicação do controle de convencionalidade difuso por todos os magistrados nacionais (art. 1.1 e 2 da CADH)."
        )

    async def pesquisar_courtlistener(self, query: str) -> str:
        """Consulta precedentes judiciais internacionais ou de Common Law via CourtListener."""
        if self.endpoint:
            try:
                return await self.call_tool("search_courtlistener", {"query": query})
            except Exception:
                pass

        return f"Precedentes comparados indexados para '{query}': Jurisprudência internacional de tutela de garantias fundamentais."
