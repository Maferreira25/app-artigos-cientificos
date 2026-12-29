import json
from unittest.mock import AsyncMock

import pytest

from src.agents import contribution
from src.agents.chief_academic_reviewer import ChiefAcademicReviewer
from src.agents.sectional_writer_agent import SectionalWriterAgent
from src.exporter import AcademicExporter
from src.schemas import DocumentoAcademicoState


def artigo():
    return DocumentoAcademicoState(
        tema="Garantias processuais", hipotese="O risco exige exame individual.",
        metodo_executado="documental", selecao_bibliografica={"selecionados": 1},
        referencias_registradas=[dict(titulo="Controle judicial", autores="Ana Silva", ano="2024",
            periodico_ou_repositorio="Revista", verificada=True, trecho_evidencia="O estudo compara duas decisões.")],
        normas_planalto=[dict(numero="123", url="https://example.org", artigos_chave=["Art. 1º Regra limitada."])])


def plano(fonte="L2"):
    return json.dumps(dict(estado_da_arte="Estudo de decisões", lacuna="Aplicação",
        proposta="Distinguir casos", alternativa="Regra uniforme", objecao="Incerteza",
        resposta="Fundamentação", refutacao="Caso contrário", matriz=[
            dict(fonte=k, premissa="Controle do risco", limite="Sem causalidade", objecao="Custo",
                 resposta="Exame individual", aplicacao="Revisão do risco") for k in ("D1", fonte)]), ensure_ascii=False)


def critica(correcoes=None, pendente=False, trecho="Exame do risco concreto e das alternativas."):
    return json.dumps(dict(paragrafo=1, trecho=trecho, critica="Limitar a conclusão", pendente=pendente, correcoes=correcoes or []))


def test_sem_metadados_ou_trechos_nao_verificados():
    state = artigo()
    a = state.referencias_registradas[0]
    a.resumo_doutrinario = "Síntese produzida pelo modelo"
    for ver, tr in [(False, "Resumo"), (True, None), (True, a.titulo)]:
        a.verificada, a.trecho_evidencia = ver, tr
        assert list(contribution.catalogo(state)) == ["L1"]
    state.normas_planalto[0].url = ""
    assert not contribution.catalogo(state)


@pytest.mark.asyncio
@pytest.mark.parametrize("resposta", [plano("F99"), plano("D1"), "{}", "erro", plano().replace("Aplicação", " ")])
async def test_plano_invalido_bloqueia_sem_redigir(resposta):
    state = artigo()
    client = AsyncMock(api_key="fixture")
    client.generate.return_value = resposta
    writer = SectionalWriterAgent(mcp_client=AsyncMock(pesquisar_ementas=AsyncMock(return_value="")), llm_client=client)
    await writer.redigir_secoes(state)
    assert not state.capitulos and not state.matriz_evidencias
    assert client.generate.await_count == 1
    assert state.erro_contribuicao.startswith("ARG-01")
    assert not ChiefAcademicReviewer(threshold=1).avaliar_gate_4_redacao_seccional(state).autorizacao_avanco


@pytest.mark.asyncio
async def test_revisao_antes_da_conclusao_e_relatorio(tmp_path):
    state = artigo()
    chamadas = []

    async def gerar(**kw):
        sys = kw.get("system_prompt", "")
        chamadas.append(kw["prompt"])
        if "Planeje uma contribuição" in sys:
            return plano()
        if "parecerista adversarial" in sys:
            dados = json.loads(kw["prompt"])
            if dados["secao"].startswith("2."):
                return critica([dict(paragrafo=1, trecho="Exame do risco concreto e das alternativas.",
                                     substituto="Aplicação corrigida e condicionada.")])
            return critica()
        if "SEÇÃO 4" in kw["prompt"]:
            assert "Aplicação corrigida" in kw["prompt"]
        return "Exame do risco concreto e das alternativas. " * 20

    client = AsyncMock(api_key="fixture")
    client.generate.side_effect = gerar
    await SectionalWriterAgent(mcp_client=AsyncMock(pesquisar_ementas=AsyncMock(return_value="")), llm_client=client).redigir_secoes(state)
    assert not state.erro_contribuicao
    assert len(state.resumo.split()) >= 100 and len(state.abstract.split()) >= 100
    assert len(state.revisoes_secoes) == 4
    assert "Aplicação corrigida" in list(state.capitulos.values())[1]
    assert any("SEÇÃO 4" in p and "Aplicação corrigida" in p for p in chamadas)
    assert state.plano_contribuicao["hipotese"] == state.hipotese
    texto = AcademicExporter(tmp_path).gerar_parecer_cientifico(state).read_text(encoding="utf8")
    assert "Art. 1º Regra limitada." in texto and "Limitar a conclusão" in texto


@pytest.mark.asyncio
@pytest.mark.parametrize("indices", [[0], [2], [1, 1]])
async def test_correcao_invalida_nao_altera_secao(indices):
    client = AsyncMock()
    client.generate.return_value = critica([dict(paragrafo=i, trecho="Original", substituto="Novo") for i in indices], trecho="Original")
    state = artigo()
    with pytest.raises(ValueError):
        await contribution.revisar(client, state, {"Teste": "Original"})
    assert not state.revisoes_secoes


@pytest.mark.asyncio
async def test_pendencia_bloqueia_e_nova_tentativa_limpa_estado():
    state = artigo()
    client = AsyncMock()
    client.generate.side_effect = [critica(pendente=True, trecho="Original"), plano()]
    assert await contribution.revisar(client, state, {"Análise": "Original"}) == ["Original"]
    assert "Objeção pendente" in state.erro_contribuicao
    await contribution.planejar(client, state)
    assert not state.erro_contribuicao and not state.revisoes_secoes


def test_assinatura_legada_preservada_e_matriz_protegida():
    import hashlib

    from src.scientific_integrity import versao_cientifica

    state = artigo()
    legado = state.model_dump_json(exclude={
        "plano_contribuicao", "matriz_evidencias", "revisoes_secoes", "erro_contribuicao", "diagnostico_redacao",
        "versao_avaliada", "historico_pareceres", "orientacao_revisao", "pareceres_gates",
        "gate_atual", "status_geral", "refatoracao_pendente", "ciclos_refinamento", "figuras",
    })
    original = hashlib.sha256(legado.encode()).hexdigest()
    assert versao_cientifica(state) == original
    state.matriz_evidencias = [{"fonte": "D1", "trecho": "Alterado"}]
    assert versao_cientifica(state) != original


@pytest.mark.asyncio
async def test_sem_corpus_nao_chama_modelo():
    client = AsyncMock()
    with pytest.raises(ValueError, match="Corpus insuficiente"):
        await contribution.planejar(client, DocumentoAcademicoState())
    client.generate.assert_not_awaited()


@pytest.mark.asyncio
async def test_id_no_plano_precisa_estar_na_matriz():
    state = artigo()
    client = AsyncMock()
    client.generate.return_value = plano().replace("Aplicação", "Conforme J99")
    with pytest.raises(ValueError, match="fora da matriz"):
        await contribution.planejar(client, state)
    assert not state.plano_contribuicao and not state.matriz_evidencias
    client.generate.return_value = plano().replace("Aplicação", "Conforme D1")
    await contribution.planejar(client, state)
    assert "Silva (2024)" in state.plano_contribuicao["lacuna"]


@pytest.mark.asyncio
async def test_todas_as_objecoes_chegam_ao_revisor():
    state = artigo()
    client = AsyncMock()
    client.generate.return_value = critica(pendente=True, trecho="Texto")
    await contribution.revisar(client, state, {"Introdução": "Texto", "Método": "Texto"})
    await contribution.revisar(client, state, {"Conclusão": "Texto"})
    parecer = ChiefAcademicReviewer().avaliar_gate_4_redacao_seccional(state)
    assert not parecer.autorizacao_avanco
    assert all(nome in state.erro_contribuicao for nome in ("Introdução", "Método", "Conclusão"))
    assert any(state.erro_contribuicao == d.problema_identificado for d in parecer.diretrizes_refatoracao)


@pytest.mark.asyncio
@pytest.mark.parametrize("secao", [1, 4])
async def test_aviso_de_falha_nao_recebe_critica_cientifica(secao):
    state = artigo()
    revisadas = []

    async def gerar(**kw):
        sistema = kw.get("system_prompt", "")
        if "Planeje uma contribuição" in sistema:
            return plano()
        if "parecerista adversarial" in sistema:
            revisadas.append(json.loads(kw["prompt"])["secao"])
            return critica()
        if f"SEÇÃO {secao}" in kw["prompt"]:
            return ""
        return "Exame do risco concreto e das alternativas. " * 20

    client = AsyncMock(api_key="fixture")
    client.generate.side_effect = gerar
    mcp = AsyncMock(pesquisar_ementas=AsyncMock(return_value=""))
    await SectionalWriterAgent(mcp_client=mcp, llm_client=client).redigir_secoes(state)
    assert "Redação incompleta" in state.erro_contribuicao
    assert not state.capitulos
    assert len(revisadas) == (3 if secao == 4 else 0)
    assert not ChiefAcademicReviewer().avaliar_gate_4_redacao_seccional(state).autorizacao_avanco


@pytest.mark.asyncio
async def test_correcao_sem_lastro_nao_altera_texto_e_repete_so_a_secao_invalida():
    state = artigo()
    correto = "A implantação não demonstra eficácia prática."
    falso = "A implantação demonstra eficácia prática."
    client = AsyncMock()
    client.generate.side_effect = [
        critica(trecho=correto),
        critica([dict(paragrafo=1, trecho=falso, substituto="Invenção")], trecho=correto),
        critica(trecho=correto),
    ]
    textos = await contribution.revisar(client, state, {"A": correto, "B": correto})
    assert textos == [correto, correto]
    assert [json.loads(c.kwargs["prompt"])["secao"] for c in client.generate.await_args_list] == ["A", "B", "B"]
    assert correto in state.revisoes_secoes["B"]


@pytest.mark.asyncio
async def test_critica_de_outro_paragrafo_bloqueia_apos_duas_tentativas():
    client = AsyncMock()
    client.generate.return_value = critica(trecho="O segundo parágrafo contém uma afirmação distinta.")
    state = artigo()
    with pytest.raises(ValueError, match="literal"):
        await contribution.revisar(client, state, {"Teste": "Primeiro.\n\nO segundo parágrafo contém uma afirmação distinta."})
    assert client.generate.await_count == 2
    assert not state.revisoes_secoes


@pytest.mark.asyncio
@pytest.mark.parametrize("falha", [None, "Curto.", RuntimeError("conteúdo confidencial")])
async def test_recupera_redacao_parcial_sem_expor_excecao(falha):
    state = artigo()
    corpo = "Exame do risco concreto e das alternativas. " * 20
    client = AsyncMock(api_key="fixture")
    client.generate.side_effect = [plano(), falha, corpo, corpo, corpo, critica(), critica(), critica(),
                                   corpo, critica(), json.dumps(dict(resumo=corpo, abstract=corpo))]
    writer = SectionalWriterAgent(mcp_client=AsyncMock(pesquisar_ementas=AsyncMock(return_value="")), llm_client=client)
    await writer.redigir_secoes(state)
    assert len(state.capitulos) == 4 and not state.erro_contribuicao
    assert len(state.diagnostico_redacao) == 5
    assert client.generate.await_args_list[1].kwargs["max_tokens"] == 2800
    assert client.generate.await_args_list[2].kwargs["max_tokens"] == 2800
    assert "tentativa 2" in state.diagnostico_redacao[1]
    assert "confidencial" not in str(state.diagnostico_redacao)


@pytest.mark.asyncio
async def test_argumento_sem_aplicacao_nao_passa():
    client = AsyncMock()
    dados = json.loads(plano())
    dados["matriz"][0].pop("aplicacao")
    client.generate.return_value = json.dumps(dados)
    with pytest.raises(ValueError, match="aplicacao"):
        await contribution.planejar(client, artigo())


@pytest.mark.asyncio
async def test_subsecao_ausente_exige_desenvolvimento_inteiro_e_resumo_invalido_bloqueia():
    state = artigo()
    state.normas_planalto = [state.normas_planalto[0].model_copy(update={"numero": str(i)}) for i in range(6)]
    corpo = "Exame do risco concreto e das alternativas. " * 20
    client = AsyncMock(api_key="fixture")

    async def gerar(**kw):
        sistema = kw.get("system_prompt", "")
        if "Planeje uma contribuição" in sistema:
            return plano()
        if "parecerista adversarial" in sistema:
            return critica()
        if "subseção final" in kw["prompt"]:
            return ""
        if "SEÇÃO 2" in kw["prompt"]:
            return corpo + "Desenvolvimento refeito."
        if kw["prompt"].startswith(("Com base exclusivamente", "Redija APENAS", "Write ONLY", "Expanda", "Expand the")):
            return ""
        return corpo

    client.generate.side_effect = gerar
    mcp = AsyncMock(pesquisar_ementas=AsyncMock(return_value=""))
    await SectionalWriterAgent(mcp_client=mcp, llm_client=client).redigir_secoes(state)
    assert "Desenvolvimento refeito" in list(state.capitulos.values())[1]
    assert "Resumo ou abstract incompleto" in state.erro_contribuicao
    assert not ChiefAcademicReviewer().avaliar_gate_4_redacao_seccional(state).autorizacao_avanco


@pytest.mark.asyncio
async def test_diagnostico_da_revisao_indica_campo_sem_conteudo_privado():
    client = AsyncMock()
    state = artigo()
    invalida = json.loads(critica(trecho="Original"))
    invalida["paragrafo"] = "dado privado"
    client.generate.side_effect = [json.dumps(invalida), critica(trecho="Original")]
    assert await contribution.revisar(client, state, {"Método": "Original"}) == ["Original"]
    assert "int_type em paragrafo" in state.diagnostico_redacao[0]
    assert "dado privado" not in str(state.diagnostico_redacao)
    assert "int_type em paragrafo" in client.generate.await_args.kwargs["prompt"]


@pytest.mark.asyncio
async def test_revisao_com_erro_nao_grava_parecer_parcial():
    client = AsyncMock()
    state = artigo()
    client.generate.side_effect = [critica(trecho="Original"), RuntimeError("privado")]
    with pytest.raises(RuntimeError):
        await contribution.revisar(client, state, {"A": "Original", "B": "Original"})
    assert not state.revisoes_secoes
    assert state.diagnostico_redacao == ["Revisão de B, tentativa 1 — RuntimeError"]


@pytest.mark.asyncio
@pytest.mark.parametrize("omitida", ["D1", "L2", "J3", None])
async def test_cobertura_por_categoria_disponivel(omitida):
    state = artigo()
    state.precedentes_mcp = DocumentoAcademicoState(precedentes_mcp=[
        dict(tribunal="STJ", processo="REsp 123", data_julgamento="", relator="",
             origem="oficial", ementa="Distinção entre urgência e mérito.")]).precedentes_mcp
    dados = json.loads(plano())
    dados["matriz"].append(dict(dados["matriz"][0], fonte="J3"))
    dados["matriz"] = [v for v in dados["matriz"] if v["fonte"] != omitida]
    client = AsyncMock()
    client.generate.return_value = json.dumps(dados)
    if omitida:
        with pytest.raises(ValueError, match="sem cobertura"):
            await contribution.planejar(client, state)
        assert not state.matriz_evidencias and state.erro_contribuicao.startswith("ARG-01")
    else:
        await contribution.planejar(client, state)
        assert state.matriz_evidencias[-1]["trecho"] == state.precedentes_mcp[0].ementa


@pytest.mark.asyncio
@pytest.mark.parametrize("falha, alterado", [(2, False), (4, False), (2, True)])
async def test_retomada_da_revisao_isolada_por_versao(falha, alterado):
    state = artigo()
    corpo = "Exame do risco concreto e das alternativas. " * 20
    client = AsyncMock(api_key="fixture")
    chamadas = []
    planos = []

    async def gerar(**kw):
        sistema = kw.get("system_prompt", "")
        if "Planeje uma contribuição" in sistema:
            planos.append(kw["prompt"])
            return plano()
        if "parecerista adversarial" in sistema:
            numero = int(json.loads(kw["prompt"])["secao"][0])
            chamadas.append(numero)
            if numero == falha and chamadas.count(numero) == 1:
                raise RuntimeError("Falha temporária")
            if numero == 1:
                return critica([dict(paragrafo=1, trecho=corpo[:60], substituto=corpo + "Ajuste preservado.")])
            return critica()
        if "dois resumos acadêmicos" in kw["prompt"]:
            return json.dumps(dict(resumo=corpo, abstract=corpo))
        return corpo

    client.generate.side_effect = gerar
    mcp = AsyncMock(pesquisar_ementas=AsyncMock(return_value=""))
    writer = SectionalWriterAgent(mcp_client=mcp, llm_client=client)
    await writer.redigir_secoes(state)
    assert state.erro_contribuicao and not state.capitulos
    assert "Ajuste preservado" not in state.model_dump_json()
    state.orientacao_revisao = "Tente novamente"
    if alterado:
        state.hipotese = "Hipótese substituída"
    await writer.redigir_secoes(state)
    assert not state.erro_contribuicao and len(state.capitulos) == len(state.revisoes_secoes) == 4
    assert "Ajuste preservado" in next(iter(state.capitulos.values()))
    assert chamadas.count(falha) == 2
    assert chamadas.count(1) == len(planos) == (2 if alterado else 1)
    assert mcp.pesquisar_ementas.await_count == len(planos)
    assert state._retomada_revisao is None


@pytest.mark.asyncio
async def test_prioridade_tematica_preserva_identificador_e_literal():
    state = artigo()
    state.tema = "Controle judicial do risco concreto"
    especifico = "Art. 2º O controle judicial será motivado por risco concreto."
    state.normas_planalto[0].artigos_chave.append(especifico)
    client = AsyncMock()
    client.generate.return_value = plano("L3")
    await contribution.planejar(client, state)
    dados = json.loads(client.generate.await_args.kwargs["prompt"])
    assert dados["dispositivos_destacados"] == ["L3"]
    assert next(iter(dados["fontes"])) == "L3"
    assert state.matriz_evidencias[1]["trecho"] == especifico


@pytest.mark.asyncio
@pytest.mark.parametrize("id_resposta", ["L3", "D1", "L999"])
async def test_nova_tentativa_vincula_somente_dispositivo_disponivel(id_resposta):
    state = artigo()
    state.normas_planalto[0].artigos_chave.append("Art. 2º Outra regra.")
    dados = json.loads(plano())
    item = dados["matriz"].pop()
    dados["matriz"].append(dict(item, fonte="D2"))
    state.referencias_registradas.append(state.referencias_registradas[0].model_copy())
    item["fonte"] = id_resposta
    client = AsyncMock()
    incompleto = json.dumps(dados)
    client.generate.side_effect = [incompleto, incompleto, json.dumps(item)]
    with pytest.raises(ValueError, match="sem cobertura"):
        await contribution.planejar(client, state)
    assert client.generate.await_count == 1
    if id_resposta == "L3":
        await contribution.planejar(client, state)
        assert state.matriz_evidencias[-1]["trecho"] == "Art. 1º Regra limitada."
        assert not state.erro_contribuicao
    else:
        with pytest.raises(ValueError, match="sem cobertura"):
            await contribution.planejar(client, state)
        assert not state.matriz_evidencias and not state.plano_contribuicao
    prompts = [json.loads(c.kwargs["prompt"]) for c in client.generate.await_args_list]
    assert not prompts[0]["falha_anterior"] and "dispositivo" in prompts[1]["falha_anterior"]
    assert set(prompts[2]["fontes"]) == {"L3", "L4"}
    assert "julgado (J)" not in prompts[1]["cobertura_obrigatoria"]


@pytest.mark.asyncio
@pytest.mark.parametrize("quantidade,com_julgado", [(10, False), (2, True)])
async def test_repeticao_sem_espaco_ou_com_multiplas_lacunas_bloqueia(quantidade, com_julgado):
    state = artigo()
    state.erro_contribuicao = "ARG-01 — Matriz sem cobertura de dispositivo (L)."
    ref = state.referencias_registradas[0]
    state.referencias_registradas = [
        ref.model_copy(update={"titulo": f"Estudo {i}"}) for i in range(quantidade)
    ]
    if com_julgado:
        state.precedentes_mcp = DocumentoAcademicoState(precedentes_mcp=[
            dict(tribunal="STJ", processo="REsp 123", data_julgamento="", relator="",
                 origem="oficial", ementa="Distinção entre urgência e mérito.")]).precedentes_mcp
    dados = json.loads(plano())
    dados["matriz"] = [dict(dados["matriz"][0], fonte=f"D{i+1}") for i in range(quantidade)]
    client = AsyncMock()
    client.generate.return_value = json.dumps(dados)
    with pytest.raises(ValueError, match="sem cobertura"):
        await contribution.planejar(client, state)
    client.generate.assert_awaited_once()
    assert not state.matriz_evidencias and not state.plano_contribuicao


@pytest.mark.asyncio
async def test_astra_compartilha_contexto_e_preserva_revisoes_independentes():
    import asyncio

    import httpx

    from src.config import ASTRA_MODEL, selected_models
    from src.llm import LlmClient

    estado = artigo()
    estado.desenho_metodologico = "Pesquisa documental. " * 300
    estado.matriz_evidencias = [{"trecho": 'Trecho com aspas " e acentos.'}]
    chamadas = []
    ativas = 0
    simultaneas = []

    async def responder(request):
        nonlocal ativas
        corpo = json.loads(request.content)
        fixo, variavel = corpo["messages"][-1]["content"]
        dados = json.loads(fixo["text"] + variavel["text"])
        chamadas.append((corpo["prompt_cache_key"], fixo, dados))
        ativas += 1
        await asyncio.sleep(0)
        simultaneas.append(ativas)
        ativas -= 1
        return httpx.Response(200, json={"choices": [
            {"message": {"content": critica(trecho=dados["paragrafos"]["1"])}}]})

    cliente = LlmClient(provider="openrouter", api_key="teste", transport=httpx.MockTransport(responder))
    secoes = {k: "Texto específico da seção " + k + " a conferir." for k in ("A", "B", "C")}
    token = selected_models.set({"defense": ASTRA_MODEL})
    try:
        assert await contribution.revisar(cliente, estado, secoes) == list(secoes.values())
        await contribution.revisar(cliente, estado, {"Conclusão": "Uma conclusão específica para avaliar."})
        estado.matriz_evidencias[0]["trecho"] = "Outro fundamento"
        await contribution.revisar(cliente, estado, {"Nova": "Uma seção com fundamento diferente."})
    finally:
        selected_models.reset(token)
    assert simultaneas[:3] == [1, 2, 1]
    assert [dados["secao"] for _, _, dados in chamadas] == ["A", "B", "C", "Conclusão", "Nova"]
    assert all((chave, bloco) == chamadas[0][:2] for chave, bloco, _ in chamadas[:4])
    assert chamadas[-1][0] != chamadas[0][0]
    assert "Texto específico" not in chamadas[0][1]["text"]
    assert '"instrucao"' not in chamadas[0][1]["text"]
    assert chamadas[0][2]["matriz"][0]["trecho"] == 'Trecho com aspas " e acentos.'


@pytest.mark.asyncio
@pytest.mark.parametrize("persistente", [True, False])
async def test_documental_refaz_apenas_resumos_com_coleta_indevida(persistente):
    state = artigo()
    chamadas = []
    corpo = "Exame do risco concreto e das alternativas. " * 20

    async def gerar(**kw):
        sistema = kw.get("system_prompt", "")
        if "Planeje uma contribuição" in sistema:
            return plano()
        if "parecerista adversarial" in sistema:
            return critica()
        if "escreva dois resumos" in kw["prompt"]:
            chamadas.append(kw["prompt"])
            alegacao = "We use descriptive jurimetrics. " if persistente or len(chamadas) == 1 else ""
            return json.dumps({"resumo": corpo, "abstract": alegacao + corpo})
        return corpo

    cliente = AsyncMock(api_key="fixture")
    cliente.generate.side_effect = gerar
    mcp = AsyncMock(pesquisar_ementas=AsyncMock(return_value=""))
    await SectionalWriterAgent(mcp_client=mcp, llm_client=cliente).redigir_secoes(state)
    assert len(chamadas) == 2 and "Corrija os dois resumos" in chamadas[-1]
    assert all("método é documental" in p for p in chamadas)
    assert len(state.capitulos) == 4
    assert sum("SEÇÃO 1" in c.kwargs["prompt"] for c in cliente.generate.await_args_list) == 1
    decisao = ChiefAcademicReviewer(threshold=1).avaliar_gate_4_redacao_seccional(state)
    assert any("MET-01" in d.problema_identificado for d in decisao.diretrizes_refatoracao) == persistente
    if persistente:
        assert not decisao.autorizacao_avanco


@pytest.mark.asyncio
async def test_ausencia_da_amostra_impede_consumo_na_redacao_jurimetrica():
    state = artigo()
    state.metodo_executado = "jurimetria"
    state.desenho_metodologico = "Pesquisa sobre uma amostra alegada."
    client = AsyncMock(api_key="fixture")
    mcp = AsyncMock()
    await SectionalWriterAgent(mcp_client=mcp, llm_client=client).redigir_secoes(state)
    client.generate.assert_not_awaited()
    mcp.pesquisar_ementas.assert_not_awaited()
    assert "MET-01" in state.erro_contribuicao
    assert not ChiefAcademicReviewer(threshold=1).avaliar_gate_4_redacao_seccional(state).autorizacao_avanco


@pytest.mark.asyncio
async def test_plano_exige_dispositivos_do_recorte_e_repara_so_a_lacuna():
    state = artigo()
    state.desenho_metodologico = "Confrontar os arts. 12-D, 19 e 22 da Lei 11.340/2006."
    norma = state.normas_planalto[0]
    norma.numero = "11.340/2006"
    norma.artigos_chave = ["Art. 12-D. Regra.", "Art. 19. Audiência.", "Art. 22. Limites."]
    state.normas_planalto.append(norma.model_copy(update={"numero": "222/2026",
                                                          "artigos_chave": ["Art. 19. Outro diploma."]}))
    dados = json.loads(plano())
    item = dados["matriz"][1]
    dados["matriz"].extend(dict(item, fonte=k) for k in ("L4", "L5"))
    client = AsyncMock()
    client.generate.side_effect = [json.dumps(dados)] * 2 + [json.dumps(dict(item, fonte="L3"))]
    with pytest.raises(ValueError, match="19"):
        await contribution.planejar(client, state)
    assert not state.matriz_evidencias
    await contribution.planejar(client, state)
    assert state.matriz_evidencias[-1]["trecho"] == norma.artigos_chave[1]
    assert list(json.loads(client.generate.await_args.kwargs["prompt"])["fontes"]) == ["L3"]


@pytest.mark.asyncio
@pytest.mark.parametrize("invalida", [None, "erro", "curta", "coleta", "percentual", "longa"])
async def test_revisao_dirigida_do_abstract_preserva_corpo_e_resumo(invalida):
    state = artigo()
    state.capitulos = {"1. Método": "A efetivação requer instalação."}
    state.resumo = "A efetivação depende da instalação. " * 24
    state.abstract = "Effectiveness depends on installation. " * 30
    antes = state.model_dump()
    proposta = "Implementation requires installation of equipment. " * 24
    opcoes = {"erro": "texto inválido", "curta": "Short.", "coleta": proposta + "We collected 12 cases.",
              "percentual": proposta + "Over 80%.", "longa": proposta * 3}
    llm = AsyncMock(api_key="fixture")
    llm.generate.return_value = ("inválido" if invalida == "erro" else
                                 json.dumps({"abstract": opcoes.get(invalida, proposta).strip()}))
    await SectionalWriterAgent(llm_client=llm).revisar_conforme_banca(state,
        "Auditoria [JUR-01 Abstract — L1.2 — implementação]; Abstract — «Effectiveness»: Rever tradução.")
    llm.generate.assert_awaited_once()
    prompt = llm.generate.await_args.kwargs["prompt"]
    assert state.resumo.strip() in prompt and "A efetivação requer instalação." in prompt
    if not invalida:
        antes["abstract"] = proposta.strip()
    assert state.model_dump() == antes


@pytest.mark.asyncio
async def test_revisao_bilingue_apos_revisao_da_secao_e_atomica():
    state = artigo()
    state.capitulos = {"1. Introdução": "Afirmação categórica.", "2. Discussão": "Preservar discussão."}
    state.resumo = "O recorte não permite inferir eficácia. " * 21
    state.abstract = "The order is effective. " * 30
    resumo = state.resumo
    abstract = state.abstract
    novo = "O excerto não esclarece o alcance da medida. " * 14
    traducao = "The excerpt does not establish effectiveness. " * 18
    llm = AsyncMock(api_key="fixture")
    llm.generate.side_effect = [novo, json.dumps({"resumo": novo, "abstract": None}),
                                json.dumps({"resumo": novo, "abstract": traducao})]
    writer = SectionalWriterAgent(llm_client=llm)
    criticas = "Resumo — «alcance»: Rever.; JUR-01 Abstract — L2.1 — rever."
    await writer.revisar_conforme_banca(state, "S1P2 — «Afirmação»: Restrinja ao excerto. " + criticas)
    assert llm.generate.await_count == 2
    assert novo.strip() in llm.generate.await_args.kwargs["prompt"]
    assert state.capitulos["2. Discussão"] == "Preservar discussão."
    assert (state.resumo, state.abstract) == (resumo, abstract)
    await writer.revisar_conforme_banca(state, criticas)
    assert llm.generate.await_count == 3
    assert (state.resumo, state.abstract) == (novo.strip(), traducao.strip())


@pytest.mark.asyncio
async def test_plano_nao_substitui_paragrafo_ausente_por_artigo():
    state = artigo()
    state.problema_pesquisa = "O art. 1º, § 3º, permite a revisão?"
    client = AsyncMock()
    with pytest.raises(ValueError, match="§3"):
        await contribution.planejar(client, state)
    client.generate.assert_not_awaited()
    assert state.erro_contribuicao.startswith("JUR-01")


@pytest.mark.asyncio
async def test_lista_de_artigos_sem_recorte_intermediario_bloqueia_antes_de_gerar():
    state = artigo()
    state.desenho_metodologico = "Confrontar os arts. 1º, 19 e 22."
    state.normas_planalto[0].artigos_chave.append("Art. 22. Regra.")
    client = AsyncMock()
    with pytest.raises(ValueError, match="art. 19"):
        await contribution.planejar(client, state)
    client.generate.assert_not_awaited()
