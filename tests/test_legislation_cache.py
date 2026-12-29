import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from src.legislation_cache import recuperar_normas
from src.planalto_client import PlanaltoLegislationClient
from src.schemas import NormaPlanaltoSchema


def norma():
    return NormaPlanaltoSchema(
        numero="11.340/2006", ano="2006", data_acesso="25 dez. 2026",
        url=PlanaltoLegislationClient.construir_urls_planalto("11.340", "2006")[0],
        artigos_chave=["Art. 1º Esta lei estabelece um procedimento."],
    )


@pytest.mark.asyncio
async def test_cache_tema_isolamento_validade_e_preferencia_online(tmp_path):
    client = AsyncMock()
    atual = norma()
    nova = atual.model_copy(update={"artigos_chave": ["Art. 2º Outra redação."]})
    client.buscar_normas_recentes.side_effect = [[atual], [], httpx.ReadTimeout("x"), [nova], [], [], []]
    assert await recuperar_normas(client, tmp_path, "Tema A", []) == [atual]
    assert not await recuperar_normas(client, tmp_path, "Tema B", [])
    copia, = await recuperar_normas(client, tmp_path, " tema  a ", [])
    assert copia.fonte == "planalto_cache" and copia.data_acesso == atual.data_acesso
    assert await recuperar_normas(client, tmp_path, "Tema A", []) == [nova]
    arquivo, = (tmp_path / ".legislacao").glob("*.json")
    dados = json.loads(arquivo.read_text(encoding="utf8"))
    assert dados["normas"][0]["artigos_chave"] == nova.artigos_chave
    for invalido in [dict(dados, instante=0), dict(dados, consulta="outra"), dict(dados, normas=[{}])]:
        arquivo.write_text(json.dumps(invalido), encoding="utf8")
        assert not await recuperar_normas(client, tmp_path, "Tema A", [])


@pytest.mark.asyncio
@pytest.mark.parametrize("mudanca", [{"url": "https://falso.example/lei"}, {"artigos_chave": []},
                                      {"fonte": "planalto_cache"}, {"numero": "11.341/2006"}])
async def test_nao_armazena_fonte_inadequada(tmp_path, mudanca):
    client = AsyncMock()
    client.buscar_normas_recentes.return_value = [norma().model_copy(update=mudanca)]
    await recuperar_normas(client, tmp_path, "Tema", [])
    assert not (tmp_path / ".legislacao").exists()


@pytest.mark.asyncio
async def test_gravacoes_concorrentes_e_arquivo_corrompido(tmp_path):
    client = AsyncMock()
    client.buscar_normas_recentes.return_value = [norma()]
    await asyncio.gather(*(recuperar_normas(client, tmp_path, "Tema", []) for _ in range(5)))
    arquivo, = (tmp_path / ".legislacao").iterdir()
    client.buscar_normas_recentes.return_value = []
    assert (await recuperar_normas(client, tmp_path, "Tema", []))[0].fonte == "planalto_cache"
    arquivo.write_text("{", encoding="utf8")
    assert await recuperar_normas(client, tmp_path, "Tema", []) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("resposta", ["igual", "mudou", "falha"])
async def test_revalidacao_exige_mesmo_texto_e_consulta_real(resposta):
    copia = norma().model_copy(update={"fonte": "planalto_cache"})
    client = PlanaltoLegislationClient()
    texto = copia.artigos_chave[0] if resposta == "igual" else "Art. 2º Redação divergente da primeira."
    html = f"<p>{texto}</p>"
    client._cache_html[copia.url] = "antigo"
    client._fetch_html = AsyncMock(return_value=None if resposta == "falha" else html)
    final, = await client.resolver_normas_citadas("Lei 11.340/2006", [copia])
    assert copia.url not in client._cache_html
    assert final.fonte == ("planalto" if resposta == "igual" else "planalto_cache")
