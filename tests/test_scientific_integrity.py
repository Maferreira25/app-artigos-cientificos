import pytest

from src.agents.chief_academic_reviewer import ChiefAcademicReviewer
from src.agents.defense_validator_agent import DefenseValidatorAgent
from src.agents.methodology_agent import MethodologyAgent
from src.export_validation import validar_entrega
from src.exporter import AcademicExporter
from src.schemas import (
    AmostraJudicialSchema,
    ArtigoCientificoPesquisadoSchema,
    DadoEmpiricoSchema,
    DocumentoAcademicoState,
)
from src.scientific_integrity import (
    erros_dados,
    erros_estrutura,
    erros_metodo,
    versao_cientifica,
)


def test_empty_sample_is_not_evidence():
    state = DocumentoAcademicoState(
        desenho_metodologico="Jurimetria descritiva. " * 20,
        dados_jurimetria={"tribunal": "STJ", "amostra_coletada": ""},
    )
    assert not ChiefAcademicReviewer().avaliar_gate_3_metodologico(state).autorizacao_avanco


def test_critical_issue_cannot_be_diluted():
    state = DocumentoAcademicoState(capitulos={str(i): "texto" for i in range(40)})
    result = ChiefAcademicReviewer().avaliar_gate_5_citacoes_banca(state, ["FON-01 fonte inexistente"])
    assert not result.autorizacao_avanco


@pytest.mark.parametrize("text", ["Oliveira (2023)", "(Oliveira, 2023)", "Oliveira e Silva (2025)"])
def test_local_author_year(text):
    state = DocumentoAcademicoState(resumo=text, referencias_registradas=[
        ArtigoCientificoPesquisadoSchema(titulo="Estudo", autores="Ana Oliveira", ano="2025",
                                        periodico_ou_repositorio="Revista", verificada=True)
    ])
    assert DefenseValidatorAgent().auditar_citacoes_contra_corpus(state)


def test_anonymous_export(tmp_path):
    state = DocumentoAcademicoState(titulo="Pesquisa", status_geral="HOMOLOGADO_SUCESSO",
                                    palavras_chave=["direito", "proteção"])
    text = AcademicExporter(tmp_path).gerar_markdown_consolidado(state).read_text(encoding="utf8")
    assert "Pesquisador Acadêmico" not in text and "Qualis" not in text
    assert "direito; proteção." in text


def amostra():
    return AmostraJudicialSchema(
        consulta="Proteção", tribunal="STJ", periodo="2024–2025", criterio="Decisões de mérito",
        indicador="concessões", registros=list("abcdefghijab"),
        exclusoes={"i": "fora do período", "j": "decisão interlocutória"}, positivos=list("abc"),
    )


class Coletor:
    endpoint = "simulado"

    def __init__(self, raw):
        self.raw = raw

    async def extrair_jurimetria(self, *args, **kwargs):
        if self.raw is None:
            raise TimeoutError
        return self.raw

    async def gerar_painel_jurimetria_empirica(self, *args, **kwargs):
        return "88% dos registros do painel"

    async def generate(self, **kwargs):
        raise RuntimeError("Sem modelo")


@pytest.mark.asyncio
@pytest.mark.parametrize("raw", [None, "", "12 resultados", "{}", '{"registros":[]}'])
async def test_no_sample_and_datajud_separate(raw):
    c = Coletor(raw)
    agent = MethodologyAgent(c, c, c)
    state = DocumentoAcademicoState(tema="Proteção", referencias_registradas=[
        ArtigoCientificoPesquisadoSchema(titulo="Artigo", autores="Ana", verificada=True,
                                        periodico_ou_repositorio="Estudos")])
    await agent.definir_metodologia(state)
    assert not erros_metodo(state)
    assert state.metodo_executado == "documental"
    assert "88%" in state.dados_jurimetria["datajud"]
    assert "88%" not in state.desenho_metodologico
    state.resumo = "A pesquisa não realizou jurimetria descritiva."
    assert not erros_dados(state)
    state.resumo = "A pesquisa emprega jurimetria descritiva."
    assert erros_dados(state)
    state.metodo_solicitado = "jurimetria"
    await agent.definir_metodologia(state)
    assert state.metodo_executado == "pendente"
    assert not ChiefAcademicReviewer().avaliar_gate_3_metodologico(state).autorizacao_avanco


@pytest.mark.asyncio
async def test_recompute_and_detect_tampering():
    c = Coletor(amostra().model_dump_json())
    state = DocumentoAcademicoState(tema="Proteção")
    await MethodologyAgent(c, c, c).definir_metodologia(state)
    assert state.metodo_executado == "jurimetria"
    result = state.dados_jurimetria["resultado"]
    assert (result["n"], result["duplicados"], result["percentual"]) == (8, 2, 37.5)
    assert not erros_metodo(state)
    state.conclusao = "As concessões alcançaram 37,5%."
    assert not erros_dados(state)
    state.conclusao = "As revogações alcançaram 37,5%."
    assert erros_dados(state)
    state.conclusao = "Amostra de 10 decisões."
    assert erros_dados(state)
    state.conclusao = "4 de 8 decisões."
    assert erros_dados(state)
    state.conclusao = "3 de 8 decisões."
    assert not erros_dados(state)
    result["n"] = 11
    assert erros_metodo(state)
    state.tema = "Outro tema"
    await MethodologyAgent(c, c, c).definir_metodologia(state)
    assert state.amostra_judicial is None
    assert "resultado" not in state.dados_jurimetria


@pytest.mark.parametrize("update", [
    {"positivos": ["i"]}, {"positivos": ["a", "a"]}, {"exclusoes": {"z": "ausente"}},
    {"registros": []}, {"exclusoes": {"a": " "}},
])
def test_invalid_sample(update):
    with pytest.raises(ValueError):
        amostra().model_copy(update=update).calcular()


def test_unconfirmed_snippet_is_not_evidence():
    source = DadoEmpiricoSchema(indicador="prevalência", valor="22%", fonte_institucional="Instituto",
                                url="https://example.org", trecho_literal="prevalência 22%")
    state = DocumentoAcademicoState(resumo="A prevalência atingiu 22%.", dados_empiricos_oficiais=[source])
    assert erros_dados(state)
    source.documento_conferido = True
    assert not erros_dados(state)


def test_duplicate_arguments_and_headings():
    state = DocumentoAcademicoState(capitulos={
        "1. Introdução": "Argumento repetido. " * 15,
        "2. Discussão": "### 2.1 A autonomia das medidas de proteção\n\n"
                        "### 2.2 Autonomia das medidas de proteção\n\n" + "Argumento repetido. " * 15,
    })
    assert len(erros_estrutura(state)) == 2
    assert not ChiefAcademicReviewer().avaliar_gate_4_redacao_seccional(state).autorizacao_avanco


@pytest.mark.parametrize("text, valid", [
    ("Santos Junior, Rodrigues e Pacheco (2026)", True),
    ("(SANTOS JUNIOR; RODRIGUES; PACHECO, 2026)", True),
    ("Santos Junior, Rodrigues e Pacheco (2025)", False),
    ("Silva Junior, Rodrigues e Pacheco (2026)", False),
    ("(Silva Junior; Rodrigues; Pacheco, 2026)", False),
])
def test_unaccented_junior_preserves_full_surname(text, valid):
    source = ArtigoCientificoPesquisadoSchema(
        titulo="Estudo", ano="2026", autores="Pedro Santos Junior, Ana Rodrigues, João Pacheco",
        periodico_ou_repositorio="Revista", verificada=True)
    state = DocumentoAcademicoState(resumo=text, referencias_registradas=[source])
    errors = DefenseValidatorAgent().auditar_citacoes_contra_corpus(state)
    assert (not errors) is valid
    if not valid:
        assert "FON-01" in errors[0]


def test_same_author_year_ambiguous_or_unverified():
    source = ArtigoCientificoPesquisadoSchema(titulo="Estudo", autores="Ana Silva", ano="2024",
                                             periodico_ou_repositorio="Revista", verificada=True)
    state = DocumentoAcademicoState(abstract="Silva (2024)", referencias_registradas=[source])
    agent = DefenseValidatorAgent()
    assert not agent.auditar_citacoes_contra_corpus(state)
    state.referencias_registradas.append(source.model_copy(update={"titulo": "Outro estudo"}))
    assert agent.auditar_citacoes_contra_corpus(state)
    source.verificada = False
    assert not agent.auditar_citacoes_contra_corpus(state)
    state.referencias_registradas.pop()
    assert agent.auditar_citacoes_contra_corpus(state)


def test_delivery_and_changed_document(tmp_path):
    state = DocumentoAcademicoState(titulo="Teste de integridade científica", autores=["Ana Costa"],
                                    resumo="Análise de fontes documentais.", abstract="A documentary study.",
                                    capitulos={"1. Introdução": "O argumento principal remete a uma fonte primária."},
                                    status_geral="HOMOLOGADO_SUCESSO")
    state.versao_avaliada = versao_cientifica(state)
    exporter = AcademicExporter(tmp_path)
    md = exporter.gerar_markdown_consolidado(state)
    assert "Ana Costa" in md.read_text(encoding="utf8")
    docx = exporter.compilar_docx(md)
    pdf = exporter.compilar_pdf(md)
    validar_entrega(md, [docx, pdf])
    for bad in [None, tmp_path / "missing.docx"]:
        with pytest.raises(ValueError, match="EXP-01"):
            validar_entrega(md, [bad])
    md.write_text("Parágrafo novo que não faz parte dos documentos originais.", encoding="utf8")
    with pytest.raises(ValueError, match="EXP-01"):
        validar_entrega(md, [docx])
    state.conclusao = "Edição posterior"
    with pytest.raises(ValueError, match="EXP-01"):
        exporter.gerar_markdown_consolidado(state)


def test_paragrafos_longos_detecta_excesso_e_ignora_titulos_e_citacoes():
    from src.scientific_integrity import paragrafos_longos

    state = DocumentoAcademicoState(
        titulo="Teste de parágrafos",
        capitulos={
            "1. Introdução": (
                "# 1. Introdução\n\n"
                + "> " + "citação literal longa " * 60 + "\n\n"
                + "parágrafo curto adequado. " * 20 + "\n\n"
                + "parágrafo muito longo " * 80
            )
        },
    )
    alertas = paragrafos_longos(state, max_palavras=140)
    assert len(alertas) == 1
    assert "parágrafo 4" in alertas[0] and "240 palavras" in alertas[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("offline", [True, False])
@pytest.mark.parametrize("cache", [True, False])
async def test_review_before_release_with_legal_source(monkeypatch, tmp_path, offline, cache):
    from src.orchestrator import AcademicPipelineOrchestrator
    from src.rag_store import RagStore
    from src.schemas import NormaPlanaltoSchema, PrecedenteJudicialSchema

    pipe = AcademicPipelineOrchestrator(rag_store=RagStore(storage_dir=tmp_path / "corpus"),
                                        max_gate_retries=0)
    calls = []

    async def epistemic(state, *args, **kwargs):
        state.problema_pesquisa = "Como compatibilizar tutela imediata e contraditório diferido?"
        state.hipotese = "A medida pode ser adequada se o risco puder ser demonstrado."
        return state

    async def literature(state):
        state.marco_teorico = "Discussão dos limites da medida protetiva à luz das posições divergentes na análise das tutelas de urgência."
        state.precedentes_mcp = [PrecedenteJudicialSchema(
            tribunal="STJ", processo="REsp 123/SP", origem="mcp", data_julgamento="2025-01-01",
            ementa="Tutela de urgência.", relator="Teste")]
        return state

    async def write(state):
        state.capitulos = {
            "1. Introdução": "A Lei nº 15.383/2026 fundamenta a análise. " + "Risco e contraditório. " * 8,
            "2. Desenvolvimento": "O STJ REsp 123/SP é o registro simulado. " + "O argumento adverso é limitado. " * 8,
            "3. Método": "Critérios de seleção e exclusão. " * 8,
            "4. Conclusão": "O alcance do critério é restrito ao caso hipotético. " * 5,
        }
        if cache:
            state.capitulos["1. Introdução"] = "Risco e contraditório. " * 10
            state.normas_planalto = [NormaPlanaltoSchema(
                numero="15.383/2026", ano="2026", fonte="planalto_cache", artigos_chave=["Art. 1º"],
                url="https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2026/lei/l15383.htm")]
            state.matriz_evidencias = [dict(fonte="L1", referencia="Lei 15.383/2026", trecho="Art. 1º",
                                            premissa="Risco", limite="Simulação")]
        state.resumo = "Aplica-se método documental ao problema descrito no artigo. " * 15
        state.abstract = "The study examines urgency and procedural safeguards using documentary sources. " * 12
        return state

    async def resolve(text, existing):
        calls.append("lei")
        if cache:
            assert "Lei 15.383/2026" in text
            if offline:
                return existing
        if offline:
            raise TimeoutError
        return [NormaPlanaltoSchema(numero="15.383/2026", ano="2026", ementa="Monitoração eletrônica.",
                                     url="https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2026/lei/l15383.htm")]

    async def banca(state):
        calls.append("banca")
        assert bool(state.normas_planalto) == (cache or not offline)
        return [], "Parecer simulado"

    monkeypatch.setattr(pipe.epistemic_agent, "formular_problema_e_hipotese", epistemic)
    monkeypatch.setattr(pipe.lit_review_agent, "conduzir_revisao_bibliografica", literature)
    monkeypatch.setattr(pipe.lit_review_agent.planalto_client, "resolver_normas_citadas", resolve)
    monkeypatch.setattr(pipe.writer_agent, "redigir_secoes", write)
    monkeypatch.setattr(pipe.defense_agent, "submeter_a_banca_sintetica", banca)
    pipe.methodology_agent.llm_client = Coletor(None)
    state = await pipe.executar_pipeline_completo("Teste documental", "Proteção", metodo="documental",
                                                 max_refinement_cycles=0)
    assert calls == ["lei", "banca"]
    report = AcademicExporter(tmp_path).gerar_parecer_cientifico(state).read_text(encoding="utf8")
    if offline:
        assert state.status_geral == "REPROVADO_GATE_5"
        assert "JUR-01" in report
    else:
        assert state.status_geral == "HOMOLOGADO_SUCESSO"
        assert state.versao_avaliada == versao_cientifica(state)
        assert "15.383/2026" in report and "GATE_6" in report


@pytest.mark.parametrize("text", [
    "Toda fiança policial é proibida sem exceção.",
    "Toda ameaça depende de representação.",
    "A monitoração exige sempre prévia autorização judicial.",
    "O vicaricídio foi criado pela Lei nº 15.383/2026.",
])
@pytest.mark.asyncio
async def test_material_legal_findings_block_even_long_papers(text):
    import json

    class Banca:
        api_key = "simulada"

        async def generate(self, prompt, **kwargs):
            assert "fiança policial" in prompt and "vicaricídio" in prompt
            return json.dumps({"parecer": "Exceção omitida", "apontamentos": [{
                "local": "S1P1", "trecho": text, "problema": "Erro de atribuição ou generalização",
                "correcao": "Conferir dispositivo primário.", "severidade": "material",
            }]})

    state = DocumentoAcademicoState(capitulos={"Introdução": text})
    errors, report = await DefenseValidatorAgent(mcp_client=Coletor(None), llm_client=Banca()).submeter_a_banca_sintetica(state)
    assert len(errors) == 1 and "[material]" in errors[0]
    assert "Contagem sem validação externa" in report
    assert not ChiefAcademicReviewer().avaliar_gate_5_citacoes_banca(state, errors).autorizacao_avanco


def test_pilot_requires_both_actual_surnames():
    from src.agents.sectional_writer_agent import SectionalWriterAgent
    from src.export_renderers.markdown_utils import gerar_referencias_tematicas

    obra = ArtigoCientificoPesquisadoSchema(
        titulo="Estudo", ano="2022", autores="Jonair Lino da Silva, Norberto Teixeira Cordeiro",
        periodico_ou_repositorio="Revista", verificada=True)
    writer = SectionalWriterAgent()
    assert "Cite exatamente Silva e Cordeiro (2022)" in writer._formatar_doutrina_pesquisada([obra])
    state = DocumentoAcademicoState(referencias_registradas=[obra])
    agent = DefenseValidatorAgent()
    for invalida in ("Jonair e Cordeiro (2022)", "Cordeiro (2022)", "(Silva, 2022)"):
        state.conclusao = invalida
        assert agent.auditar_citacoes_contra_corpus(state)
        assert not gerar_referencias_tematicas(state)
    for valida in ("Silva e Cordeiro (2022)", "(Silva; Cordeiro, 2022)"):
        state.conclusao = valida
        assert not agent.auditar_citacoes_contra_corpus(state)
        assert len(gerar_referencias_tematicas(state)) == 1


@pytest.mark.asyncio
async def test_banca_repairs_both_local_findings_and_citations():
    from src.agents.sectional_writer_agent import SectionalWriterAgent

    class Revisor:
        api_key = "simulada"
        calls = []

        async def generate(self, prompt, **kwargs):
            self.calls.append(prompt)
            return "Texto revisado e delimitado segundo os critérios aplicáveis. " * 8

    model = Revisor()
    state = DocumentoAcademicoState(capitulos={
        "1. Introdução": "Manter intacta.",
        "2. Discussão": "Afirmação sem apoio.",
        "4. Considerações Finais": "Jonair e Cordeiro (2022) sustentam a conclusão.",
    })
    await SectionalWriterAgent(llm_client=model).revisar_conforme_banca(
        state, "S2P1 — Falta de apoio; FON-01 Citação Jonair e Cordeiro (2022) sem referência correspondente.")
    assert len(model.calls) == 2
    assert state.capitulos["1. Introdução"] == "Manter intacta."
    assert state.conclusao.startswith("Texto revisado")
    assert "Jonair" not in state.capitulos["4. Considerações Finais"]


def test_same_score_policy_and_missing_sources():
    low = ChiefAcademicReviewer(threshold=50)
    assert not low.avaliar_gate_3_metodologico(DocumentoAcademicoState()).autorizacao_avanco
    strict = ChiefAcademicReviewer(threshold=97)
    state = DocumentoAcademicoState(metodo_executado="documental", desenho_metodologico="Análise documental",
                                    dados_jurimetria={"fontes_documentais": ["Documento"]})
    assert not strict.avaliar_gate_3_metodologico(state).autorizacao_avanco


def test_abbreviated_case_requires_explicit_court_and_unambiguous_source(tmp_path):
    from src.export_renderers.markdown_utils import gerar_referencias_tematicas
    from src.rag_store import RagStore
    from src.schemas import PrecedenteJudicialSchema

    p = PrecedenteJudicialSchema(tribunal="STF", processo="ADI 6138", origem="oficial",
                                 data_julgamento="", relator="", ementa="Decisão sobre medidas protetivas")
    state = DocumentoAcademicoState(precedentes_mcp=[p], resumo="Aplica-se a ADI 6138.")
    agent = DefenseValidatorAgent(rag_store=RagStore(storage_dir=tmp_path))
    assert agent.auditar_citacoes_contra_corpus(state)
    state.capitulos = {"Análise": "Precedente relevante (STF, ADI 6138)."}
    assert not agent.auditar_citacoes_contra_corpus(state)
    assert len(gerar_referencias_tematicas(state)) == 1
    state.precedentes_mcp.append(p.model_copy(update={"tribunal": "TJSP"}))
    assert agent.auditar_citacoes_contra_corpus(state)
    state.resumo = "TJGO ADI 6138."
    assert agent.auditar_citacoes_contra_corpus(state)


def test_pdf_preserves_paragraphs_and_many_long_notes(tmp_path):
    import pymupdf

    md = tmp_path / "notas.md"
    chamadas = " ".join(f"Autor {n} (2025)[^{n}]." for n in range(1, 9))
    notas = "\n\n".join(f"[^{n}]: Estudo {n}. " + "Estudo documental. " * 15 + f"FimNota{n}."
                         for n in range(1, 9))
    md.write_text("# Artigo com notas\n\n" + chamadas + "\n\n"
                  + ("O caso de Execuc\u0327a\u0303o Penal depende do fundamento. " * 120)
                  + "\n\n## Notas\n\n" + notas, encoding="utf8")
    pdf = AcademicExporter(tmp_path).compilar_pdf(md)
    validar_entrega(md, [pdf])
    with pymupdf.open(pdf) as document:
        text = "".join(page.get_text() for page in document)
        assert len(document) > 1
        assert "Execução Penal" in text
        assert all(f"FimNota{n}" in text for n in range(1, 9))


def test_cnj_completo_e_abreviado_no_resumo_e_referencias(tmp_path):
    from src.export_renderers.markdown_utils import gerar_referencias_tematicas
    from src.rag_store import RagStore
    from src.schemas import PrecedenteJudicialSchema

    cnj = "5456926-06.2026.8.09.0132"
    p = PrecedenteJudicialSchema(tribunal="TJGO", processo=f"HC {cnj}", origem="nexus",
                                 data_julgamento="", relator="", ementa="Trecho", nexus_id=1)
    stj = p.model_copy(update={"tribunal": "STJ", "processo": "AgRg no RHC 235367", "nexus_id": 2})
    s = DocumentoAcademicoState(precedentes_mcp=[p, stj], resumo="HC 5456926-06 e AgRg no RHC 235367.",
        capitulos={"Método": f"Tese do TJGO no HC n. {cnj}. Excerto do STJ no AgRg no RHC 235367."})
    agent = DefenseValidatorAgent(rag_store=RagStore(storage_dir=tmp_path))
    assert not agent.auditar_citacoes_contra_corpus(s)
    assert len(gerar_referencias_tematicas(s)) == 2
    s.precedentes_mcp.append(p.model_copy(update={"processo": "HC 5456926-06.2025.8.09.0132"}))
    assert agent.auditar_citacoes_contra_corpus(s)
    s.precedentes_mcp = [p]
    s.capitulos = {}
    assert agent.auditar_citacoes_contra_corpus(s)
    s.resumo = f"Exame do HC {cnj}."
    assert not agent.auditar_citacoes_contra_corpus(s)
    for frase in (f"TJSP HC {cnj}", f"RHC {cnj}", f"HC {cnj}/SP", "HC 5456926-06", "HC 5456926"):
        s.resumo = frase
        assert agent.auditar_citacoes_contra_corpus(s), frase
    s.resumo = f"TJGO HC {cnj} e TJSP HC 5456926-06."
    assert agent.auditar_citacoes_contra_corpus(s)
    s.resumo = f"HC {cnj}"
    s.precedentes_mcp.append(p.model_copy(update={"tribunal": "TJSP"}))
    assert agent.auditar_citacoes_contra_corpus(s)
