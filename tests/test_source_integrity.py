import json

import pytest

from src.agents.defense_validator_agent import DefenseValidatorAgent
from src.agents.sectional_writer_agent import SectionalWriterAgent
from src.evidence import recovered_cases
from src.export_renderers.markdown_utils import gerar_referencias_tematicas
from src.exporter import AcademicExporter
from src.orchestrator import AcademicPipelineOrchestrator
from src.rag_store import RagStore
from src.schemas import ArtigoCientificoPesquisadoSchema, DocumentoAcademicoState


def test_mcp_ai_does_not_treat_a_mentioned_case_as_document_identity():
    data = '{"result":{"registros":[{"autoridade":"STJ","numeracao":null,"ementa":"Cita o REsp 111/SP"},' \
           '{"autoridade":"STJ","numeracao":"REsp 234/SP","data_julgamento":"2024-08-01"}]}}'
    cases = recovered_cases(data)
    assert [(c.processo,c.tribunal,c.data_julgamento) for c in cases] == [("REsp 234/SP","STJ","2024-08-01")]


def test_bibliography_recognizes_verified_author_year_and_excludes_uncited_sources():
    cited = ArtigoCientificoPesquisadoSchema(
        titulo="Modulação de efeitos", autores="Marciano Buffon, Juliano Dossena",
        ano="2014", periodico_ou_repositorio="Revista Jurídica", verificada=True,
        doi_ou_url="https://example.org/2014",
    )
    uncited = cited.model_copy(update={"titulo": "Outro artigo", "autores": "Wagner Serpa", "ano": "2011"})
    unverified = cited.model_copy(update={"titulo": "Fonte sem verificação", "autores": "Maria Souza", "verificada": False})
    state = DocumentoAcademicoState(
        capitulos={"Análise": "Buffon e Dossena (2014) sustentam a tese; Souza (2014) discorda."},
        referencias_registradas=[cited, uncited, unverified],
    )
    refs = gerar_referencias_tematicas(state)
    assert len(refs) == 1
    assert "Modulação de efeitos" in refs[0]


def test_verified_author_year_creates_pdf_footnote_and_reference(tmp_path):
    from zipfile import ZipFile

    import pymupdf

    source = ArtigoCientificoPesquisadoSchema(
        titulo="Estudo da modulação", autores="Ana Silva", ano="2024",
        periodico_ou_repositorio="Revista Jurídica", verificada=True,
        doi_ou_url="https://example.org/estudo",
    )
    state = DocumentoAcademicoState(
        titulo="Artigo de teste", status_geral="HOMOLOGADO_SUCESSO",
        capitulos={"1. Introdução": "Silva (2024) examina a modulação de efeitos no direito tributário."},
        referencias_registradas=[source],
    )
    exporter = AcademicExporter(output_dir=tmp_path)
    markdown = exporter.gerar_markdown_consolidado(state)
    content = markdown.read_text(encoding="utf-8")
    assert "Silva (2024)[^1]" in content
    assert "[^1]: Ana Silva. Estudo da modulação." in content
    pdf = exporter.compilar_pdf(markdown)
    assert pdf is not None
    pages = pymupdf.open(pdf)
    assert "Estudo da modulação" in pages[0].get_text()
    assert "https://example.org/estudo" in pages[0].get_text()
    docx_file = exporter.compilar_docx(markdown)
    assert docx_file is not None
    with ZipFile(docx_file) as package:
        document_xml = package.read("word/document.xml").decode("utf-8")
        footnotes_xml = package.read("word/footnotes.xml").decode("utf-8")
        assert 'w:footnoteReference w:id="1"' in document_xml
        assert "Estudo da modulação" in footnotes_xml


def test_exact_identity_and_actual_use(tmp_path):
    state = DocumentoAcademicoState(precedentes_mcp=recovered_cases(
        '{"items":[{"tribunal":"STJ","processo":"REsp 1.234/SP","ementa":"Trecho original"}]}'))
    assert state.precedentes_mcp[0].data_julgamento == ""
    source = ArtigoCientificoPesquisadoSchema(titulo="Estudo da amostra", autores="A. Silva",
        periodico_ou_repositorio="Revista", verificada=True, id_citacao="doi:10.1234/a")
    state.referencias_registradas = [source, source.model_copy(update={"titulo": "Outro", "id_citacao": "outro"})]
    state.capitulos = {"Análise": "STJ REsp 1234/SP. Estudo da amostra."}
    agent = DefenseValidatorAgent(rag_store=RagStore(storage_dir=tmp_path))
    assert agent.auditar_citacoes_contra_corpus(state) == []
    assert len(gerar_referencias_tematicas(state)) == 2
    for invalid in ("REsp 123/SP", "REsp 1234/RJ", "AREsp 1234/SP", "STF REsp 1234/SP"):
        state.capitulos = {"Análise": invalid}
        assert agent.auditar_citacoes_contra_corpus(state)
        assert gerar_referencias_tematicas(state) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("failed", [True, False])
async def test_absent_sample_never_creates_percentage(failed):
    class Offline:
        async def pesquisar_ementas(self, *args):
            return ""

        async def generate(self, **kw):
            if failed:
                raise RuntimeError("indisponível")
            return "Os resultados apontam para 88% de concordância. " * 15

    state = await SectionalWriterAgent(Offline(), Offline()).redigir_secoes(DocumentoAcademicoState(tema="Tributos"))
    empirical = list(state.capitulos.values())[2]
    assert "%" not in empirical and "pendente" in empirical
    assert not gerar_referencias_tematicas(state)


@pytest.mark.asyncio
@pytest.mark.parametrize("achado", ["A diferença persiste.", "A diferença desaparece."])
async def test_writer_builds_complete_bilingual_summaries_from_manuscript(achado):
    class NoCases:
        async def pesquisar_ementas(self, *args):
            return ""

    class Model:
        calls = 0

        async def generate(self, **kwargs):
            self.calls += 1
            if self.calls == 2:
                return "Argumento documental. " * 750 + achado
            if self.calls == 4:
                assert achado in kwargs["prompt"]
                return "A interpretação depende do conjunto documental examinado. " * 8 + "Limite final: arquivo incompleto."
            if self.calls == 5:
                assert "Manuscrito:" in kwargs["prompt"]
                assert "Limite final: arquivo incompleto." in kwargs["prompt"]
                return __import__("json").dumps({
                    "resumo": " ".join(["Este estudo examina o tema, seu método documental, os argumentos encontrados e as limitações da análise."] * 12),
                    "abstract": " ".join(["This study examines the topic, its documentary method, the arguments found, and the limits of the analysis."] * 12),
                })
            return "A análise documental do problema exige examinar as fontes disponíveis e os limites da evidência. " * 12

    state = await SectionalWriterAgent(NoCases(), Model()).redigir_secoes(
        DocumentoAcademicoState(tema="Tributos", resumo="Versão anterior", abstract="Old version")
    )
    assert len(state.resumo.split()) >= 100
    assert len(state.abstract.split()) >= 100
    assert "Research topic:" not in state.abstract


@pytest.mark.asyncio
async def test_writer_rejects_unverified_long_quote():
    class NoCases:
        async def pesquisar_ementas(self, *args):
            return ""

    class Model:
        calls = 0

        async def generate(self, **kwargs):
            self.calls += 1
            if self.calls == 2:
                return ("A análise examina objeções jurídicas de forma detalhada. " * 15
                        + "\n> " + "Esta passagem supostamente literal nunca esteve nas fontes consultadas. " * 5)
            raise RuntimeError("Modelo indisponível")

    state = await SectionalWriterAgent(NoCases(), Model()).redigir_secoes(
        DocumentoAcademicoState(tema="Tributos")
    )
    assert "supostamente literal" not in list(state.capitulos.values())[1]
    assert "pendente" in list(state.capitulos.values())[1]


@pytest.mark.asyncio
async def test_shallow_development_gets_one_targeted_revision():
    class NoCases:
        async def pesquisar_ementas(self, *args):
            return ""

    class Model:
        revisions = 0

        async def generate(self, prompt, **kwargs):
            if prompt.startswith("Revise o desenvolvimento"):
                self.revisions += 1
                paragraph = "A premissa normativa exige confronto com a objeção documentada e delimitação da conclusão. " * 16
                return "\n\n".join([paragraph] * 4)
            return "A análise apresenta o argumento principal e suas limitações documentais. " * 12

    model = Model()
    state = DocumentoAcademicoState(tema="Tributos", web_pesquisa_executada=True)
    result = await SectionalWriterAgent(NoCases(), model).redigir_secoes(state)
    assert model.revisions == 1
    assert len(list(result.capitulos.values())[1].split()) >= 600


@pytest.mark.asyncio
async def test_complete_pipeline_with_empty_research_and_failed_llm_never_publishes_sources(tmp_path, monkeypatch):
    class UnavailableMcp:
        def __getattr__(self, name):
            async def fail(*args, **kwargs):
                raise RuntimeError("Pesquisa indisponível")
            return fail

    class UnavailableLlm:
        api_key = "test"

        async def generate(self, **kwargs):
            raise RuntimeError("Modelo indisponível")

    class EmptyWeb:
        async def pesquisar_tudo(self, *args, **kwargs):
            return []

    class EmptyBooks:
        def buscar_acervo_tematico(self, *args, **kwargs):
            return []

    remote_writes = []

    def forbidden_remote_write(request):
        if request.method not in {"GET", "HEAD"}:
            remote_writes.append((request.method, request.url.path))
        raise RuntimeError("Serviço remoto indisponível")

    import httpx
    remote = httpx.MockTransport(forbidden_remote_write)
    rag = RagStore(storage_dir=tmp_path / "capturas", supabase_transport=remote, qdrant_transport=remote)
    pipeline = AcademicPipelineOrchestrator(
        mcp_client=UnavailableMcp(), rag_store=rag, llm_client=UnavailableLlm(), max_gate_retries=0,
    )
    pipeline.web_researcher = EmptyWeb()
    pipeline.lit_review_agent.web_researcher = pipeline.web_researcher
    pipeline.writer_agent.web_researcher = pipeline.web_researcher
    pipeline.lit_review_agent.books_catalog = EmptyBooks()
    original_gate_1 = pipeline.reviewer.avaliar_gate_1_epistemico

    def allow_epistemic_outline(state):
        # Reach the literature gate despite the deliberately unavailable model.
        return original_gate_1(state).model_copy(update={"autorizacao_avanco": True})

    monkeypatch.setattr(pipeline.reviewer, "avaliar_gate_1_epistemico", allow_epistemic_outline)

    state = await pipeline.executar_pipeline_completo(
        "Pesquisa sem fontes", "Tema sem resultados", max_refinement_cycles=0,
    )

    assert state.status_geral != "HOMOLOGADO_SUCESSO"
    assert state.web_pesquisa_executada
    assert state.web_pesquisa_pendencia
    assert not state.precedentes_mcp
    assert not state.artigos_pesquisados_web
    assert not state.referencias_registradas
    assert not gerar_referencias_tematicas(state)
    assert not remote_writes
    draft = AcademicExporter(output_dir=tmp_path / "resultado").gerar_markdown_consolidado(state).read_text(encoding="utf-8")
    assert "Trabalho pendente de validação" in draft
    assert "Pontifícia Universidade Católica" not in draft
    assert "Pesquisador Acadêmico" not in draft
    assert "# Referências" in draft
    assert "88%" not in draft
@pytest.mark.asyncio
@pytest.mark.parametrize("trecho", ["proves", "texto inexistente"])
async def test_banca_localizes_bilingual_finding(trecho, tmp_path):
    class Banca:
        api_key = "test"

        async def generate(self, prompt, **kwargs):
            assert "S1P2" in prompt
            assert "A amostra sugere" in prompt
            return json.dumps({"parecer": "Revisar tradução", "apontamentos": [{
                "local": "Abstract", "trecho": trecho, "problema": "Certeza ampliada",
                "correcao": "Usar suggests para preservar a ressalva",
            }]})

    state = DocumentoAcademicoState(
        capitulos={"Método": "Primeira premissa.\n\nA amostra sugere uma relação."},
        resumo="A amostra sugere uma relação.", abstract="The sample proves a relationship.",
    )
    banca = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), Banca())
    erros, _ = await banca.submeter_a_banca_sintetica(state)
    assert len(erros) == 1
    if trecho == "proves":
        assert "Abstract" in erros[0] and "suggests" in erros[0]
    else:
        assert "pendente" in erros[0]


@pytest.mark.asyncio
async def test_banca_separates_editorial_suggestions_from_material_blocks(tmp_path):
    class Banca:
        api_key = "test"

        async def generate(self, prompt, **kwargs):
            return json.dumps({
                "parecer": "Conclusão coerente com o recorte.",
                "apontamentos": [
                    {
                        "local": "S1P1",
                        "trecho": "A amostra limitada impede generalização.",
                        "problema": "Poderia explorar desdobramentos futuros.",
                        "correcao": "Considerar agenda de pesquisa futura.",
                        "severidade": "editorial",
                    },
                    {
                        "local": "Abstract",
                        "trecho": "proves",
                        "problema": "Certeza ampliada",
                        "correcao": "Usar suggests",
                        "severidade": "material",
                    },
                ],
            })

    state = DocumentoAcademicoState(
        capitulos={"Conclusão": "A amostra limitada impede generalização."},
        resumo="A amostra limitada impede generalização.",
        abstract="The sample proves universal adoption.",
    )
    banca = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), Banca())
    erros, parecer = await banca.submeter_a_banca_sintetica(state)
    assert len(erros) == 1
    assert "Abstract" in erros[0]
    assert "A amostra limitada impede generalização." not in erros[0]
    assert "Sugestões editoriais (não bloqueantes):" in parecer
    assert "S1P1" in parecer


@pytest.mark.asyncio
async def test_banca_downgrades_future_research_critique_on_bounded_conclusion(tmp_path):
    class Banca:
        api_key = "test"

        async def generate(self, prompt, **kwargs):
            return json.dumps({
                "parecer": "Análise coerente.",
                "apontamentos": [{
                    "local": "S2P1",
                    "trecho": "Essas incertezas evidenciam a necessidade de pesquisas adicionais.",
                    "problema": "Conclusão vaga e pouco fundamentada.",
                    "correcao": "Especificar quais pesquisas adicionais são necessárias.",
                    "severidade": "material",
                }],
            })

    state = DocumentoAcademicoState(
        capitulos={
            "Análise": "Conclusão empírica pendente.",
            "Considerações Finais": "Essas incertezas evidenciam a necessidade de pesquisas adicionais.",
        },
        resumo="A análise empírica permanece pendente.",
        abstract="Empirical analysis remains pending.",
    )
    banca = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), Banca())
    erros, parecer = await banca.submeter_a_banca_sintetica(state)
    assert erros == []
    assert "Sugestões editoriais (não bloqueantes):" in parecer
    assert "S2P1" in parecer


def test_odt_importer_ignores_body_paragraphs_styled_as_headings(tmp_path):
    import zipfile

    from src.importer import AcademicPaperImporter

    odt_file = tmp_path / "artigo.odt"
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
        '<office:body><office:text>'
        '<text:p>INTRODUÇÃO</text:p>'
        '<text:h text:outline-level="1">1. Introdução</text:h>'
        '<text:p>2.1 Seção numerada em parágrafo</text:p>'
        '<text:h text:outline-level="2">A Lei nº 15.384/2026 incluiu o inciso VI ao artigo 7º da Lei nº 11.340/06, dispondo que:</text:h>'
        '<text:p>Texto regular do parágrafo.</text:p>'
        '</office:text></office:body></office:document-content>'
    )
    with zipfile.ZipFile(odt_file, "w") as zf:
        zf.writestr("content.xml", xml)

    md = AcademicPaperImporter().converter_odt_para_markdown(odt_file)
    assert "# INTRODUÇÃO" in md
    assert "# 1. Introdução" in md
    assert "## 2.1 Seção numerada em parágrafo" in md
    assert "# A Lei nº 15.384/2026" not in md
    assert "A Lei nº 15.384/2026 incluiu o inciso VI" in md


def test_footnoted_paragraph_accepts_bullet_text():
    from reportlab.lib.styles import getSampleStyleSheet

    from src.export_renderers.pdf_renderer import FootnotedParagraph

    style = getSampleStyleSheet()["Normal"]
    p = FootnotedParagraph("Item com nota", style, [1], bulletText="•")
    assert p.note_ids == [1]
    assert p.bulletText == "•"


@pytest.mark.asyncio
async def test_banca_chunks_long_manuscripts_into_multiple_batches(tmp_path):
    class Banca:
        api_key = "test"
        calls = 0

        async def generate(self, prompt, **kwargs):
            self.calls += 1
            if "Abstract" in prompt and "The sample proves" in prompt:
                return json.dumps({
                    "parecer": "Lote final revisado.",
                    "apontamentos": [{
                        "local": "Abstract",
                        "trecho": "proves",
                        "problema": "Certeza ampliada",
                        "correcao": "Usar suggests",
                        "severidade": "material",
                    }],
                })
            return json.dumps({"parecer": "Lote inicial sem ressalvas.", "apontamentos": []})

    banca_llm = Banca()
    long_text = "Parágrafo analítico suficientemente longo para forçar fatiamento em lotes. " * 200
    state = DocumentoAcademicoState(
        capitulos={"Introdução": long_text, "Conclusão": "Conclusão limitada pela amostra."},
        resumo="A amostra sugere tendência.",
        abstract="The sample proves tendency.",
    )
    banca = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), banca_llm)
    erros, parecer = await banca.submeter_a_banca_sintetica(state)
    assert banca_llm.calls >= 2
    assert len(erros) == 1 and "Abstract" in erros[0]
    assert "Lote inicial sem ressalvas." in parecer and "Lote final revisado." in parecer


@pytest.mark.asyncio
async def test_banca_preserves_valid_batches_when_one_batch_fails(tmp_path):
    class Banca:
        api_key = "test"
        calls = 0

        async def generate(self, prompt, **kwargs):
            self.calls += 1
            if self.calls <= 3:
                return "resposta inválida fora do formato json"
            return json.dumps({
                "parecer": "Segundo lote analisado com sucesso.",
                "apontamentos": [{
                    "local": "Abstract",
                    "trecho": "proves",
                    "problema": "Certeza ampliada",
                    "correcao": "Usar suggests",
                    "severidade": "material",
                }],
            })

    long_text = "Parágrafo analítico suficientemente longo para dividir lotes. " * 220
    state = DocumentoAcademicoState(
        capitulos={"Introdução": long_text, "Conclusão": "Conclusão limitada."},
        resumo="A amostra sugere tendência.",
        abstract="The sample proves tendency.",
    )
    banca = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), Banca())
    erros, parecer = await banca.submeter_a_banca_sintetica(state)
    assert any("Abstract" in e for e in erros)
    assert any("pendente em parte do manuscrito" in e for e in erros)
    assert "Segundo lote analisado com sucesso." in parecer


@pytest.mark.asyncio
async def test_banca_retries_failed_batch_up_to_two_times_before_succeeding(tmp_path):
    class Banca:
        api_key = "test"
        attempts = 0

        async def generate(self, prompt, **kwargs):
            self.attempts += 1
            if self.attempts < 3:
                return "json quebrado"
            return json.dumps({"parecer": "Lote recuperado na terceira tentativa.", "apontamentos": []})

    llm = Banca()
    state = DocumentoAcademicoState(
        capitulos={"Introdução": "Texto único coerente."},
        resumo="Resumo.",
        abstract="Abstract.",
    )
    banca = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), llm)
    erros, parecer = await banca.submeter_a_banca_sintetica(state)
    assert llm.attempts == 3
    assert erros == []
    assert "Lote recuperado na terceira tentativa." in parecer


@pytest.mark.asyncio
async def test_banca_accepts_quote_with_minor_markdown_or_whitespace_diff(tmp_path):
    class Banca:
        api_key = "test"

        async def generate(self, prompt, **kwargs):
            return json.dumps({
                "parecer": "Revisado.",
                "apontamentos": [{
                    "local": "S1P1",
                    "trecho": "efeito labeling approach na prática",
                    "problema": "Afirmação genérica.",
                    "correcao": "Explicitar o mecanismo.",
                    "severidade": "material",
                }],
            })

    state = DocumentoAcademicoState(
        capitulos={"Introdução": "O efeito *labeling  approach* na prática exige cautela."},
        resumo="Resumo.",
        abstract="Abstract.",
    )
    banca = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), Banca())
    erros, _ = await banca.submeter_a_banca_sintetica(state)
    assert len(erros) == 1 and "S1P1" in erros[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("chave_correcao", ["correcao_especifica", "correcao específica", "correção"])
async def test_banca_accepts_correcao_variants_missing_parecer_and_reallocates_local(chave_correcao, tmp_path):
    class Banca:
        api_key = "test"

        async def generate(self, prompt, **kwargs):
            return json.dumps({
                "apontamentos": [{
                    "local": "S1P1",  # aponta errado para S1P1, mas trecho está em S1P2
                    "trecho": "A segunda premissa exige evidência.",
                    "problema": "Afirmação sem apoio empírico.",
                    chave_correcao: "Incluir dados ou referência normativa.",
                    "severidade": "material",
                }],
            })

    state = DocumentoAcademicoState(
        capitulos={"Método": "Primeira premissa válida.\n\nA segunda premissa exige evidência."},
        resumo="Resumo.",
        abstract="Abstract.",
    )
    banca = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), Banca())
    erros, parecer = await banca.submeter_a_banca_sintetica(state)
    assert len(erros) == 1
    assert erros[0].startswith("S1P2 —")
    assert "Incluir dados ou referência normativa." in erros[0]
    assert "1 apontamento(s)" in parecer


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"parecer": "ok", "apontamentos": "invalido"},
        {"parecer": "ok", "apontamentos": [{"local": "S1P1", "trecho": "...", "problema": "x", "correcao": "y"}]},
    ],
)
async def test_banca_rejects_invalid_apontamentos_or_punctuation_only_trecho(payload, tmp_path):
    class Banca:
        api_key = "test"

        async def generate(self, prompt, **kwargs):
            return json.dumps(payload)

    state = DocumentoAcademicoState(
        capitulos={"Método": "Texto válido do artigo."},
        resumo="Resumo.",
        abstract="Abstract.",
    )
    banca = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), Banca())
    erros, _ = await banca.submeter_a_banca_sintetica(state)
    assert len(erros) == 1
    assert "Revisão argumentativa e bilíngue pendente" in erros[0]









@pytest.mark.asyncio
@pytest.mark.parametrize("local, trecho", [
    ("S1P1", "A mera existência do recurso comprova a eficácia da proteção institucional."),
    ("S9P9", "A mera existência do recurso"),
])
async def test_banca_rejeita_negacao_removida_ou_local_ambiguo(local, trecho, tmp_path):
    class Banca:
        api_key = "fixture"

        async def generate(self, **kwargs):
            return json.dumps({"parecer": "Revisão", "apontamentos": [{
                "local": local, "trecho": trecho, "problema": "Suposta extrapolação",
                "correcao": "Limitar a conclusão",
            }]})

    state = DocumentoAcademicoState(capitulos={
        "Introdução": "A mera existência do recurso não comprova a eficácia da proteção institucional.",
        "Discussão": "A mera existência do recurso exige análise específica.",
    })
    banca = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), Banca())
    erros, _ = await banca.submeter_a_banca_sintetica(state)
    assert len(erros) == 1
    assert "Revisão argumentativa e bilíngue pendente" in erros[0]
    assert "Suposta extrapolação" not in erros[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("nivel", ["material", "editorial"])
async def test_banca_preserva_classificacao_de_dispositivo_com_matriz(nivel, tmp_path):
    frase = "Conforme o art. 7º, a medida decorre da insuficiência de recursos."

    class Banca:
        api_key = "fixture"

        async def generate(self, prompt, **kwargs):
            return json.dumps({"parecer": "Revisão", "apontamentos": [{
                "local": "S1P1", "trecho": frase, "problema": "A incidência requer análise mais aprofundada.",
                "correcao": "Distinguir efeitos da norma.", "severidade": nivel,
            }], "suporte_legal": {"S1P1": {"fonte": "L1", "trecho": "Art. 7º Regra de teste.",
                                          "sustentada": True, "justificativa": "Teste de classificação"}}})

    state = DocumentoAcademicoState(capitulos={"Introdução": frase},
                                    matriz_evidencias=[{"fonte": "L1", "trecho": "Art. 7º Regra de teste."}])
    banca = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), Banca())
    erros, relatorio = await banca.submeter_a_banca_sintetica(state)
    assert bool(erros) == (nivel == "material")
    assert ("[material]" in str(erros)) if erros else "Sugestões editoriais" in relatorio


@pytest.mark.asyncio
async def test_banca_orienta_nova_tentativa_sem_repetir_respostas_invalidas(tmp_path):
    dispositivo = "Art. 12-D. A autoridade apreciará o risco."
    frase = "O art. 12-D dispensa apreciação do risco."
    prompts = []

    class Banca:
        api_key = "fixture"

        async def generate(self, prompt, **kwargs):
            prompts.append(prompt)
            apoio = {"fonte": "L2", "trecho": "Texto externo inválido" if len(prompts) == 1 else dispositivo,
                     "sustentada": False, "justificativa": "A apreciação é exigida."}
            erro = {"local": "S1P1", "trecho": "Outra frase inventada" if len(prompts) == 2 else frase,
                    "problema": "Contradição com o texto legal.", "correcao": "Explicar a exigência."}
            return json.dumps({"apontamentos": [erro], "suporte_legal": {"S1P1": apoio}})

    state = DocumentoAcademicoState(capitulos={"Análise": frase},
                                    matriz_evidencias=[{"fonte": "L2", "trecho": dispositivo}])
    banca = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), Banca())
    erros, _ = await banca.submeter_a_banca_sintetica(state)
    assert len(prompts) == 3
    assert "Resposta anterior" not in prompts[0]
    assert "Resposta anterior sem vínculo literal em S1P1" in prompts[1]
    assert "Resposta anterior sem passagem inequívoca" in prompts[2]
    assert all("Texto externo inválido" not in p and "Outra frase inventada" not in p for p in prompts)
    assert len(erros) == 2 and erros[0].startswith("JUR-01 S1P1") and "[material]" in erros[1]


@pytest.mark.asyncio
@pytest.mark.parametrize("modo", ["negado", "omitido", "inventado", "fonte_errada", "confirmado"])
async def test_banca_valida_suporte_de_artigo_mesmo_sem_apontamento(modo, tmp_path):
    dispositivo = "Art. 12-D. O exame depende do risco atual."

    class Banca:
        api_key = "fixture"

        async def generate(self, prompt, **kwargs):
            assert "suporte_legal" in prompt
            assert "Solução sugerida pelo redator" not in prompt
            item = {"fonte": "L9" if modo == "fonte_errada" else "L2",
                    "trecho": "Art. 12-D. A imposição é automática." if modo == "inventado" else dispositivo,
                    "sustentada": modo != "negado", "justificativa": "Conferência simulada."}
            return json.dumps({"parecer": "Teste", "apontamentos": [],
                               "suporte_legal": {} if modo == "omitido" else {"S1P1": item}})

    state = DocumentoAcademicoState(capitulos={"Análise": "O art. 12-D exige exame do risco atual."},
                                    matriz_evidencias=[{"fonte": "L2", "trecho": dispositivo,
                                                        "aplicacao": "Solução sugerida pelo redator"}])
    banca = DefenseValidatorAgent(object(), RagStore(storage_dir=tmp_path), Banca())
    erros, _ = await banca.submeter_a_banca_sintetica(state)
    if modo == "confirmado":
        assert not erros
    elif modo == "negado":
        assert erros[0].startswith("JUR-01 S1P1") and dispositivo in erros[0]
    else:
        assert "pendente" in erros[0]
