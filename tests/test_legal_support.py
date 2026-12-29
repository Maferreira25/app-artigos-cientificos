import json
from unittest.mock import AsyncMock

import httpx
import pytest

from src.agents.defense_validator_agent import DefenseValidatorAgent
from src.config import selected_models
from src.llm import LlmClient
from src.rag_store import RagStore
from src.schemas import DocumentoAcademicoState, NormaPlanaltoSchema


@pytest.fixture
def documento():
    artigos = [
        "Art. 12-D. A autoridade responsável é: I – o juiz; II – o delegado na hipótese legal.",
        "Art. 22. O juiz decide. § 1º A decisão exige motivação.",
        "§ 2º O prazo  depende de avaliação. § 3º Aplica-se o § 2º deste artigo.",
        "Art. 23. A regra remete ao art. 22.",
    ]
    norma = NormaPlanaltoSchema(numero="111/2026", url="https://example.org/lei", artigos_chave=artigos)
    return DocumentoAcademicoState(
        normas_planalto=[norma],
        capitulos={"Análise": "O art. 22, § 2º, estabelece prazo incondicional."},
        matriz_evidencias=[dict(fonte=f"L{i+1}", trecho=artigos[i],
                                referencia=f"Lei {norma.numero} — {norma.url}") for i in [2, 0, 3, 1]])


def resposta(ids, **campos):
    item = {"trechos": ids, "justificativa": "O prazo é condicionado.", "sustentada": True}
    item.update(campos)
    return json.dumps({"apontamentos": [], "suporte_legal": {"S1P1": item}})


def banca(tmp_path, retorno):
    cliente = AsyncMock(api_key="fixture")
    cliente.generate.return_value = retorno
    return DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), cliente)


@pytest.mark.asyncio
@pytest.mark.parametrize("sustentada", [True, False])
async def test_resolve_ids_sem_transcricao_e_preserva_fonte(documento, tmp_path, sustentada):
    antes = documento.model_dump()
    agente = banca(tmp_path, resposta({"22 §2": "L3.1"}, sustentada=sustentada))
    erros, parecer = await agente.submeter_a_banca_sintetica(documento)
    agente.llm_client.generate.assert_awaited_once()
    prompt = agente.llm_client.generate.await_args.kwargs["prompt"]
    assert '"L3.1": "§ 2º O prazo  depende de avaliação."' in prompt
    assert '"L3.2": "§ 3º Aplica-se o § 2º deste artigo."' in prompt
    assert '"L1.3": "II – o delegado na hipótese legal."' in prompt
    assert "cópia literal do dispositivo" not in prompt
    assert "S1P1" in parecer and "L3.1" in parecer and "§ 2º O prazo  depende de avaliação." in parecer
    assert "L2.1" not in parecer and "L3.2" not in parecer
    assert documento.model_dump() == antes
    if sustentada:
        assert not erros
    else:
        assert len(erros) == 1 and erros[0].startswith("JUR-01 S1P1")
        assert "L3.1" in erros[0] and "§ 2º O prazo  depende de avaliação." in erros[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("ids,extras", [
    ([], {}), (None, {}), ("L3.1", {}), ({"22 §2": None}, {}), ({"22 §2": {}}, {}),
    ({"22 §2": ["L3.1", "L3.1"]}, {}), ({"22 §2": "L3.0"}, {}), ({"22 §2": "L3.3"}, {}), ({"22 §2": "L99.1"}, {}),
    ({"22 §2": "L1.1"}, {}), ({"22 §2": "L4.1"}, {}), ({"22 §2": "L2.2", "12-D": "L1.1"}, {}),
    ({"22 §2": "L3.1"}, {"sustentada": "false"}), ({"22 §2": "L3.1"}, {"justificativa": None}),
    ({"22 §2": "L3.1"}, {"justificativa": " "}), ({"22 §2": "L3.1"}, {"trecho": "Texto inventado"}),
    ({"22 §2": "L3.1"}, {"fonte": "L2"}), (None, {"fonte": "L2", "trecho": "Art. 22. O juiz decide."}),
])
async def test_bloqueia_vinculo_invalido(documento, tmp_path, ids, extras):
    agente = banca(tmp_path, resposta(ids, **extras))
    erros, _ = await agente.submeter_a_banca_sintetica(documento)
    assert len(erros) == 1 and "pendente" in erros[0]
    assert agente.llm_client.generate.await_count == 3
    assert "S1P1" in agente.llm_client.generate.await_args.kwargs["prompt"]


@pytest.mark.asyncio
async def test_exige_cobertura_de_dois_artigos_na_passagem(documento, tmp_path):
    documento.capitulos["Análise"] += " O artigo 12–D prevê a atuação judicial."
    agente = banca(tmp_path, "")
    agente.llm_client.generate.side_effect = [resposta({"22 §2": "L3.1"}), resposta({"12-D": "L1.2", "22 §2": "L3.1"})]
    erros, parecer = await agente.submeter_a_banca_sintetica(documento)
    assert agente.llm_client.generate.await_count == 2
    assert not erros and "L1.2" in parecer and "L3.1" in parecer
    assert "trechos" in agente.llm_client.generate.await_args.kwargs["prompt"]


@pytest.mark.asyncio
@pytest.mark.parametrize("falha", ["duplicada", "divergente", "vazia"])
async def test_matriz_inconsistente_bloqueia_antes_de_enviar(documento, tmp_path, falha):
    item = documento.matriz_evidencias[0]
    if falha == "duplicada":
        documento.matriz_evidencias.append(item.copy())
    else:
        item["trecho"] = "" if falha == "vazia" else "Art. 22. Texto alheio à fonte."
    agente = banca(tmp_path, resposta({"22 §2": "L3.1"}))
    erros, _ = await agente.submeter_a_banca_sintetica(documento)
    assert erros[0].startswith("JUR-01")
    agente.llm_client.generate.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("modelo", ["openai/gpt-4o-mini", "openai/gpt-6.3-astra"])
async def test_esquema_openrouter_por_passagem_e_lote(documento, tmp_path, modelo):
    requisicoes = []

    def handler(request):
        payload = json.loads(request.content)
        requisicoes.append(payload)
        content = payload["messages"][-1]["content"]
        texto = content if isinstance(content, str) else "".join(b["text"] for b in content)
        if "Análise final" in texto:
            conteudo = json.dumps({"apontamentos": [], "parecer": "Fim"})
        else:
            conteudo = resposta({"22 §2": "L3.1"})
        return httpx.Response(200, json={"choices": [{"message": {"content": conteudo}}]})

    cliente = LlmClient(provider="openrouter", api_key="fixture", transport=httpx.MockTransport(handler))
    agente = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), cliente)
    documento.capitulos["Conclusão"] = "Análise final " * 1000
    token = selected_models.set({"defense": modelo})
    try:
        erros, _ = await agente.submeter_a_banca_sintetica(documento)
        assert not erros and len(requisicoes) == 2
        assert all(r["model"] == modelo for r in requisicoes)
        if modelo == "openai/gpt-6.3-astra":
            primeiro, segundo = [r["messages"][-1]["content"] for r in requisicoes]
            assert primeiro[0] == segundo[0] and primeiro[1] != segundo[1]
            assert "Vínculos obrigatórios" not in primeiro[0]["text"]
            assert "Análise final" in segundo[1]["text"]
            assert requisicoes[0]["prompt_cache_key"] == requisicoes[1]["prompt_cache_key"]
        else:
            assert all("prompt_cache_options" not in r for r in requisicoes)
        esquemas = [r["response_format"]["json_schema"] for r in requisicoes]
        assert all(e["strict"] and e["schema"]["additionalProperties"] is False for e in esquemas)
        campos = [e["schema"]["properties"] for e in esquemas]
        assert sum("suporte_legal" in c for c in campos) == 1
        apoio = next(c["suporte_legal"] for c in campos if "suporte_legal" in c)
        assert apoio["required"] == ["S1P1"]
        item = apoio["properties"]["S1P1"]
        assert set(item["required"]) == {"trechos", "sustentada", "justificativa"}
        assert set(item["properties"]["trechos"]["properties"]["22 §2"]["enum"]) == {"L3.1"}
        await cliente.generate("openai/gpt-4o-mini", "outra tarefa")
        assert "response_format" not in requisicoes[-1]
    finally:
        selected_models.reset(token)


@pytest.mark.asyncio
async def test_ignora_repeticao_fora_da_matriz_e_rejeita_origem_ambigua(documento, tmp_path):
    artigos = documento.normas_planalto[0].artigos_chave
    artigos.extend(["§ 4º Aplica-se a exceção.", "Art. 24. Outro.", "§ 4º Aplica-se a exceção."])
    agente = banca(tmp_path, resposta({"22 §2": "L3.1"}))
    erros, _ = await agente.submeter_a_banca_sintetica(documento)
    assert not erros
    artigos.append(artigos[2])
    erros, _ = await agente.submeter_a_banca_sintetica(documento)
    assert erros and "ambíguo" in erros[0]
    agente.llm_client.generate.assert_awaited_once()


@pytest.mark.asyncio
async def test_paragrafos_e_incisos_tem_opcoes_proprias(documento, tmp_path):
    documento.capitulos["Análise"] = (
        "Aplicam-se os §§ 1º e 3º do art. 22, o art. 12-D, II e o art. 22, § 2º.")
    ids = {"22 §1": "L2.2", "22 §2": "L3.1", "22 §3": "L3.2", "12-D II": "L1.3"}
    agente = banca(tmp_path, "")
    agente.llm_client.generate.side_effect = [
        resposta({**ids, "22 §1": "L2.1"}), resposta({**ids, "12-D II": "L1.2"}), resposta(ids)]
    erros, parecer = await agente.submeter_a_banca_sintetica(documento)
    assert not erros and all(k in parecer for k in ids.values())
    assert agente.llm_client.generate.await_count == 3


@pytest.mark.asyncio
async def test_nao_substitui_paragrafo_ausente_por_caput(documento, tmp_path):
    documento.capitulos["Análise"] = "Aplica-se o art. 22, § 10."
    agente = banca(tmp_path, resposta({"22 §10": "L2.1"}))
    erros, _ = await agente.submeter_a_banca_sintetica(documento)
    assert erros[0].startswith("JUR-01 S1P1") and "§10" in erros[0]
    agente.llm_client.generate.assert_not_awaited()


@pytest.mark.asyncio
async def test_lei_sem_artigo_exige_id_do_diploma_citado_e_preserva_matriz(documento, tmp_path):
    documento.normas_planalto.append(NormaPlanaltoSchema(
        numero="14.550/2023", url="https://www.planalto.gov.br/lei",
        artigos_chave=["Art. 1º Regra sobre autonomia."]))
    documento.capitulos["Análise"] = "A Lei nº 14.550/2023 disciplina a autonomia das medidas."
    antes = documento.model_dump()
    agente = banca(tmp_path, "")
    agente.llm_client.generate.side_effect = [
        resposta({"Lei-14.550/2023": "L1.1"}), resposta({"Lei-14.550/2023": "L5.1"})]
    erros, parecer = await agente.submeter_a_banca_sintetica(documento)
    assert not erros and "L5.1" in parecer and documento.model_dump() == antes
    assert agente.llm_client.generate.await_count == 2
    assert "Regra sobre autonomia" in agente.llm_client.generate.await_args.kwargs["prompt"]


@pytest.mark.asyncio
async def test_lei_sem_recorte_bloqueia_mesmo_com_parecer_favoravel(documento, tmp_path):
    documento.capitulos["Análise"] = "A Lei nº 14.550/2023 teria alterado a disciplina."
    agente = banca(tmp_path, '{"apontamentos":[],"parecer":"Aprovado"}')
    erros, _ = await agente.submeter_a_banca_sintetica(documento)
    assert any(erro.startswith("JUR-01 Lei 14.550/2023") for erro in erros)


def test_anotacao_expressa_da_lei_alteradora_restringe_os_segmentos():
    from src.agents.legal_support import indexar_leis, opcoes
    indice = indexar_leis([dict(fonte="L3", referencia="Lei 11.340/2006 — url", trecho={
        "L3.1": "Art. 19. A regra apenas menciona a Lei nº 14.550/2023.",
        "L3.2": "§ 4º Regra. (Incluído pela Lei nº 14.550, de 2023)"})])
    assert opcoes("Alteração pela Lei nº 14.550/2023.", indice) == {"Lei-14.550/2023": ["L3.2"]}
    assert len(indice["Lei-11.340/2006"]) == 2


def test_artigo_com_diploma_explicito_nao_aceita_numero_homonimo():
    from src.agents.legal_support import opcoes
    indice = {"22": {"L1.1": "Art. 22. Texto.", "L2.1": "Art. 22. Outra lei."},
              "Lei-11.340/2006": {"L1.1": "Art. 22. Texto."}}
    assert opcoes("Art. 22 da Lei nº 11.340/2006.", indice) == {"22": ["L1.1"]}
    assert opcoes("Art. 19 da Lei nº 11.340/2006.", indice)["19"] == []


@pytest.mark.asyncio
async def test_completa_artigo_da_mesma_lei_sem_trocar_ids_do_autor(documento, tmp_path):
    documento.matriz_evidencias = [documento.matriz_evidencias[1]]
    documento.capitulos = {"Análise": "Os arts. 12-D e 22 são pertinentes."}
    documento.abstract = "Article 22, § 2, concerns implementation."
    antes = documento.model_dump()
    dados = json.loads(resposta({"12-D": "L1.1", "22": "L2.1"}))
    dados["suporte_legal"]["Abstract"] = dict(dados["suporte_legal"]["S1P1"], trechos={"22 §2": "L3.1"})
    agente = banca(tmp_path, json.dumps(dados))
    erros, parecer = await agente.submeter_a_banca_sintetica(documento)
    assert not erros
    assert "L3.1" in parecer and "L2.1" in parecer
    assert documento.model_dump() == antes


def test_artigo_em_lista_e_traducao_exigem_o_mesmo_dispositivo():
    from src.agents.legal_support import opcoes
    indice = {"19": {"L3.1": "Art. 19."}, "22": {"L4.1": "Art. 22.", "L4.2": "§ 7º Prazo."}}
    assert opcoes("Os artigos 19 e 22.", indice) == {"19": ["L3.1"], "22": ["L4.1", "L4.2"]}
    assert opcoes("Article 22(7)", indice) == {"22 §7": ["L4.2"]}
    assert opcoes("Article 22, § 8", indice) == {"22 §8": []}


@pytest.mark.asyncio
async def test_complemento_reutiliza_id_original_ainda_livre(documento, tmp_path):
    documento.matriz_evidencias = [documento.matriz_evidencias[2]]  # L4
    documento.capitulos = {"Análise": "O art. 12-D, II, identifica a autoridade."}
    agente = banca(tmp_path, resposta({"12-D II": "L1.3"}))
    erros, parecer = await agente.submeter_a_banca_sintetica(documento)
    assert not erros and "L1.3" in parecer
    assert [v["fonte"] for v in documento.matriz_evidencias] == ["L4"]


def test_repeticao_nao_apaga_restricao_da_lei_e_distingue_homonimos():
    from src.agents.legal_support import opcoes
    indice = {"19": {"L1.1": "Art. 19. A.", "L2.1": "Art. 19. B."},
              "Lei-11.340/2006": {"L1.1": "Art. 19. A."},
              "Lei-11.343/2006": {"L2.1": "Art. 19. B."}}
    assert opcoes("Art. 19 da Lei 11.340/2006. Ver art. 19.", indice) == {"19": ["L1.1"]}
    distintos = opcoes("Art. 19 da Lei 11.340/2006 e art. 19 da Lei 11.343/2006.", indice)
    assert list(distintos.values()) == [["L1.1"], ["L2.1"]]
    assert opcoes("Art. 19 da Lei 11.350/2006.", indice) == {"19": []}
