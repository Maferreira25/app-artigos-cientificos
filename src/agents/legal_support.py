"""Vínculos entre passagens do manuscrito e recortes legislativos da matriz."""
import re

from src.planalto_client import PlanaltoLegislationClient
from src.schemas import DocumentoAcademicoState

_ARTIGO = re.compile(r"\bart(?:igo|icle)?\.?\s*(\d+)(?:º)?(?:\s*[-–]\s*([a-z])\b)?", re.IGNORECASE)
_DIVISAO = re.compile(
    r"(?:(?<=[.;:)\]])\s+|\n+)(?=(?:Art\.\s*\d|§\s*\d|Parágrafo único\b|[IVXLCDM]+\s*[–-]))",
    re.IGNORECASE,
)


def _numero(match):
    return match[1] + ("-" + match[2].upper() if match[2] else "")


def _origens(state):
    # A ordem da matriz é argumentativa. Só a ordem na norma permite associar
    # um recorte iniciado por § ou inciso ao artigo que o antecedeu.
    origens = {}
    for norma in state.normas_planalto:
        artigo = ""
        for texto in norma.artigos_chave:
            texto = texto.strip()[:1200]  # Mesmo limite de contribution.catalogo.
            inicio = _ARTIGO.match(texto.lstrip("“\"'"))
            if inicio:
                artigo = _numero(inicio)
            elif not re.match(r"(?:§|Parágrafo único\b|[IVXLCDM]+\s*[–-])", texto, re.IGNORECASE):
                artigo = ""
            chave = (norma.numero, texto)
            if chave in origens and origens[chave] != artigo:
                origens[chave] = None
            else:
                origens[chave] = artigo
    return origens


def numerar(state: DocumentoAcademicoState, evidencias: list[dict]) -> tuple[dict, dict]:
    """Numera a cópia destinada à banca, preservando a matriz e seus IDs originais."""
    if not any(item["fonte"].startswith("L") for item in evidencias):
        return {}, {}
    origens = _origens(state)
    textos, por_artigo = {}, {}
    for item in evidencias:
        fonte = item["fonte"]
        if not fonte.startswith("L"):
            continue
        texto = item["trecho"].strip()
        if not re.fullmatch(r"L[1-9]\d*", fonte) or fonte in textos or not texto:
            raise ValueError("Identificador duplicado, inválido ou sem recorte")
        referencia = item["referencia"]
        artigo = ""
        if state.normas_planalto:
            numero = referencia.split(" — ", 1)[0].removeprefix("Lei ")
            if (numero, texto) not in origens:
                raise ValueError("Recorte ausente na norma consultada")
            artigo = origens[numero, texto]
            if artigo is None:
                raise ValueError("Recorte legislativo ambíguo")
        textos[fonte] = texto
        segmentos = {}
        for i, parte in enumerate(_DIVISAO.split(texto), 1):
            inicio = _ARTIGO.match(parte.lstrip("“\"'"))
            if inicio:
                artigo = _numero(inicio)
            chave = f"{fonte}.{i}"
            segmentos[chave] = parte
            if artigo:
                por_artigo.setdefault(artigo, {})[chave] = parte
        item["trecho"] = segmentos
    return textos, por_artigo


_PARAGRAFOS = r"§{1,2}\s*\d+º?(?:(?:\s*,\s*|\s+e\s+)\d+º?)*"
_ANTES = re.compile(rf"({_PARAGRAFOS})\s+do\s+$", re.IGNORECASE)
_DEPOIS = re.compile(
    rf"\s*,\s*(?:(?:inciso\s+)?([IVXLCDM]+)\b(?:\s+e\s+|\s*,\s*)?)?({_PARAGRAFOS})?"
)


def leis_citadas(texto: str) -> list[str]:
    return [f"{num}/{ano}" for num, ano in PlanaltoLegislationClient.extrair_leis_mencionadas(texto)]


def indexar_leis(evidencias: list[dict]) -> dict[str, dict[str, str]]:
    """Relaciona cada segmento à norma de origem e à sua anotação de alteração expressa."""
    indice = {}
    for item in evidencias:
        if not item["fonte"].startswith("L"):
            continue
        origem = leis_citadas(item["referencia"].split(" — ", 1)[0])
        for chave, trecho in item["trecho"].items():
            alteradoras = []
            for nota in re.findall(r"\((?:Incluíd[oa]|Redação dada|Revogad[oa]) pela Lei [^)]*\)", trecho, re.IGNORECASE):
                alteradoras.extend(leis_citadas(nota))
            for lei in origem + alteradoras:
                indice.setdefault(f"Lei-{lei}", {})[chave] = trecho
    return indice


_NUMERO = r"\d+º?(?:\s*[-–]\s*[a-z]\b)?"
_LISTA = re.compile(
    rf"\b(?:arts\.?|artigos|articles)\s+({_NUMERO}(?:(?:,\s*|\s+(?:e|and)\s+){_NUMERO})+)"
    r"(\s+da\s+Lei\s+(?:n[º°.]*\s*)?\d{1,2}\.?\d{3}\s*(?:/|,\s*de\s*)\s*\d{4})?", re.IGNORECASE,
)


def _expandir_lista(match):
    diploma = match[2] or ""
    return "; ".join(f"art. {n}{diploma}" for n in re.findall(_NUMERO, match[1], re.IGNORECASE))


def opcoes(texto: str, por_artigo: dict) -> dict[str, list[str]]:
    texto = _LISTA.sub(_expandir_lista, texto)
    texto = re.sub(rf"\bArticle\s+({_NUMERO})\s*\((\d+)\)", r"Article \1, § \2", texto, flags=re.IGNORECASE)
    grupos = {}
    for m in _ARTIGO.finditer(texto):
        numero = _numero(m)
        # Se a citação identifica o diploma, não aceitar o art. homônimo de outra lei.
        depois = _DEPOIS.match(texto, m.end())
        complemento = texto[depois.end() if depois else m.end():]
        lei = None
        if re.match(r"\s+da\s+Lei\s+(?:n[º°.]*\s*)?\d", complemento, re.IGNORECASE):
            citadas = leis_citadas(complemento)
            if citadas:
                lei = por_artigo.get(f"Lei-{citadas[0]}", {})
        segmentos = por_artigo.get(numero, {})
        if lei is not None:
            segmentos = {k: v for k, v in segmentos.items() if k in lei}
        antes = _ANTES.search(texto[:m.start()])
        partes = {}
        if depois and depois[1]:
            inciso = depois[1]
            partes[inciso] = rf"{inciso}\s*[–-]"
        for lista in (antes and antes[1], depois and depois[2]):
            for paragrafo in re.findall(r"\d+", lista or ""):
                partes[f"§{paragrafo}"] = rf"§\s*{paragrafo}(?!\d)"
        for rotulo, padrao in (partes or {"": ""}).items():
            nome = f"{numero} {rotulo}".strip()
            permitidos = [k for k, parte in segmentos.items() if re.match(padrao, parte)]
            if nome in grupos:
                # Uma segunda menção sem diploma não pode ampliar o recorte já delimitado.
                comuns = [k for k in grupos[nome] if k in permitidos]
                if lei is not None and not comuns:
                    nome += f" Lei-{citadas[0]}"
                else:
                    permitidos = comuns
            grupos[nome] = permitidos
    # Uma lei citada sem artigo também exige um trecho da própria norma.
    for lei in leis_citadas(texto):
        chave = f"Lei-{lei}"
        if chave in por_artigo:
            permitidos = por_artigo[chave]
            if not any(ids and set(ids) <= permitidos.keys() for ids in grupos.values()):
                grupos[chave] = list(permitidos)
    return grupos


def recortes_exigidos(state, fontes, texto):
    """Mapeia os dispositivos do recorte aos IDs do catálogo, antes da seleção do autor."""
    if not re.search(r"\bart(?:s|igos?|icles?)?\b", texto, re.IGNORECASE):
        return {}
    # Não sugerir ao autor recortes sem origem unívoca. A banca continua a
    # rejeitá-los se já estiverem na matriz submetida.
    origens = _origens(state)
    leis = []
    for k, v in fontes.items():
        if k.startswith("L"):
            numero = v["referencia"].split(" — ", 1)[0].removeprefix("Lei ")
            if origens.get((numero, v["trecho"])) is not None:
                leis.append(dict(fonte=k, **v))
    _, indice = numerar(state, leis)
    indice.update(indexar_leis(leis))
    return {f"art. {nome}": list(dict.fromkeys(k.split(".")[0] for k in ids))
            for nome, ids in opcoes(texto, indice).items() if not nome.startswith("Lei-")}


def resolver(apoio: dict, grupos: dict, por_artigo: dict, textos: dict) -> str:
    """Resolve IDs somente dentro dos grupos permitidos para a passagem."""
    if not isinstance(apoio, dict) or not isinstance(apoio.get("sustentada"), bool):
        raise ValueError("Parecer legal inválido")
    if not isinstance(apoio.get("justificativa"), str) or not apoio["justificativa"].strip():
        raise ValueError("Justificativa ausente")
    if "trechos" not in apoio:
        # Compatibilidade com a resposta anterior, ainda sujeita à conferência literal.
        fonte, trecho = apoio.get("fonte"), apoio.get("trecho")
        literal = " ".join(trecho.split()) if isinstance(trecho, str) else ""
        if (not isinstance(fonte, str) or len(literal) < 10
                or not all(any(k.startswith(fonte + ".") for k in ids) for ids in grupos.values())
                or literal not in " ".join(textos.get(fonte, "").split())
                or any(" " in rotulo and not any(
                    literal in " ".join(por_artigo[rotulo.split()[0]][k].split()) for k in ids
                ) for rotulo, ids in grupos.items())):
            raise ValueError("Vínculo normativo sem conferência literal")
        return f"{fonte} «{literal}»"

    ids = apoio["trechos"]
    if ("trecho" in apoio or "fonte" in apoio or not isinstance(ids, dict)
            or ids.keys() != grupos.keys()):
        raise ValueError("Selecione um ID para cada artigo exigido")
    selecionados = []
    for artigo, chaves in grupos.items():
        chave = ids[artigo]
        if not isinstance(chave, str) or chave not in chaves:
            raise ValueError(f"Selecione o art. {artigo} entre {chaves}")
        selecionados.append(f"{chave} «{por_artigo[artigo.split()[0]][chave]}»")
    return " / ".join(selecionados)


def formato_banca(vinculos: dict) -> dict:
    """Limita os IDs que podem ser devolvidos pelo modelo em cada passagem."""
    def objeto(campos):
        return {"type": "object", "properties": campos, "required": list(campos),
                "additionalProperties": False}

    texto = {"type": "string"}
    apontamento = objeto({
        "local": texto, "trecho": texto, "problema": texto, "correcao": texto,
        "severidade": {"type": "string", "enum": ["material", "editorial"]},
    })
    campos = {"parecer": texto, "apontamentos": {"type": "array", "items": apontamento}}
    if vinculos:
        apoios = {}
        for local, grupos in vinculos.items():
            escolhas = {art: {"type": "string", "enum": ids} for art, ids in grupos.items()}
            apoios[local] = objeto({
                "trechos": objeto(escolhas),
                "sustentada": {"type": "boolean"}, "justificativa": texto,
            })
        campos["suporte_legal"] = objeto(apoios)
    return {"type": "json_schema", "json_schema": {
        "name": "parecer_legislativo", "strict": True, "schema": objeto(campos),
    }}
