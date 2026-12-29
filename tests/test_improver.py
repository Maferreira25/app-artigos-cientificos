from pathlib import Path

import pytest

from src.importer import AcademicPaperImporter
from src.improver import AcademicPaperImprover
from src.llm import LlmClient
from src.mcp_client import JurisprudenciaMcpClient
from src.schemas import DocumentoAcademicoState


def test_importer_parser_markdown():
    importer = AcademicPaperImporter()
    texto = (
        "# A Modulação de Efeitos no Direito Tributário\n\n"
        "Tema Central: Confiança Legítima e Precedentes\n\n"
        "Problema de pesquisa: Em que medida o overruling tributário sem modulação fere a segurança jurídica?\n\n"
        "Hipótese central: A proteção da confiança exige critérios objetivos vinculantes para a eficácia temporal das decisões.\n\n"
        "## 1. Introdução\n"
        "O presente artigo discute a segurança jurídica nas viragens jurisprudenciais.\n\n"
        "## 2. Marco Teórico\n"
        "A teoria dos precedentes de Neil MacCormick e Ronald Dworkin..."
    )
    
    state = importer.parsear_para_estado(texto)
    assert state.titulo == "A Modulação de Efeitos no Direito Tributário"
    assert "Confiança Legítima" in state.tema
    assert "overruling tributário" in state.problema_pesquisa
    assert "proteção da confiança" in state.hipotese
    assert "1. Introdução" in state.capitulos
    assert "2. Marco Teórico" in state.capitulos

@pytest.mark.asyncio
async def test_improver_fluxo_completo(tmp_path):
    # Criar um arquivo markdown de artigo inicial com texto curto que exige intervenção
    artigo_teste = tmp_path / "paper_teste_doutorado.md"
    artigo_teste.write_text(
        "# O Princípio da Confiança Legítima\n\n"
        "Tema: Confiança Legítima e Modulação de Efeitos\n\n"
        "## 1. Introdução\n"
        "Este artigo aborda o princípio da confiança legítima no direito brasileiro com foco na jurisprudência das cortes superiores.\n\n"
        "## 2. Desenvolvimento Dialético\n"
        "A doutrina diverge sobre os efeitos do overruling e a incidência do art. 927 do CPC.",
        encoding="utf-8"
    )

    from src.rag_store import RagStore
    improver = AcademicPaperImprover(
        llm_client=LlmClient(api_key=""), # modo offline determinístico
        mcp_client=JurisprudenciaMcpClient(mcp_url="http://mock-mcp:8787"),
        rag_store=RagStore(storage_dir=tmp_path / "corpus"),
        threshold=85.0
    )

    state, relatorio = await improver.aprimorar_paper(caminho_arquivo=artigo_teste)

    assert state.status_geral == "EXIGE_AJUSTES"
    assert "diagnostico_inicial" in relatorio
    assert "resultado_final" in relatorio
    assert relatorio["resultado_final"]["homologado"] is False
    assert "Nenhum processo identificado" in Path(relatorio["dossie_path"]).read_text(encoding="utf-8")
    assert Path(relatorio["artigo_md_path"]).exists()


@pytest.mark.asyncio
async def test_improver_warns_case_citations_without_blocking_and_rewrites_banca_critiques(tmp_path):
    import json

    from src.rag_store import RagStore

    artigo = tmp_path / "artigo_banca.md"
    artigo.write_text(
        "# Confiança Legítima e Precedentes\n\n"
        "Tema: Confiança Legítima e Modulação de Efeitos\n\n"
        "Problema de pesquisa: Em que medida a ausência de critérios objetivos na modulação de efeitos fere a segurança jurídica?\n\n"
        "Hipótese central: A proteção da confiança legítima exige parâmetros dogmáticos vinculantes para a eficácia temporal dos precedentes.\n\n"
        "## 1. Introdução\n"
        + ("A segurança jurídica orienta a estabilidade das decisões judiciais e a proteção da confiança dos jurisdicionados. " * 4)
        + "\n\n## 2. Desenvolvimento\n"
        + ("O controle de precedentes exige critérios objetivos de distinção e superação, conforme discutido no REsp 1.999.999/SP. " * 4),
        encoding="utf-8",
    )

    class FakeMcp:
        async def buscar_teses_vinculantes(self, tema: str) -> str:
            return "STJ - REsp 1.111.111/DF - Tese vinculante sobre segurança jurídica."

        async def analisar_tese_juridica(self, tese: str, tribunal: str = "STJ") -> str:
            return "Sem vulnerabilidades adicionais."

    class FakeLlm:
        api_key = "test"
        banca_calls = 0
        corrigiu_s1 = False

        async def generate(self, prompt: str, **kwargs) -> str:
            if "apontamentos (lista)" in prompt:
                self.banca_calls += 1
                if self.banca_calls == 2 and not self.corrigiu_s1:
                    return json.dumps({
                        "parecer": "Revisar introdução.",
                        "apontamentos": [{
                            "local": "S1P1",
                            "trecho": "A análise dogmática",
                            "problema": "Afirmação genérica.",
                            "correcao": "Delimitar critérios dogmáticos.",
                            "severidade": "material",
                        }],
                    })
                return json.dumps({"parecer": "Aprovado após revisão.", "apontamentos": []})
            if "Reescreva a seção abaixo sanando estritamente os apontamentos" in prompt:
                self.corrigiu_s1 = True
                return "A segurança jurídica exige critérios dogmáticos explícitos de vinculação aos precedentes e proteção da confiança legítima. " * 4
            if "escreva dois resumos acadêmicos equivalentes" in prompt:
                return json.dumps({
                    "resumo": " ".join(["Este estudo analisa a confiança legítima e os precedentes no direito brasileiro com método dedutivo."] * 10),
                    "abstract": " ".join(["This study analyzes legitimate expectations and binding precedents in Brazilian law using deductive method."] * 10),
                })
            if "2. Desenvolvimento" in prompt:
                return "O controle de precedentes exige critérios objetivos de distinção e superação, conforme discutido no REsp 1.999.999/SP. " * 4
            return "A análise dogmática examina a estabilidade decisória, o distinguishing e o overruling com base nas fontes disponíveis. " * 5

    llm = FakeLlm()
    improver = AcademicPaperImprover(
        llm_client=llm,
        mcp_client=FakeMcp(),
        rag_store=RagStore(storage_dir=tmp_path / "corpus"),
        threshold=85.0,
    )
    state, relatorio = await improver.aprimorar_paper(artigo, gerar_pdf=False, gerar_docx=False)
    assert llm.corrigiu_s1 is True
    assert state.pareceres_gates["GATE_5_CITACOES_BANCA"].autorizacao_avanco is True
    assert relatorio["resultado_final"]["apontamentos_banca_finais"] == 0
    assert relatorio["avisos_citacoes_humano"]
    assert "Avisos para Conferência Humana" in Path(relatorio["dossie_path"]).read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_improver_blocks_invented_percentages_during_refactoring(tmp_path):
    import json

    from src.rag_store import RagStore

    artigo = tmp_path / "sem_percentuais.md"
    artigo.write_text(
        "# Proteção Processual\n\n"
        "## 1. Introdução\n"
        "A proteção jurídica exige critérios interpretativos coerentes com a Constituição Federal e o processo civil.\n",
        encoding="utf-8",
    )

    class FakeMcp:
        async def buscar_teses_vinculantes(self, tema: str) -> str:
            return ""

        async def analisar_tese_juridica(self, tese: str, tribunal: str = "STJ") -> str:
            return ""

    class FakeLlm:
        api_key = "test"

        async def generate(self, prompt: str, **kwargs) -> str:
            if "apontamentos (lista)" in prompt:
                return json.dumps({"parecer": "OK.", "apontamentos": []})
            if "escreva dois resumos" in prompt:
                return json.dumps({
                    "resumo": " ".join(["Estudo documental sobre proteção processual e critérios interpretativos."] * 15),
                    "abstract": " ".join(["Documentary study on procedural protection and interpretive criteria."] * 15),
                })
            return "Pesquisa fictícia indica que 78% dos casos apresentaram falhas graves na instrução processual. " * 4

    state, _ = await AcademicPaperImprover(
        llm_client=FakeLlm(),
        mcp_client=FakeMcp(),
        rag_store=RagStore(storage_dir=tmp_path / "corpus"),
    ).aprimorar_paper(artigo, gerar_pdf=False, gerar_docx=False)
    assert "78%" not in state.capitulos["1. Introdução"]


def test_improver_classifica_dados_externos_sem_bloquear_coerencia():
    erros = [
        "Citação 'REsp 1.234.567/SP' pendente de conferência de tribunal, classe e número.",
        "S22P3 — «Trecho»: Falta de dados empíricos comparativos. Inserir dados estatísticos comparativos.",
        "Resumo — «Trecho»: Divergência bilíngue com o abstract.",
    ]
    cit, ext, crit = AcademicPaperImprover._classificar_pendencias_banca(erros)
    assert len(cit) == 1
    assert len(ext) == 1 and "S22P3" in ext[0]
    assert len(crit) == 1 and "Divergência bilíngue" in crit[0]


@pytest.mark.asyncio
async def test_improver_refines_hypothesis_and_enforces_critical_citation_analysis(tmp_path):
    from src.rag_store import RagStore

    class FakeLlm:
        api_key = "test"
        prompts = []

        async def generate(self, prompt: str, **kwargs) -> str:
            self.prompts.append(prompt)
            if "Reescreva e aprofunde a hipótese de pesquisa" in prompt:
                return "A ausência de critérios objetivos de motivação exauriente (art. 489, § 1º, CPC) e de contraditório diferido gera dispersão decisória verificável."
            return "A análise crítica da jurisprudência evidencia que a ratio decidendi exige motivação concreta e limites proporcionais. " * 3

    llm = FakeLlm()
    improver = AcademicPaperImprover(
        llm_client=llm,
        rag_store=RagStore(storage_dir=tmp_path / "corpus"),
    )
    state = DocumentoAcademicoState(
        problema_pesquisa="Como evitar dispersão decisória nas medidas protetivas?",
        hipotese="Faltam parâmetros dogmáticos estritos na aplicação das medidas.",
        capitulos={"1. Introdução": "Texto introdutório suficientemente longo para revisão pela banca examinadora. " * 3},
    )
    criticas = [
        "S1P1 — «Texto introdutório»: Hipótese vaga por não delimitar parâmetros dogmáticos.",
    ]
    alterou = await improver._corrigir_apontamentos_banca(state, criticas, lambda *a: None)
    assert alterou is True
    assert "art. 489, § 1º, CPC" in state.hipotese
    assert any("analise criticamente cada citação" in p and "art. 489, § 1º, CPC" in p for p in llm.prompts)


def test_improver_resumo_context_includes_all_sections_and_full_conclusion():
    capitulos = {f"Seção {i}": ("Texto analítico intermediário. " * 40) for i in range(1, 15)}
    capitulos["CONSIDERAÇÕES FINAIS"] = "Conclusão final integral com ressalva empírica específica."
    capitulos["REFERÊNCIAS"] = "SILVA, 2024."
    ctx = AcademicPaperImprover._montar_contexto_resumos(capitulos)
    assert "Seção 14" in ctx
    assert "Conclusão final integral com ressalva empírica específica." in ctx
    assert "SILVA, 2024." not in ctx


def test_defense_model_uses_distinct_family_from_writer():
    from src.config import PipelineConfig
    cfg = PipelineConfig()
    assert cfg.model_defense.split("/")[0] != cfg.model_writer.split("/")[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("pandoc", [True, False])
async def test_artigo_word_separa_resumos_corpo_e_bibliografia_e_valida_doi(tmp_path, pandoc):
    import httpx

    from src.rag_store import RagStore
    from src.schemas import TipoDocumentoEnum
    from src.scientific_integrity import erros_autor_ano, erros_dados, erros_estrutura

    chamadas = []

    def crossref(request):
        chamadas.append(request)
        return httpx.Response(200, json={"message": {
            "DOI": "10.1234/ABC.1", "title": ["Estudo de medidas"], "container-title": ["Revista"],
            "published": {"date-parts": [[2024]]},
            "author": [{"given": "Ana", "family": "Silva"}, {"given": "Iara", "family": "Lima"}]}})

    def titulo(t):
        return f"**{t}**" if pandoc else t

    texto = "\n\n".join([
        titulo("Pesquisa jurídica"), "Pessoa da capa", titulo("Resumo"),
        "Adotamos jurimetria descritiva.", "Palavras-chave: Processo.", titulo("Abstract: Legal research"),
        "We use descriptive jurimetrics.", "Keywords: Law.", titulo("1. Introdução"),
        "A abordagem metodológica é qualitativa.", titulo("2. Desenvolvimento"),
        titulo("2.1 Resultados"), "Ana Silva e Iara Lima (2024) discutem o tema.",
        "Silva e Lima (2024) e Outra (2023) apresentam conclusões.",
        titulo("Referências"), r"Silva, Ana; Lima, Iara. Estudo de medidas. 2024. \<https://doi.org/10.1234/ABC.1\>.",
        "Estudo de medidas. 2024. DOI: 10.1234/abc.1.", "[^1]: 10.2345/nota",
    ])
    app = AcademicPaperImprover(llm_client=LlmClient(api_key=""), rag_store=RagStore(storage_dir=tmp_path))
    app.mcp_hub.academic.transport = httpx.MockTransport(crossref)
    state = await app._preparar_manuscrito(texto, None, TipoDocumentoEnum.ARTIGO_CIENTIFICO)
    assert state.titulo == "Pesquisa jurídica"
    assert list(state.capitulos) == ["1. Introdução", "2. Desenvolvimento"]
    assert "### 2.1 Resultados" in state.capitulos["2. Desenvolvimento"]
    assert "Pessoa da capa" not in str(state.capitulos) and "10.1234" not in str(state.capitulos)
    assert state.resumo == "Adotamos jurimetria descritiva." and state.abstract == "We use descriptive jurimetrics."
    assert state.metodo_executado == "documental" and len(erros_dados(state)) == 2
    assert not erros_estrutura(state)
    assert len(chamadas) == 1 and str(chamadas[0].url) == "https://api.crossref.org/works/10.1234/abc.1"
    assert "authorization" not in chamadas[0].headers
    assert len(state.referencias_registradas) == 1 and not state.referencias_registradas[0].trecho_evidencia
    erros = erros_autor_ano(state)
    assert len(erros) == 1 and "Outra" in erros[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("falha", ["rede", "doi", "titulo", "ano", "autores", "incompleto"])
async def test_bibliografia_nao_confirma_metadados_ausentes_ou_alheios(tmp_path, falha):
    import httpx

    from src.rag_store import RagStore
    from src.schemas import TipoDocumentoEnum
    from src.scientific_integrity import erros_autor_ano

    def resposta(request):
        if falha == "rede":
            raise httpx.ReadTimeout("indisponível")
        msg = {"DOI": "10.1234/outro" if falha == "doi" else "10.1234/teste",
               "title": ["Outro" if falha == "titulo" else "Estudo"], "container-title": ["Revista"],
               "published": {"date-parts": [[2023 if falha == "ano" else 2024]]},
               "author": [] if falha == "autores" else [{"family": "Silva"}]}
        return httpx.Response(200, json={"message": None if falha == "incompleto" else msg})

    app = AcademicPaperImprover(llm_client=LlmClient(api_key=""), rag_store=RagStore(storage_dir=tmp_path))
    app.mcp_hub.academic.transport = httpx.MockTransport(resposta)
    raw = "# Teste\n## Introdução\nSilva (2024) afirma algo.\n## Referências\nSilva. Estudo. 2024. 10.1234/teste"
    state = await app._preparar_manuscrito(raw, None, TipoDocumentoEnum.ARTIGO_CIENTIFICO)
    assert not state.referencias_registradas and "FON-01" in state.web_pesquisa_pendencia
    assert erros_autor_ano(state)


def test_contraditorio_nao_transforma_pedido_de_dados_em_contradicao():
    opcional = "Solicitar dados externos e exemplos concretos de contraditório."
    grave = "Contradição entre os dados estatísticos e a conclusão."
    protegido = "Faltam dados empíricos para afirmar este resultado. [material]"
    _, avisos, bloqueios = AcademicPaperImprover._classificar_pendencias_banca([opcional, grave, protegido])
    assert avisos == [opcional] and bloqueios == [grave, protegido]


@pytest.mark.asyncio
async def test_conferencia_normativa_da_importacao_envia_so_identificadores_e_preserva_pendencia(tmp_path, monkeypatch):
    from src.planalto_client import PlanaltoLegislationClient
    from src.rag_store import RagStore
    from src.schemas import TipoDocumentoEnum

    consultas = []

    async def indisponivel(self, consulta):
        consultas.append(consulta)
        raise TimeoutError

    monkeypatch.setattr(PlanaltoLegislationClient, "resolver_normas_citadas", indisponivel)
    app = AcademicPaperImprover(llm_client=LlmClient(api_key=""), rag_store=RagStore(storage_dir=tmp_path))
    raw = "# Estudo\n## Análise\nTexto reservado. Lei nº 14.550/2023 e Lei 14.550/2023."
    state = await app._preparar_manuscrito(raw, None, TipoDocumentoEnum.ARTIGO_CIENTIFICO)
    assert consultas == ["Lei 14.550/2023"]
    assert not state.normas_planalto and state.web_pesquisa_pendencia.startswith("JUR-01")






