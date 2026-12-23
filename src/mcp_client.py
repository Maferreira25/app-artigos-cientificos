import httpx
import json
import re
from typing import Optional, Dict, Any, List
from urllib.parse import urlsplit, urlunsplit

class JurisprudenciaMcpClient:
    """Cliente assíncrono padrão MCP (Model Context Protocol) para pesquisa jurídica."""
    
    def __init__(
        self,
        mcp_url: Optional[str] = None,
        bearer_token: Optional[str] = None,
        builder_token: Optional[str] = None,
        timeout: float = 120.0,
        transport: Optional[httpx.AsyncBaseTransport] = None
    ):
        if mcp_url is None:
            from src.config import config
            mcp_url = config.mcp_url
        if bearer_token is None:
            from src.config import config
            bearer_token = config.mcp_bearer_token
        if builder_token is None:
            from src.config import config
            builder_token = config.mcp_builder_token

        parts = urlsplit(mcp_url)
        path = parts.path or ""
        if path in ("", "/"):
            path = "/mcp"
        self.endpoint = urlunsplit((parts.scheme, parts.netloc, path, parts.query, parts.fragment))
        self.timeout = timeout
        self.transport = transport
        self.headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "Doutorado-Pipeline-Client/1.2"
        }
        if bearer_token:
            self.headers["Authorization"] = f"Bearer {bearer_token}"
        if builder_token:
            self.headers["X-Builder-Token"] = builder_token

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        """Executa ferramenta remota via JSON-RPC 2.0 com fallback automático resiliente."""
        # Se for a URL de exemplo placeholder, acionar fallback imediatamente
        if "seu-dominio" in self.endpoint:
            raise RuntimeError("Servidor MCP apontado para URL placeholder (.env precisa ser configurado com endpoint real)")

        if self._is_mcp_ai_rest_endpoint():
            return await self._call_mcp_ai_rest(arguments)

        effective_tool, effective_args = self._map_mcp_ai_tool(tool_name, arguments)

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": effective_tool,
                "arguments": effective_args
            }
        }

        timeout_cfg = httpx.Timeout(self.timeout, connect=5.0)
        async with httpx.AsyncClient(timeout=timeout_cfg, transport=self.transport) as client:
            response = await client.post(self.endpoint, json=payload, headers=self.headers)
            response.raise_for_status()
            data = self._parse_mcp_response(response)

        # Tratamento de erro JSON-RPC e fallback automático
        if "error" in data and data["error"]:
            err = data["error"]
            err_code = err.get("code")
            err_msg = err.get("message", "Erro MCP")
            
            # Fallback resiliente caso ferramenta específica falhe ou não seja reconhecida
            if err_code == -32602 or "Unknown tool" in err_msg or "not found" in err_msg.lower():
                fallback_query = (
                    arguments.get("query")
                    or arguments.get("tema")
                    or arguments.get("tese")
                    or arguments.get("norma")
                )
                if fallback_query and tool_name != "pesquisar_jurisprudencia":
                    return await self.call_tool("pesquisar_jurisprudencia", {"query": str(fallback_query)})
            
            raise RuntimeError(f"Erro MCP [{err_code}]: {err_msg}")

        result = data.get("result", {})
        if result.get("isError"):
            raise RuntimeError(f"Falha de execução na Tool MCP: {result}")

        contents = result.get("content", [])
        texts = [c.get("text", "") for c in contents if c.get("type") == "text"]
        return "\n".join(texts)

    def _is_mcp_ai_rest_endpoint(self) -> bool:
        parts = urlsplit(self.endpoint)
        return parts.netloc.lower() == "api.mcp.ai" and parts.path.endswith("/jurisprudencia/buscar")

    def _is_mcp_ai_protocol_endpoint(self) -> bool:
        parts = urlsplit(self.endpoint)
        return parts.netloc.lower() == "api.mcp.ai" and not self._is_mcp_ai_rest_endpoint()

    def _map_mcp_ai_tool(self, tool_name: str, arguments: Dict[str, Any]) -> tuple[str, Dict[str, Any]]:
        """Mapeia nomes legados de ferramentas para os nomes nativos do servidor mcp.ai."""
        if not self._is_mcp_ai_protocol_endpoint():
            return tool_name, arguments

        termo = (
            arguments.get("termo")
            or arguments.get("query")
            or arguments.get("tema")
            or arguments.get("tese")
            or arguments.get("norma")
        )
        if tool_name == "buscar_precedentes_qualificados":
            return "jurisprudencia_temas", {"termo": str(termo or "")}
        if tool_name in {
            "pesquisar_jurisprudencia",
            "linha_do_tempo_precedentes",
            "listar_overruling_tema",
            "analisar_jurimetria",
            "analisar_tese_juridica",
            "comparar_teses_juridicas",
            "buscar_citacoes_dispositivo",
        }:
            mapped: Dict[str, Any] = {"termo": str(termo or "")}
            tribunal = arguments.get("tribunal") or arguments.get("tribunais")
            if tribunal:
                mapped["tribunais"] = tribunal if isinstance(tribunal, list) else [tribunal]
            return "jurisprudencia_buscar", mapped
        return tool_name, arguments

    @staticmethod
    def _parse_mcp_response(response: httpx.Response) -> Dict[str, Any]:
        """Decodifica resposta JSON padrão ou Streamable HTTP (text/event-stream)."""
        content_type = response.headers.get("content-type", "").lower()
        if "text/event-stream" in content_type or response.text.lstrip().startswith("event:"):
            for line in response.text.splitlines():
                if line.startswith("data:"):
                    raw_json = line[len("data:"):].strip()
                    if raw_json:
                        return json.loads(raw_json)
        return response.json()

    @staticmethod
    def _redact_error_detail(detail: str) -> str:
        return re.sub(r"(sk_live_)[A-Za-z0-9_-]+", r"\1[REDACTED]", detail)

    async def _call_mcp_ai_rest(self, arguments: Dict[str, Any]) -> str:
        """Consulta o endpoint REST documentado do MCP.ai Jurisprudência."""
        termo = arguments.get("query") or arguments.get("tema") or arguments.get("tese") or arguments.get("norma")
        if not termo:
            raise ValueError("A consulta MCP.ai exige um termo de pesquisa.")

        payload: Dict[str, Any] = {"termo": str(termo), "max": int(arguments.get("max", 10))}
        tribunal = arguments.get("tribunal") or arguments.get("tribunais")
        if tribunal:
            payload["tribunais"] = tribunal if isinstance(tribunal, list) else [tribunal]
        for key in ("tipo", "data_de", "data_ate", "ordenar"):
            if arguments.get(key) is not None:
                payload[key] = arguments[key]

        headers = dict(self.headers)
        headers.pop("X-Builder-Token", None)
        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
            response = await client.post(self.endpoint, json=payload, headers=headers)
            if response.is_error:
                detail = self._redact_error_detail(response.text[:500])
                raise RuntimeError(f"Falha HTTP no MCP.ai [{response.status_code}]: {detail}")
            data = response.json()
        return json.dumps(data, ensure_ascii=False)

    # Métodos de Conveniência Acadêmica e Jurisprudencial
    async def buscar_teses_vinculantes(self, tema: str) -> str:
        """Mapeia teses de Repercussão Geral (STF) e Recursos Repetitivos (STJ)."""
        return await self.call_tool("buscar_precedentes_qualificados", {"tema": tema, "max_wait_seconds": 60})

    async def obter_linha_do_tempo(self, tema: str) -> str:
        """Constrói a evolução histórica da jurisprudência em linha do tempo."""
        return await self.call_tool("linha_do_tempo_precedentes", {"tema": tema, "max_wait_seconds": 90})

    async def mapear_overruling(self, tema: str) -> str:
        """Identifica viragens jurisprudenciais (overruling) e mutações constitucionais."""
        return await self.call_tool("listar_overruling_tema", {"tema": tema, "max_wait_seconds": 90})

    async def extrair_jurimetria(self, tema: str, tribunal: str = "STJ") -> str:
        """Extrai distribuição quantitativa de decisões por órgão fracionário e relator."""
        return await self.call_tool("analisar_jurimetria", {"tema": tema, "tribunal": tribunal, "max_wait_seconds": 60})

    async def pesquisar_ementas(self, query: str, tribunal: Optional[str] = None) -> str:
        """Busca ementas e fundamentações oficiais de julgados."""
        args: Dict[str, Any] = {"query": query}
        if tribunal:
            args["tribunal"] = tribunal
        return await self.call_tool("pesquisar_jurisprudencia", args)

    async def buscar_citacoes_dispositivo(self, norma: str, artigo: str) -> str:
        """Verifica a interpretação jurisprudencial de um dispositivo legal controvertido."""
        return await self.call_tool("buscar_citacoes_dispositivo", {"norma": norma, "artigo": artigo})

    async def analisar_tese_juridica(self, tese: str, tribunal: str = "STJ") -> str:
        """Testa pontos de vulnerabilidade da tese contra a jurisprudência dominante."""
        return await self.call_tool("analisar_tese_juridica", {"tese": tese, "tribunal": tribunal})

    async def comparar_teses(self, tese_a: str, tese_b: str) -> str:
        """Compara teses antagônicas para subsidiar tópicos dialéticos."""
        return await self.call_tool("comparar_teses_juridicas", {"tese_a": tese_a, "tese_b": tese_b})
