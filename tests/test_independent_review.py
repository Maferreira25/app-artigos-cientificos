import json
from unittest.mock import AsyncMock

import httpx
import pytest

from src.agents.chief_academic_reviewer import ChiefAcademicReviewer
from src.agents.defense_validator_agent import DefenseValidatorAgent
from src.agents.opinion_audit import Objecao, auditar
from src.config import modelos_banca, selected_models
from src.llm import LlmClient
from src.rag_store import RagStore
from src.schemas import DocumentoAcademicoState

TRIO = dict(defense="openai/gpt-6.3-astra", counter_review="anthropic/claude-opus-5.5",
            arbiter="google/gemini-3.5-flash")


@pytest.fixture
def artigo():
    token = selected_models.set(TRIO)
    try:
        yield DocumentoAcademicoState(
            metodo_executado="documental", desenho_metodologico="Revisão documental.",
            capitulos={"Análise": "Há uma ressalva. O teste fica para um estudo futuro."})
    finally:
        selected_models.reset(token)


def voto(identificador, decisao, **extras):
    return {"id": identificador, "decisao": decisao, "frase": 1,
            "dispositivo": "", "motivo": "A frase identifica a ressalva.", **extras}


def resposta(*votos):
    return json.dumps({"revisoes": votos})


def arbitragem(decisao):
    return resposta(voto("O1", decisao, motivo="O trecho analisado pelo árbitro trata da ressalva."))


def equipe(*respostas):
    cliente = AsyncMock(api_key="fixture")
    cliente.generate.side_effect = respostas
    return cliente


OBJECOES = [Objecao("S1P1", "S1P1 — Falta apontar a ressalva. [material]"),
            Objecao("S2P1", "S2P1 — Problema distinto. [material]")]
PASSAGENS = {"S1P1": "Há uma ressalva.", "S2P1": "Parágrafo reservado ao contraparecer."}


@pytest.mark.asyncio
async def test_somente_divergencias_chegam_ao_arbitro(artigo):
    cliente = equipe(resposta(voto("O1", "atendida"), voto("O2", "material")),
                     arbitragem("convergente"))
    erros, parecer = await auditar(cliente, artigo, PASSAGENS, OBJECOES)
    assert erros == [OBJECOES[1].registro]
    chamadas = [c.kwargs for c in cliente.generate.await_args_list]
    assert [c["model"] for c in chamadas] == [TRIO["counter_review"], TRIO["arbiter"]]
    assert all(c["require_model"] and not c.get("fallback_model") for c in chamadas)
    assert "evidencias_em_disputa" not in json.loads(chamadas[0]["prompt"])
    dados = json.loads(chamadas[1]["prompt"])
    assert set(dados["objecoes"]) == {"O1"}
    assert dados["evidencias_em_disputa"] == {"O1": {"frase": 1, "dispositivo": ""}}
    assert "atendida" not in chamadas[1]["prompt"]
    assert "A frase identifica a ressalva." not in chamadas[1]["prompt"]
    assert set(dados["passagens"]) == {"S1P1"}
    assert "reservado" not in chamadas[1]["prompt"]
    assert "atendida" in parecer and "convergente" in parecer and "material" in parecer
    assert all(modelo in parecer for modelo in TRIO.values())


@pytest.mark.asyncio
async def test_acordo_e_falha_protegida_dispensam_arbitro(artigo):
    protegida = Objecao("S2P1", "Divergência bilíngue [material]", protegida=True)
    cliente = equipe(resposta(voto("O1", "material"), voto("O2", "editorial")))
    erros, parecer = await auditar(cliente, artigo, PASSAGENS, [OBJECOES[0], protegida])
    assert erros == [OBJECOES[0].registro, protegida.registro]
    cliente.generate.assert_awaited_once()
    assert "Árbitro não acionado" in parecer


@pytest.mark.asyncio
@pytest.mark.parametrize("contra,decisao,esperado", [
    ("editorial", "material", "S1P1"), ("convergente", "editorial", ""),
    ("inconclusiva", "atendida", "pendente"), ("atendida", "inconclusiva", "pendente"),
    ("inconclusiva", "material", "S1P1"),
])
async def test_arbitragem_decide_sem_liberar_duvida(artigo, contra, decisao, esperado):
    cliente = equipe(resposta(voto("O1", contra)), arbitragem(decisao))
    erros, _ = await auditar(cliente, artigo, PASSAGENS, OBJECOES[:1])
    if esperado:
        assert len(erros) == 1 and esperado in erros[0]
        assert not ChiefAcademicReviewer().avaliar_gate_5_citacoes_banca(artigo, erros).autorizacao_avanco
    else:
        assert not erros


@pytest.mark.asyncio
@pytest.mark.parametrize("falha", [
    resposta(voto("O1", "atendida", motivo=" A FRASE identifica  a ressalva. ")),
    RuntimeError("segredo reservado"), "inválido", resposta(), resposta(voto("O3", "atendida")),
    resposta(voto("O1", "atendida", frase=9)), resposta(voto("O1", "editorial", dispositivo="L99")),
    resposta(voto("O1", "atendida"), voto("O1", "atendida")),
])
async def test_arbitragem_falha_preserva_bloqueio_e_contraparecer(artigo, falha):
    cliente = equipe(resposta(voto("O1", "editorial"), voto("O2", "material")), falha)
    erros, texto = await auditar(cliente, artigo, PASSAGENS, OBJECOES)
    assert len(erros) == 2 and "Arbitragem pendente" in erros[0] and "S1P1" not in erros[0]
    assert erros[1] == OBJECOES[1].registro and "segredo reservado" not in texto
    assert OBJECOES[0].registro in texto and "Contraparecer — editorial" in texto
    assert not ChiefAcademicReviewer().avaliar_gate_5_citacoes_banca(artigo, erros).autorizacao_avanco


@pytest.mark.asyncio
async def test_dupla_discordancia_nao_remove_bloqueio_juridico(artigo):
    original = Objecao("S1P1", "JUR-01 S1P1 — Falta fundamento. [material]", ("L2.1",))
    cliente = equipe(resposta(voto("O1", "atendida", dispositivo="L2.1")),
                     resposta(voto("O1", "convergente", dispositivo="L2.1", motivo="A norma identifica o requisito.")))
    erros, texto = await auditar(cliente, artigo, PASSAGENS, [original])
    assert erros[0].startswith("JUR-01") and "contestada" in erros[0]
    assert original.registro in texto and "L2.1" in texto


@pytest.mark.asyncio
@pytest.mark.parametrize("alteracao", [
    {"arbiter": ""}, {"counter_review": ""}, {"arbiter": "anthropic/other"},
    {"arbiter": "openrouter/auto"}, {"defense": "google/another"}, {"arbiter": "sem-origem"},
])
async def test_configuracao_invalida_bloqueia_antes_do_envio(artigo, alteracao, tmp_path):
    selected_models.set(TRIO | alteracao)
    cliente = equipe()
    agente = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), cliente)
    erros, _ = await agente.submeter_a_banca_sintetica(artigo)
    assert "indisponível" in erros[0]
    cliente.generate.assert_not_awaited()


@pytest.mark.asyncio
async def test_integracao_tres_chamadas_http_com_modelos_confirmados(artigo, tmp_path):
    requisicoes = []

    def handler(request):
        payload = json.loads(request.content)
        requisicoes.append(payload)
        texto = json.dumps({"apontamentos": [{
            "local": "S1P1", "trecho": "Há uma ressalva.", "problema": "Falta previsão de teste.",
            "correcao": "Indicar teste futuro.", "severidade": "material",
        }]}) if len(requisicoes) == 1 else resposta(voto("O1", "atendida", frase=2))
        if len(requisicoes) == 3:
            texto = arbitragem("atendida")
        return httpx.Response(200, json={"model": payload["model"], "choices": [{"message": {"content": texto}}]})

    cliente = LlmClient(provider="openrouter", api_key="fixture", transport=httpx.MockTransport(handler))
    agente = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), cliente)
    erros, texto = await agente.submeter_a_banca_sintetica(artigo)
    assert [r["model"] for r in requisicoes] == list(modelos_banca())
    assert not erros and "Arbitragem" in texto and "teste fica para um estudo futuro" in texto
    assert all("temperature" not in r for r in requisicoes[:2])
    assert "prompt_cache_options" not in requisicoes[1]
    assert requisicoes[2]["temperature"] == 0
    assert all(r["response_format"]["json_schema"]["strict"] for r in requisicoes[1:])


@pytest.mark.asyncio
@pytest.mark.parametrize("retornado", [None, "openai/gpt-4o-mini", "google/outro"])
async def test_openrouter_rejeita_substituicao_ou_modelo_ausente(retornado):
    modelos = []

    def handler(request):
        modelos.append(json.loads(request.content)["model"])
        return httpx.Response(200, json={"model": retornado, "choices": [{"message": {"content": "ok"}}]})

    cliente = LlmClient(provider="openrouter", api_key="fixture", transport=httpx.MockTransport(handler))
    with pytest.raises(RuntimeError, match="confirmou"):
        await cliente.generate(TRIO["arbiter"], "Teste", require_model=True)
    assert modelos == [TRIO["arbiter"]]


@pytest.mark.asyncio
async def test_nao_permite_fallback_ou_roteamento_gemini_direto():
    for provedor, fallback in [("gemini", None), ("openrouter", "openai/gpt-4o-mini")]:
        cliente = LlmClient(provider=provedor, api_key="fixture", transport=httpx.MockTransport(
            lambda request: pytest.fail("não deveria enviar")))
        with pytest.raises(ValueError, match="sem modelo substituto"):
            await cliente.generate(TRIO["arbiter"], "Teste", require_model=True, fallback_model=fallback)


@pytest.mark.asyncio
async def test_sem_chave_nao_simula_avaliador_independente(artigo, tmp_path):
    cliente = LlmClient(provider="openrouter", api_key="")
    with pytest.raises(RuntimeError, match="Chave ausente"):
        await cliente.generate(TRIO["arbiter"], "Teste", require_model=True)
    erros, _ = await DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), cliente).submeter_a_banca_sintetica(artigo)
    assert "sem acesso" in erros[0]


@pytest.mark.asyncio
async def test_modelo_trocado_na_banca_primaria_interrompe_sem_reenvio(artigo, tmp_path):
    modelos = []

    def handler(request):
        modelos.append(json.loads(request.content)["model"])
        return httpx.Response(200, json={"model": TRIO["arbiter"], "choices": [
            {"message": {"content": '{"apontamentos":[]}'}}]})

    cliente = LlmClient(provider="openrouter", api_key="fixture", transport=httpx.MockTransport(handler))
    agente = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), cliente)
    erros, _ = await agente.submeter_a_banca_sintetica(artigo)
    assert modelos == [TRIO["defense"]]
    assert not ChiefAcademicReviewer().avaliar_gate_5_citacoes_banca(artigo, erros).autorizacao_avanco


@pytest.mark.asyncio
async def test_contraparecer_sem_resposta_nao_aciona_arbitragem(artigo):
    cliente = equipe(RuntimeError("Não divulgar"))
    erros, texto = await auditar(cliente, artigo, PASSAGENS, OBJECOES)
    assert erros == [o.registro for o in OBJECOES]
    assert "pendente" in texto and "Não divulgar" not in texto
    cliente.generate.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("reincidente", [False, True])
async def test_limite_saida_reenvia_so_lote_incompleto_e_nunca_aceita_parcial(artigo, tmp_path, reincidente):
    chamadas = []

    def handler(request):
        dados = json.loads(request.content)
        chamadas.append(dados)
        incompleto = len(chamadas) == 1 or reincidente
        conteudo = {"parecer": "PARCIAL" if incompleto else "Completo", "apontamentos": []}
        return httpx.Response(200, json={"model": dados["model"], "choices": [{
            "finish_reason": "length" if incompleto else "stop",
            "message": {"content": json.dumps(conteudo)}}]})

    cliente = LlmClient(provider="openrouter", api_key="teste", transport=httpx.MockTransport(handler))
    agente = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), cliente)
    erros, texto = await agente.submeter_a_banca_sintetica(artigo)
    assert [req["max_tokens"] for req in chamadas] == [3000, 4500]
    assert all(req["model"] == TRIO["defense"] for req in chamadas)
    assert "PARCIAL" not in texto
    assert bool(erros) == reincidente
    assert ("Completo" in texto) != reincidente
    prompt = str(chamadas[0]["messages"]).lower()
    assert "artigo científico" in prompt and "doutorado" not in prompt and "80 palavras" in prompt
    assert artigo.desenho_metodologico in str(chamadas[0]["messages"])


@pytest.mark.asyncio
async def test_projeto_conserva_instrucao_propria(artigo, tmp_path):
    from src.schemas import TipoDocumentoEnum
    artigo.tipo_documento = TipoDocumentoEnum.PROJETO_TESE
    cliente = equipe('{"parecer":"OK","apontamentos":[]}')
    await DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), cliente).submeter_a_banca_sintetica(artigo)
    chamada = cliente.generate.await_args.kwargs
    assert "projeto de tese de doutorado" in chamada["prompt"].lower()
    assert "artigo científico" not in chamada["system_prompt"].lower()


@pytest.mark.asyncio
@pytest.mark.parametrize("problema,arbitrar", [
    ("Aprofundar o contraditório diferido e indicar a revisão do risco.", True),
    ("O princípio do contraditorio merece critérios objetivos.", True),
    ("Ocorre contradição lógica entre decisão e resultado.", False),
    ("As proposições são contraditórias.", False),
    ("A conclusão contradiz a premissa.", False),
])
async def test_reproducao_o4_distingue_contraditorio_de_inconsistencia(artigo, tmp_path, problema, arbitrar):
    primeiro = json.dumps({"parecer": "Revisar", "apontamentos": [
        dict(local="S1P1", trecho="Há uma ressalva.", problema=problema,
             correcao="Especificar o fundamento.", severidade="material")]})
    cliente = equipe(primeiro, resposta(voto("O1", "editorial")), arbitragem("editorial"))
    erros, texto = await DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), cliente).submeter_a_banca_sintetica(artigo)
    assert bool(erros) != arbitrar
    assert ("Sem bloqueio" in texto) == arbitrar
    assert cliente.generate.await_count == (3 if arbitrar else 2)
    if arbitrar:
        chamada = cliente.generate.await_args.kwargs
        assert chamada["model"] == TRIO["arbiter"]
        assert "A frase identifica a ressalva." not in chamada["prompt"]
