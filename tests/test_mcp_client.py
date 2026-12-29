import json

import httpx
import pytest

from src.mcp_academic import AcademicDiscoveryMcpClient
from src.mcp_client import JurisprudenciaMcpClient
from src.mcp_datajud import DataJudMcpClient
from src.mcp_hub import AcademicMcpHub
from src.mcp_international import InternationalLegalMcpClient
from src.mcp_leis import LeisMcpClient
from src.rag_store import RagStore


@pytest.mark.asyncio
async def test_mcp_client_success():
    def handler(request: httpx.Request):
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "content": [
                    {"type": "text", "text": "## Precedente STJ REsp 1.845.234\nEmenta oficial..."}
                ]
            }
        }
        return httpx.Response(200, json=payload)

    transport = httpx.MockTransport(handler)
    client = JurisprudenciaMcpClient(mcp_url="http://mock-mcp:8787", transport=transport)
    
    res = await client.buscar_teses_vinculantes("Tema 1015")
    assert "REsp 1.845.234" in res
    assert "Ementa oficial" in res


@pytest.mark.asyncio
async def test_mcp_client_preserva_endpoint_mcp_ai_e_headers_builder():
    def handler(request: httpx.Request):
        assert str(request.url) == "https://api.mcp.ai/p_jurisprudencia?ms=1790691720000"
        assert request.headers["Authorization"] == "Bearer access-token"
        assert request.headers["X-Builder-Token"] == "builder-token"
        return httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": "OK"}]}},
        )

    client = JurisprudenciaMcpClient(
        mcp_url="https://api.mcp.ai/p_jurisprudencia?ms=1790691720000",
        bearer_token="access-token",
        builder_token="builder-token",
        transport=httpx.MockTransport(handler),
    )
    assert await client.pesquisar_ementas("segurança jurídica") == "OK"


@pytest.mark.asyncio
async def test_mcp_client_mcp_ai_rest_busca_jurisprudencia():
    def handler(request: httpx.Request):
        assert str(request.url) == "https://api.mcp.ai/api/jurisprudencia/buscar"
        assert request.headers["Authorization"] == "Bearer access-token"
        assert "X-Builder-Token" not in request.headers
        body = json.loads(request.content)
        assert body == {"termo": "segurança jurídica", "tribunais": ["STJ"], "max": 10}
        return httpx.Response(200, json={"resultados": [{"id": "resp-1"}]})

    client = JurisprudenciaMcpClient(
        mcp_url="https://api.mcp.ai/api/jurisprudencia/buscar",
        bearer_token="access-token",
        builder_token="builder-token",
        transport=httpx.MockTransport(handler),
    )
    result = await client.pesquisar_ementas("segurança jurídica", tribunal="STJ")
    assert '"resp-1"' in result

@pytest.mark.asyncio
async def test_mcp_client_fallback_on_unknown_tool():
    calls = []
    def handler(request: httpx.Request):
        import json
        body = json.loads(request.content.decode("utf-8"))
        calls.append(body["params"]["name"])
        if body["params"]["name"] == "ferramenta_inexistente":
            return httpx.Response(200, json={
                "jsonrpc": "2.0",
                "id": 1,
                "error": {
                    "code": -32602,
                    "message": "Unknown tool: ferramenta_inexistente"
                }
            })
        else:
            return httpx.Response(200, json={
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "content": [{"type": "text", "text": "Resultado do fallback de pesquisa"}]
                }
            })

    transport = httpx.MockTransport(handler)
    client = JurisprudenciaMcpClient(mcp_url="http://mock-mcp:8787", transport=transport)
    
    res = await client.call_tool("ferramenta_inexistente", {"query": "prescrição"})
    assert "Resultado do fallback de pesquisa" in res
    assert calls == ["ferramenta_inexistente", "pesquisar_jurisprudencia"]

def test_rag_store_save_and_load(tmp_path):
    store = RagStore(storage_dir=tmp_path)
    meta = {
        "id": "stj-resp-1845234-sp",
        "tipo": "acordao_precedente",
        "tribunal": "STJ",
        "tema_repetitivo": 1015
    }
    content = "# Precedente STJ > REsp 1.845.234/SP\n\n## Tese Fixada\nTexto da tese..."
    
    saved_path = store.salvar_documento("stj-resp-1845234-sp", meta, content)
    assert saved_path.exists()
    
    loaded_meta, loaded_body = store.carregar_documento("stj-resp-1845234-sp")
    assert loaded_meta["tribunal"] == "STJ"
    assert loaded_meta["tema_repetitivo"] == 1015
    assert "Texto da tese..." in loaded_body

    # Teste de verificação no corpus
    assert store.verificar_citacao_no_corpus("1.845.234") is True
    assert store.verificar_citacao_no_corpus("REsp Inexistente 9999999") is False

@pytest.mark.asyncio
async def test_mcp_client_placeholder_url_immediate_error():
    client = JurisprudenciaMcpClient(mcp_url="https://jurisprudencia.seu-dominio.workers.dev")
    with pytest.raises(RuntimeError, match="URL placeholder"):
        await client.call_tool("pesquisar_jurisprudencia", {"query": "teste"})

def test_rag_store_path_traversal_prevention(tmp_path):
    store = RagStore(storage_dir=tmp_path)
    # Tentar escapar do diretório usando ../../
    path_salvo = store.salvar_documento("../../documento_malicioso", {"tipo": "teste"}, "Corpo do texto")
    assert path_salvo.exists()
    # Deve estar estritamente contido dentro de tmp_path
    assert path_salvo.parent == tmp_path
    assert path_salvo.name == "documento_malicioso.md"


@pytest.mark.asyncio
async def test_leis_mcp_client_fallback_and_mock():
    client_local = LeisMcpClient(mcp_url=None)
    texto_art19 = await client_local.consultar_dispositivo_legal("Lei nº 11.340/2006", "19")
    assert "Art. 19" in texto_art19
    assert "Lei nº 14.550/2023" in texto_art19

    vigencia = await client_local.verificar_vigencia_norma("Lei nº 11.340/2006")
    assert vigencia["status"] == "VIGENTE_COM_ALTERACOES"
    assert any("14.550/2023" in a for a in vigencia.get("alteracoes_relevantes", []))

    def leis_handler(request: httpx.Request):
        return httpx.Response(200, json={
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "content": [{"type": "text", "text": "Art. 19 da Lei 11.340 retornado via Servidor Remoto MCP"}]
            }
        })

    client_mock = LeisMcpClient(mcp_url="http://mock-leis:8000", transport=httpx.MockTransport(leis_handler))
    resp = await client_mock.consultar_dispositivo_legal("Lei 11.340", "19")
    assert "Servidor Remoto MCP" in resp


@pytest.mark.asyncio
async def test_academic_mcp_client_crossref_and_openalex():
    def crossref(request):
        return httpx.Response(200, json={"message": {
            "DOI": "10.1590/1980-549720230001", "title": ["Pesquisa"], "container-title": ["Revista"],
            "author": [{"family": "Silva"}], "published": {"date-parts": [[2023]]},
        }})

    client = AcademicDiscoveryMcpClient(transport=httpx.MockTransport(crossref))
    client.endpoint = None
    res_doi = await client.validar_doi_crossref("10.1590/1980-549720230001")
    assert res_doi["valido"] is True
    assert "doi" in res_doi

    def academic_handler(request: httpx.Request):
        return httpx.Response(200, json={
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "content": [{
                    "type": "text",
                    "text": json.dumps([{
                        "title": "A Eficácia das Medidas Protetivas",
                        "authors": "Doutor Silva",
                        "year": "2024",
                        "journal": "Revista Qualis A1",
                        "doi": "https://doi.org/10.1234/rev.v1i1",
                        "abstract": "Estudo empírico sobre a Lei 14.550/2023."
                    }])
                }]
            }
        })

    client_mock = AcademicDiscoveryMcpClient(
        mcp_url="http://mock-academic:8000",
        transport=httpx.MockTransport(academic_handler)
    )
    artigos = await client_mock.buscar_artigos_openalex("violencia domestica", limite=1)
    assert len(artigos) == 1
    assert artigos[0].titulo == "A Eficácia das Medidas Protetivas"
    assert artigos[0].fonte_pesquisa == "openalex-mcp"


@pytest.mark.asyncio
async def test_datajud_mcp_client_volumetria():
    client_local = DataJudMcpClient(mcp_url=None)
    dados = await client_local.consultar_volumetria_datajud("STJ", "violencia doméstica contra a mulher")
    assert dados["total_processos_distribuidos_ano"] > 100000
    assert "DataJud" in dados["fonte"]

    painel_prosa = await client_local.gerar_painel_jurimetria_empirica("Violência Doméstica", tribunal="STJ")
    assert "Conforme dados consolidados da Base Nacional de Dados do Poder Judiciário" in painel_prosa
    assert "STJ" in painel_prosa

    def datajud_handler(request: httpx.Request):
        return httpx.Response(200, json={
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "content": [{"type": "text", "text": "{\"total_processos_distribuidos_ano\": 500000, \"fonte\": \"DataJud Remoto\"}"}]
            }
        })

    client_mock = DataJudMcpClient(mcp_url="http://mock-datajud:8000", transport=httpx.MockTransport(datajud_handler))
    res = await client_mock.consultar_volumetria_datajud("TJSP", "violência doméstica")
    assert res.get("total_processos_distribuidos_ano") == 500000


@pytest.mark.asyncio
async def test_international_mcp_client_corte_idh():
    client_local = InternationalLegalMcpClient(mcp_url=None)
    idh_text = await client_local.pesquisar_corte_idh("violência contra a mulher e feminicídio")
    assert "Caso Márcia Barbosa de Souza" in idh_text
    assert "Caso Maria da Penha" in idh_text
    assert "Corte Interamericana de Direitos Humanos" in idh_text

    def int_handler(request: httpx.Request):
        return httpx.Response(200, json={
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "content": [{"type": "text", "text": "Precedente Corte IDH retornado pelo servidor remoto."}]
            }
        })

    client_mock = InternationalLegalMcpClient(mcp_url="http://mock-international:8000", transport=httpx.MockTransport(int_handler))
    res = await client_mock.pesquisar_corte_idh("direitos humanos")
    assert "servidor remoto" in res


def test_academic_mcp_hub_status():
    hub = AcademicMcpHub()
    status = hub.status_conectores()

    assert "jurisprudencia" in status
    assert "leis" in status
    assert "academic" in status
    assert "datajud" in status
    assert "international" in status

    assert 3 in status["datajud"]["gates"]
    assert 2 in status["academic"]["gates"]
    assert 5 in status["academic"]["gates"]
    assert 4 in status["leis"]["gates"]


@pytest.mark.asyncio
async def test_mcp_ai_streamable_http_sse_and_tool_mapping():
    captured = {}

    def sse_handler(request: httpx.Request):
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        sse_body = (
            "event: message\n"
            'data: {"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text","text":"Tema 1249 STJ localizado via mcp.ai"}]}}\n\n'
        )
        return httpx.Response(200, text=sse_body, headers={"Content-Type": "text/event-stream"})

    client = JurisprudenciaMcpClient(
        mcp_url="https://api.mcp.ai/p_jurisprudencia?ms=1797997980000",
        transport=httpx.MockTransport(sse_handler),
    )
    res = await client.buscar_teses_vinculantes("Lei Maria da Penha")
    assert captured["url"] == "https://api.mcp.ai/p_jurisprudencia?ms=1797997980000"
    assert captured["body"]["params"]["name"] == "jurisprudencia_temas"
    assert captured["body"]["params"]["arguments"] == {"termo": "Lei Maria da Penha"}
    assert "Tema 1249 STJ localizado via mcp.ai" in res
