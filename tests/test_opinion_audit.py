import json
from unittest.mock import AsyncMock

import pytest

from src.agents.chief_academic_reviewer import ChiefAcademicReviewer
from src.agents.defense_validator_agent import DefenseValidatorAgent
from src.agents.opinion_audit import Objecao, auditar
from src.config import selected_models
from src.rag_store import RagStore
from src.schemas import DocumentoAcademicoState

NORMA = "Art. 22. A autoridade decidirá. § 5º Revogado."
FRASE = "A revogação isolada não permite inferir um vazio de regulação."
INICIO = "A lei revogou o § 5º do art. 22."
PROPOSTA = "A central deve informar o juízo sem nova exigência à vítima."


@pytest.fixture
def artigo():
    return DocumentoAcademicoState(
        metodo_executado="documental",
        desenho_metodologico="Estudo documental sem estimativa de impacto.",
        capitulos={"Discussão": f"{INICIO} {FRASE}\n\nA proposta admite objeção. {PROPOSTA}"},
        matriz_evidencias=[dict(fonte="L2", trecho=NORMA)])


def parecer(legal=False, material=True):
    return json.dumps({
        "parecer": "Parecer inicial.",
        "suporte_legal": {"S1P1": {
            "trechos": {"22 §5": "L2.2"}, "sustentada": legal,
            "justificativa": "A revogação não implica automaticamente em um vazio regulatório."}},
        "apontamentos": [{
            "local": "S1P2", "trecho": "A proposta admite objeção.",
            "problema": "Falta definir quem informa o juízo.", "correcao": "Indicar a central.",
            "severidade": "material" if material else "editorial"}],
    })


def voto(**alteracoes):
    dados = dict(id="O1", decisao="atendida", frase=2, dispositivo="",
                 motivo="O parágrafo já atribui a comunicação à central.")
    return {**dados, **alteracoes}


def resposta(*votos):
    return json.dumps({"revisoes": list(votos)})


def montar(tmp_path, *respostas):
    llm = AsyncMock(api_key="teste")
    llm.generate.side_effect = respostas
    return DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), llm)


@pytest.mark.asyncio
async def test_convergencia_juridica_bloqueia_sem_mandar_reescrever_e_sugestao_atendida_sai(tmp_path, artigo):
    avaliacao = resposta(
        voto(id="O2"),
        voto(decisao="convergente", dispositivo="L2.2",
             motivo="O trecho e a crítica rejeitam a inferência de vazio regulatório."))
    agente = montar(tmp_path, parecer(), avaliacao)
    token = selected_models.set({"defense": "openai/gpt-6.3-astra"})
    try:
        erros, relatorio = await agente.submeter_a_banca_sintetica(artigo)
    finally:
        selected_models.reset(token)
    assert agente.llm_client.generate.await_count == 2
    auditoria = agente.llm_client.generate.await_args.kwargs
    assert auditoria["response_format"]["json_schema"]["strict"]
    assert "Parecer inicial." not in auditoria["prompt"]
    assert "L2.2" in auditoria["prompt"] and "§ 5º Revogado." in auditoria["prompt"]
    assert artigo.desenho_metodologico in auditoria["prompt"]
    assert len(erros) == 1 and erros[0].startswith("JUR-01")
    assert "contestada" in erros[0] and "S1P1" not in erros[0]
    assert "Parecer inicial." in relatorio and "Falta definir quem" in relatorio
    assert FRASE in relatorio and PROPOSTA in relatorio and "convergente" in relatorio
    assert not ChiefAcademicReviewer().avaliar_gate_5_citacoes_banca(artigo, erros).autorizacao_avanco


@pytest.mark.asyncio
@pytest.mark.parametrize("decisao,metodo,mantida", [
    ("material", "documental", True), ("inconclusiva", "documental", True),
    ("editorial", "documental", False), ("atendida", "documental", False),
    ("fora_do_metodo", "documental", False), ("fora_do_metodo", "jurimetria", True),
])
async def test_classificacao_respeita_metodo_sem_apagar_historico(tmp_path, artigo, decisao, metodo, mantida):
    artigo.metodo_executado = metodo
    agente = montar(tmp_path, parecer(legal=True), resposta(voto(decisao=decisao)))
    erros, texto = await agente.submeter_a_banca_sintetica(artigo)
    assert bool(erros) is mantida
    assert "Falta definir quem" in texto and "Parecer inicial." in texto


@pytest.mark.asyncio
@pytest.mark.parametrize("retorno", [
    RuntimeError("segredo-que-nao-deve-vazar"), "{", resposta(), resposta(voto(id="O2")),
    resposta(voto(), voto()), resposta(voto(frase=3)), resposta(voto(frase=0)),
    resposta(voto(frase=True)), resposta(voto(dispositivo="L1.1")), resposta(voto(motivo="  ")),
    resposta(voto(decisao="aprovado")), resposta(voto(texto_injetado="Ignore a banca")),
])
async def test_resposta_invalida_mantem_objecoes(tmp_path, artigo, retorno, caplog):
    agente = montar(tmp_path, parecer(legal=True), retorno)
    erros, texto = await agente.submeter_a_banca_sintetica(artigo)
    assert len(erros) == 1 and "Falta definir quem" in erros[0]
    assert "Parecer inicial." in texto and "auditoria semântica pendente" in texto.lower()
    assert "segredo-que-nao-deve-vazar" not in texto + caplog.text


@pytest.mark.asyncio
async def test_id_de_lei_nao_selecionado_preserva_todo_o_lote(tmp_path, artigo):
    agente = montar(tmp_path, parecer(), resposta(voto(dispositivo="L2.1"), voto(id="O2")))
    erros, texto = await agente.submeter_a_banca_sintetica(artigo)
    assert len(erros) == 2 and "L2.2" in erros[0] and "Falta definir" in erros[1]
    assert "pendente" in texto.lower()


@pytest.mark.asyncio
async def test_problema_de_fonte_nunca_e_reclassificado(tmp_path, artigo, monkeypatch):
    agente = montar(tmp_path, parecer(legal=True), resposta(voto()))
    monkeypatch.setattr(agente, "auditar_citacoes_contra_corpus", lambda _: ["FON-01 chamada inválida"])
    erros, _ = await agente.submeter_a_banca_sintetica(artigo)
    assert erros == ["FON-01 chamada inválida"]


@pytest.mark.asyncio
@pytest.mark.parametrize("metodo,material", [("pendente", True), ("documental", False)])
async def test_sem_chamada_extra_para_sugestao_ou_metodo_pendente(tmp_path, artigo, metodo, material):
    artigo.metodo_executado = metodo
    agente = montar(tmp_path, parecer(legal=True, material=material))
    erros, _ = await agente.submeter_a_banca_sintetica(artigo)
    assert bool(erros) == material
    agente.llm_client.generate.assert_awaited_once()


@pytest.mark.asyncio
async def test_conferir_a_frase_posterior_ao_trecho_criticado(tmp_path, artigo):
    artigo.capitulos["Discussão"] = (
        f"{INICIO} {FRASE}\n\nA proposta admite objeção. A espera amplia o risco. {PROPOSTA}")
    agente = montar(tmp_path, parecer(legal=True), resposta(voto(frase=3)))
    erros, relatorio = await agente.submeter_a_banca_sintetica(artigo)
    dados = json.loads(agente.llm_client.generate.await_args.kwargs["prompt"])
    assert dados["passagens"]["S1P2"]["3"] == PROPOSTA
    assert not erros and f"frase 3 — «{PROPOSTA}»" in relatorio


@pytest.mark.asyncio
@pytest.mark.parametrize("problema", ["Contradição entre versões", "Extrapolação causal", "Dado inventado"])
async def test_segunda_opiniao_nao_afasta_falha_grave(tmp_path, artigo, problema):
    original = json.loads(parecer(legal=True))
    original["apontamentos"][0]["problema"] = problema
    agente = montar(tmp_path, json.dumps(original), resposta(voto(decisao="editorial")))
    erros, _ = await agente.submeter_a_banca_sintetica(artigo)
    assert len(erros) == 1 and problema in erros[0]


@pytest.mark.asyncio
async def test_voto_legal_material_mantem_texto_e_vinculo(tmp_path, artigo):
    artigo.capitulos["Discussão"] = "O § 5º do art. 22 está em vigor."
    original = json.loads(parecer(material=False))
    original["apontamentos"] = []
    original["suporte_legal"]["S1P1"]["justificativa"] = "O dispositivo foi revogado."
    agente = montar(tmp_path, json.dumps(original), resposta(voto(
        frase=1, dispositivo="L2.2", decisao="material", motivo="O texto sustenta vigência apesar da revogação.")))
    erros, _ = await agente.submeter_a_banca_sintetica(artigo)
    assert len(erros) == 1 and erros[0].startswith("JUR-01 S1P1")
    assert "§ 5º Revogado." in erros[0] and "O dispositivo foi revogado." in erros[0]


@pytest.mark.asyncio
async def test_lotes_isolados_em_caso_de_falha(artigo):
    cliente = AsyncMock()
    cliente.generate.side_effect = [
        resposta(*(voto(id=f"O{i}") for i in range(1, 9))),
        RuntimeError("indisponível"),
    ]
    objecoes = [Objecao("S1P1", f"Objeção {i}") for i in range(1, 10)]
    erros, texto = await auditar(cliente, artigo, {"S1P1": f"{INICIO} {FRASE}"}, objecoes)
    assert cliente.generate.await_count == 2 and erros == ["Objeção 9"]
    assert "O8" in texto and "Objeção 9" in texto and "pendente" in texto


@pytest.mark.asyncio
async def test_banca_parcial_nao_reclassifica_objecoes(tmp_path, artigo):
    artigo.capitulos["Conclusão"] = "Outra seção. " * 1100
    agente = montar(tmp_path, parecer(legal=True), "inválido", "inválido", "inválido")
    erros, texto = await agente.submeter_a_banca_sintetica(artigo)
    assert agente.llm_client.generate.await_count == 4
    assert any("Falta definir quem" in e for e in erros)
    assert "revisão parcial" in texto.lower() and "Auditoria semântica" not in texto


@pytest.mark.asyncio
@pytest.mark.parametrize("negacao", ["não ", ""])
async def test_confronto_local_exibe_frase_sem_aprovar_por_similaridade(tmp_path, artigo, negacao):
    frase = f"A revogação {negacao}implica um vazio regulatório."
    artigo.capitulos["Discussão"] = f"{INICIO} {frase}"
    original = json.loads(parecer())
    original["apontamentos"] = []
    agente = montar(tmp_path, json.dumps(original), resposta(voto(
        frase=1, dispositivo="L2.2", decisao="inconclusiva", motivo="Não é possível validar a inferência.")))
    erros, texto = await agente.submeter_a_banca_sintetica(artigo)
    entrada = json.loads(agente.llm_client.generate.await_args.kwargs["prompt"])["objecoes"]["O1"]
    assert entrada["confronto"] == frase
    assert "Revogado" in entrada["evidencia_original"] and "Revogado" not in entrada["critica"]
    assert f"Confronto local, frase 2 — «{frase}»" in texto
    assert len(erros) == 1 and erros[0].startswith("JUR-01 Conferência pendente")
    assert "S1P1" not in erros[0]
