"""Verificações determinísticas sobre o manuscrito e suas evidências locais."""
import hashlib
import re
from decimal import Decimal
from difflib import SequenceMatcher

from src.schemas import DocumentoAcademicoState


def indica_contradicao(texto: str) -> bool:
    """Distingue a inconsistência lógica do princípio do contraditório."""
    return bool(re.search(r"\b(?:contradi(?:ç[ãa]o|ções|cao|coes|z\w*|t[óo]rias?)|contradiction[s]?)\b",
                          texto, re.IGNORECASE))


def manuscrito(state: DocumentoAcademicoState) -> str:
    return "\n".join([state.resumo, state.abstract, *state.capitulos.values(), state.conclusao])


_CLAIM = re.compile(
    r"\b(?:jurimetria descritiva|descriptive jurimetrics|jurimetría descriptiva|"
    r"dados empíricos coletados|we (?:collected|analysed|analyzed) \d+|"
    r"(?:analisamos|analisaram-se|foram (?:analisad[oa]s|coletad[oa]s)) \d+ "
    r"(?:acórdãos|decisões|processos)|assimetria[s]? decisória[s]?)\b", re.IGNORECASE
)


def alega_coleta(texto: str) -> bool:
    for match in _CLAIM.finditer(texto):
        prefixo = texto[max(0, match.start() - 55):match.start()]
        if not re.search(r"\b(?:sem|não|no|sin|without|not|ausência de)\b[^.;:!?\n]{0,40}$", prefixo, re.IGNORECASE):
            return True
    return False


def erros_metodo(state: DocumentoAcademicoState) -> list[str]:
    metodo = state.metodo_executado
    if metodo == "pendente" or state.metodo_solicitado not in ("automatico", metodo):
        return ["MET-01 Método solicitado sem dados suficientes para execução."]
    if not state.desenho_metodologico.strip():
        return ["MET-01 Desenho metodológico ausente."]
    if metodo == "documental":
        fontes = state.dados_jurimetria.get("fontes_documentais")
        if not isinstance(fontes, list) or not any(isinstance(f, str) and f.strip() for f in fontes):
            return ["MET-01 Nenhuma fonte documental identificada."]
        if alega_coleta(state.desenho_metodologico):
            return ["MET-01 O método documental atribui coleta própria sem amostra."]
    else:
        amostra = state.amostra_judicial
        try:
            if (not amostra or amostra.consulta != state.tema.strip()
                    or amostra.tribunal.upper() != state.dados_jurimetria.get("tribunal")
                    or amostra.calcular() != state.dados_jurimetria.get("resultado")):
                return ["MET-01 Amostra incompatível com a consulta ou cálculo divergente."]
        except ValueError:
            return ["MET-01 Amostra inválida. Conferir registros, exclusões e cálculo."]
    return []


def erros_dados(state: DocumentoAcademicoState) -> list[str]:
    """Vincula percentuais ao indicador no contexto local, nunca ao texto agregado."""
    evidencias = []
    if state.metodo_executado == "jurimetria":
        pendencias = erros_metodo(state)
        if pendencias:
            return pendencias
        resultado = state.amostra_judicial.calcular()
        evidencias.append((state.amostra_judicial.indicador, Decimal(str(resultado["percentual"]))))
    for dado in state.dados_empiricos_oficiais:
        if (dado.documento_conferido and dado.url and dado.indicador.strip()
                and dado.valor in dado.trecho_literal and dado.indicador.casefold() in dado.trecho_literal.casefold()):
            valor = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*%", dado.valor)
            if valor:
                evidencias.append((dado.indicador, Decimal(valor[1].replace(",", "."))))
    erros = []
    for secao, texto in [("Resumo", state.resumo), ("Abstract", state.abstract),
                         *state.capitulos.items(), ("Conclusão", state.conclusao)]:
        if state.metodo_executado == "documental" and alega_coleta(texto):
            erros.append(f"MET-01 {secao}: alegação empírica incompatível com o recorte documental.")
        if state.metodo_executado == "jurimetria" and state.amostra_judicial and evidencias:
            esperado = state.dados_jurimetria.get("resultado") or {}
            for n in re.findall(r"\b(?:[Nn]\s*=\s*|amostra de |analisamos )(\d+)\b", texto, re.IGNORECASE):
                if n.lstrip("0") != str(esperado.get("n")):
                    erros.append(f"DAD-01 {secao}: tamanho da amostra divergente do corpus.")
            for positivos, total in re.findall(r"\b(\d+) de (\d+) (?:decisões|acórdãos|registros)\b", texto, re.IGNORECASE):
                if (positivos, total) != (str(esperado.get("positivos")), str(esperado.get("n"))):
                    erros.append(f"DAD-01 {secao}: fração incompatível com os registros.")
        for frase in re.split(r"[\n;!?]|\.(?=\s)", texto):
            for match in re.finditer(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*%", frase):
                valor = Decimal(match[1].replace(",", "."))
                contexto = frase[max(0, match.start()-100):match.end()+100].casefold()
                if not any(valor == pct and re.search(r"(?<!\w)" + re.escape(ind.casefold()) + r"(?!\w)", contexto)
                           for ind, pct in evidencias):
                    erros.append(f"DAD-01 {secao}: {match[0]} sem indicador e fonte conferidos.")
    return list(dict.fromkeys(erros))


def erros_estrutura(state: DocumentoAcademicoState) -> list[str]:
    titulos = []
    paragrafos = set()
    erros = []
    for nome, capitulo in state.capitulos.items():
        subtitulos = re.findall(r"(?m)^#{2,6}[ \t]+(.+)$", capitulo)
        if subtitulos and subtitulos[0].strip() == nome and capitulo.lstrip().startswith("#"):
            subtitulos = subtitulos[1:]
        for titulo in [nome, *subtitulos]:
            chave = re.sub(r"^[\d.\s]+", "", titulo.casefold()).strip()[:200]
            if len(chave) > 12 and any(SequenceMatcher(None, chave, t).ratio() >= .94 for t in titulos):
                erros.append(f"ARG-01 Subtítulo repetido: {titulo}")
            titulos.append(chave)
        for trecho in re.split(r"\n\s*\n", capitulo):
            chave = " ".join(trecho.casefold().split())
            if len(chave) >= 180 and not chave.startswith((">", "#")):
                if chave in paragrafos:
                    erros.append(f"ARG-01 {nome}: parágrafo repetido «{trecho[:65]}…».")
                paragrafos.add(chave)
    return list(dict.fromkeys(erros))


def paragrafos_longos(state: DocumentoAcademicoState, max_palavras: int = 140) -> list[str]:
    """Detecta parágrafos de prosa que ultrapassam o limite recomendado de palavras."""
    alertas = []
    for nome, capitulo in state.capitulos.items():
        for idx, trecho in enumerate(re.split(r"\n\s*\n", capitulo), 1):
            limpo = trecho.strip()
            if not limpo or limpo.startswith(("#", ">")):
                continue
            qtd = len(limpo.split())
            if qtd > max_palavras:
                alertas.append(f"ARG-01 {nome} (parágrafo {idx}): {qtd} palavras (máximo recomendado: {max_palavras}).")
    return alertas


_NOME = r"[A-ZÀ-ÖØ-Þ][^\W\d_]+(?:[-’'][^\W\d_]+)*(?: (?i:Filho|Neto|J[úu]nior))?"
_GRUPO = rf"{_NOME}(?:(?:\s+(?:e|and|y|&)\s+|[,;]\s*){_NOME}){{0,5}}(?: et al\.?)?"
_ANO = r"(?:19|20)\d{2}[a-z]?(?:,\s*p{1,2}\.\s*\d+(?:[-–]\d+)?)?"
_CHAMADA = re.compile(rf"\b{_GRUPO}\s*\(\s*{_ANO}\s*\)|(?<=[(;])\s*{_GRUPO},\s*{_ANO}(?=\s*[;)])")


def erros_autor_ano(state: DocumentoAcademicoState) -> list[str]:
    from src.export_renderers.markdown_utils import padrao_citacao_autor_ano
    from src.schemas import ArtigoCientificoPesquisadoSchema

    fontes = [a for a in (state.referencias_registradas or state.artigos_pesquisados_web) if a.verificada]
    for ev in (*state.evidencias_livro, *state.evidencias_acervo_geral):
        ano = re.search(r"\b(?:19|20)\d{2}\b", ev.edition)
        if ev.pertinente and ano:
            fontes.append(ArtigoCientificoPesquisadoSchema(
                titulo=ev.title, autores=ev.author, ano=ano[0], periodico_ou_repositorio="Acervo"))
    obras = [(padrao_citacao_autor_ano(a), (a.doi_ou_url or a.titulo).casefold()) for a in fontes]
    erros = []
    texto_citado = manuscrito(state)
    for obra in fontes:
        # "Ana Silva e Joana Lima (2025)" não é uma chamada isolada de Lima.
        autores = [parte.strip().partition(",") for parte in obra.autores.split(";")]
        if len(autores) == 2 and obra.ano and all(a[0] and a[2].strip() for a in autores):
            nomes = [re.escape(f"{a[2].strip()} {a[0]}") for a in autores]
            padrao = rf"\b{nomes[0]}\s+(e|and|y|&)\s+{nomes[1]}(?=\s*\(\s*{re.escape(obra.ano)}\b)"
            texto_citado = re.sub(padrao, lambda m, a=autores: f"{a[0][0]} e {a[1][0]}", texto_citado, flags=re.IGNORECASE)
    for chamada in dict.fromkeys(m[0].strip() for m in _CHAMADA.finditer(texto_citado)):
        if chamada.split()[0].rstrip(",").upper() in {"STJ", "STF", "BRASIL"}:
            continue
        texto = chamada if "(" in chamada else f"({chamada})"
        ids = {chave for padrao, chave in obras if padrao and re.fullmatch(padrao, texto, re.IGNORECASE)}
        if len(ids) != 1:
            motivo = "ambígua" if ids else "sem referência correspondente"
            erros.append(f"FON-01 Citação {texto} {motivo}. Conferir a obra, autoria e ano.")
    return erros


def versao_cientifica(state: DocumentoAcademicoState) -> str:
    """Vincula a aprovação ao conteúdo e ao corpus, sem incluir o histórico de execução."""
    # Campos novos vazios não devem invalidar versões anteriores à revisão seccional.
    opcionais = ("plano_contribuicao", "matriz_evidencias", "revisoes_secoes", "erro_contribuicao", "diagnostico_redacao")
    payload = state.model_dump_json(exclude={
        *(campo for campo in opcionais if not getattr(state, campo)),
        "versao_avaliada", "historico_pareceres", "orientacao_revisao", "pareceres_gates",
        "gate_atual", "status_geral", "refatoracao_pendente", "ciclos_refinamento", "figuras",
    })
    return hashlib.sha256(payload.encode()).hexdigest()
