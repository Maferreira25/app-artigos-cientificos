import re
import time
from pathlib import Path

from src.evidence import CASE, case_key, citacoes_identificadas
from src.schemas import DocumentoAcademicoState


def limpar_markdown_inline(texto: str) -> str:
    """Remove marcações inline Markdown preservando o texto acadêmico limpo."""
    texto = re.sub(r'\*\*(.+?)\*\*', r'\1', texto)
    texto = re.sub(r'\*(.+?)\*', r'\1', texto)
    texto = re.sub(r'`(.+?)`', r'\1', texto)
    return texto.strip()


def obter_caminho_gravavel(caminho_base: Path, sufixo_padrao: str = "_abnt_justificado") -> Path:
    """Retorna o próprio caminho se gravável, ou o primeiro alternativo disponível sem colisão de lock (Windows)."""
    candidatos = [
        caminho_base,
        caminho_base.with_name(f"{caminho_base.stem}{sufixo_padrao}{caminho_base.suffix}"),
        caminho_base.with_name(f"{caminho_base.stem}_atualizado{caminho_base.suffix}"),
        caminho_base.with_name(f"{caminho_base.stem}_v2{caminho_base.suffix}"),
    ]
    for c in candidatos:
        try:
            with open(c, "ab"):
                pass
            return c
        except Exception:
            continue
    return caminho_base.with_name(f"{caminho_base.stem}_{int(time.time())}{caminho_base.suffix}")


def obter_rotulos_idioma(idioma: str = "pt") -> dict:
    """Retorna rótulos pré-textuais e de seções canônicas para Português ('pt') ou Espanhol ('es')."""
    if (idioma or "pt").lower() == "es":
        return {
            "resumo": "Resumen",
            "palavras_chave": "Palabras clave",
            "abstract": "Abstract",
            "keywords": "Keywords",
            "referencias": "Referencias",
            "introducao": "1. Introducción",
            "marco": "2. Marco Teórico y Estado del Arte",
            "metodologia": "3. Metodología y Análisis Empírico",
            "conclusao": "4. Consideraciones Finales",
        }
    return {
        "resumo": "Resumo",
        "palavras_chave": "Palavras-chave",
        "abstract": "Abstract",
        "keywords": "Keywords",
        "referencias": "Referências",
        "introducao": "1. Introdução",
        "marco": "2. Marco Teórico e Estado da Arte",
        "metodologia": "3. Metodologia e Análise Empírica",
        "conclusao": "4. Considerações Finais",
    }


def ordenar_chaves_capitulos(chaves: list[str]) -> list[str]:
    """Garante ordenação canônica estrita para os capítulos do documento (ABNT NBR 6022 / 14724)."""
    def _peso(k: str) -> tuple[int, str]:
        k_low = k.lower().strip()
        if k_low.startswith("1.") or "introdução" in k_low or "introducao" in k_low or "introducción" in k_low:
            return (1, k)
        if k_low.startswith("2.") or "marco" in k_low or "referencial" in k_low:
            return (2, k)
        if k_low.startswith("3.") or "metodologia" in k_low or "metodología" in k_low or "análise" in k_low or "analise" in k_low or "análisis" in k_low:
            return (3, k)
        if k_low.startswith("4.") or "considerações" in k_low or "consideracoes" in k_low or "consideraciones" in k_low or "conclusão" in k_low or "conclusao" in k_low or "conclusión" in k_low:
            return (4, k)
        m = re.match(r"^(\d+)\.", k_low)
        if m:
            return (int(m.group(1)), k)
        return (10, k)

    return sorted(chaves, key=_peso)


_SUFIXOS_SOBRENOME = {"filho", "filha", "neto", "neta", "júnior", "junior", "sobrinho", "sobrinha"}


def _inverter_um_autor_abnt(nome: str) -> str:
    nome = re.sub(r"\s+", " ", (nome or "").strip())
    if not nome:
        return "AUTOR DESCONHECIDO"
    if "," in nome:
        esq, dir_ = [p.strip() for p in nome.split(",", 1)]
        if dir_:
            return f"{esq.upper()}, {dir_}"
        return esq.upper()
    partes = nome.split()
    if len(partes) >= 3 and partes[-1].lower() in _SUFIXOS_SOBRENOME:
        return f"{partes[-2].upper()} {partes[-1].upper()}, {' '.join(partes[:-2])}"
    if len(partes) > 1:
        return f"{partes[-1].upper()}, {' '.join(partes[:-1])}"
    return nome.upper()


def _formatar_autor_abnt(nome_autor: str) -> str:
    nome = (nome_autor or "").strip()
    if not nome:
        return "AUTOR DESCONHECIDO"
    if ";" in nome:
        autores = [a.strip() for a in nome.split(";") if a.strip()]
    elif "," in nome:
        partes_v = [p.strip() for p in nome.split(",") if p.strip()]
        # Se ha varios nomes completos separados por virgula (ex: "Camilla Varella, Adriana Monteiro"), divide em autores
        if len(partes_v) >= 2 and all(len(p.split()) >= 2 for p in partes_v):
            autores = partes_v
        else:
            autores = [nome]
    elif re.search(r"\s+(?:e|&)\s+", nome):
        autores = [a.strip() for a in re.split(r"\s+(?:e|&)\s+", nome) if a.strip()]
    else:
        autores = [nome]

    formatados = [_inverter_um_autor_abnt(a) for a in autores]
    if len(formatados) > 3:
        return f"{formatados[0]} et al."
    return "; ".join(formatados)


def chamada_narrativa(artigo) -> str:
    """Forma que o redator deve usar para identificar a obra sem abreviar coautores."""
    if not re.fullmatch(r"\d{4}[a-z]?", (artigo.ano or "").strip()) or not artigo.autores.strip():
        return ""
    abnt = _formatar_autor_abnt(artigo.autores)
    nomes = [item.split(",")[0].strip().title() for item in abnt.split(";")]
    if abnt.endswith(" et al."):
        grupo = nomes[0] + " et al."
    elif len(nomes) > 1:
        grupo = ", ".join(nomes[:-1]) + " e " + nomes[-1]
    else:
        grupo = nomes[0]
    return f"{grupo} ({artigo.ano.strip()})"


def padrao_citacao_autor_ano(artigo) -> str:
    ano = (artigo.ano or "").strip()
    if not re.fullmatch(r"\d{4}[a-z]?", ano) or not artigo.autores.strip():
        return ""
    abnt = _formatar_autor_abnt(artigo.autores)
    nomes = [re.escape(item.split(",")[0].strip()) for item in abnt.split(";")]
    grupo = r"(?:\s+(?:e|and|y|&)\s+|[,;]\s*)".join(nomes)
    if len(nomes) > 1 or abnt.endswith(" et al."):
        abreviado = nomes[0] + r"\s+et\s+al\.?"
        grupo = abreviado if abnt.endswith(" et al.") else rf"(?:{grupo}|{abreviado})"
    pagina = r"(?:,\s*p{1,2}\.\s*\d+(?:[-–]\d+)?)?"
    return rf"(?:\b{grupo}\s*\(\s*{ano}{pagina}\s*\)|(?<=[(;])\s*{grupo},\s*{ano}{pagina}(?=\s*[;)])|\(\s*{grupo},\s*{ano}{pagina}\s*\))"


def _citado_por_autor_ano(artigo, corpo: str) -> bool:
    padrao = padrao_citacao_autor_ano(artigo)
    return bool(padrao and re.search(padrao, corpo, re.IGNORECASE))


def anotar_fontes_verificadas(texto: str, artigos, notas: dict) -> str:
    """Insere marcas de nota apenas em chamadas autor-ano de fontes verificadas."""
    for artigo in artigos:
        if not artigo.verificada or not (artigo.doi_ou_url or "").strip():
            continue
        padrao = padrao_citacao_autor_ano(artigo)
        if not padrao or not re.search(padrao, texto, flags=re.IGNORECASE):
            continue
        chave = (artigo.doi_ou_url, artigo.titulo)
        if chave not in notas:
            numero = len(notas) + 1
            referencia = f"{artigo.autores}. {artigo.titulo}. {artigo.periodico_ou_repositorio}"
            if artigo.ano:
                referencia += f", {artigo.ano}"
            notas[chave] = (numero, f"{referencia}. {artigo.doi_ou_url}")
        numero = notas[chave][0]
        texto = re.sub(padrao, lambda m, n=numero: f"{m.group()}[^{n}]", texto, flags=re.IGNORECASE)
    return texto


def gerar_referencias_tematicas(state: DocumentoAcademicoState) -> list[str]:
    """Gera referências bibliográficas e jurisprudenciais estritamente contextuais (ABNT NBR 6023)."""
    refs: list[str] = []
    body = "\n".join([state.resumo, state.abstract, *state.capitulos.values(), state.conclusao]).casefold()
    cited = {chave for _, chave in citacoes_identificadas(body, state.precedentes_mcp) if chave}

    for p in state.precedentes_mcp:
        match = CASE.fullmatch(p.processo)
        if p.origem not in {"mcp", "oficial", "datajud", "nexus"} or not match or case_key(match, p.tribunal) not in cited:
            continue
        ref_prec = f"BRASIL. {p.tribunal}. *{p.processo}*."
        if p.relator:
            ref_prec += f" Relator: {p.relator}."
        if p.data_julgamento:
            ref_prec += f" Julgado em {p.data_julgamento}."
        if ref_prec not in refs:
            refs.append(ref_prec)

    artigos = state.referencias_registradas or state.artigos_pesquisados_web
    for art in artigos:
        identifiers = (art.id_citacao, art.doi_ou_url, art.titulo)
        identificado = any(v and re.search(r"(?<!\w)" + re.escape(v.casefold()) + r"(?!\w)", body) for v in identifiers)
        if not art.verificada or not (identificado or _citado_por_autor_ano(art, body)):
            continue
        sobrenome_fmt = _formatar_autor_abnt(art.autores)
        ref_art = f"{sobrenome_fmt.rstrip('.')}. {art.titulo}. *{art.periodico_ou_repositorio}*{f', {art.ano}' if art.ano else ''}.{f' Disponível em: <{art.doi_ou_url}>.' if art.doi_ou_url else ''}"
        if ref_art not in refs:
            refs.append(ref_art)

    livros_vistos = set()
    for ev in (*state.evidencias_livro, *state.evidencias_acervo_geral):
        if not ev.title:
            continue
        citado = (
            bool(ev.secao_contribuicao)
            or ev.evidence_id.casefold() in body
            or ev.title.casefold() in body
        )
        if not citado:
            continue
        chave_livro = (ev.book_id, ev.title.casefold(), (ev.edition or "").casefold())
        if chave_livro in livros_vistos:
            continue
        livros_vistos.add(chave_livro)
        autor_fmt = _formatar_autor_abnt(ev.author)
        ed_str = f" {ev.edition.strip()}." if ev.edition and ev.edition.strip() else ""
        ref_livro = f"{autor_fmt}. *{ev.title.strip()}*.{ed_str}"
        if ref_livro not in refs:
            refs.append(ref_livro)

    leis_ja_registradas: set[str] = set()
    for norma in state.normas_planalto:
        num_norma = norma.numero.strip()
        if not num_norma:
            continue
        if num_norma.casefold() in body or num_norma.split("/")[0].casefold() in body:
            num_base = num_norma.split("/")[0]
            ano_n = norma.ano or (num_norma.split("/")[1] if "/" in num_norma else "")
            ementa_n = f" {norma.ementa.strip().rstrip('.')}." if norma.ementa and norma.ementa.strip() else ""
            url_n = f" Disponível em: <{norma.url}>." if norma.url else ""
            acesso_n = f" Acesso em: {norma.data_acesso}." if norma.data_acesso else ""
            ref_norma = f"BRASIL. *Lei nº {num_base}, de {ano_n}*.{ementa_n}{url_n}{acesso_n}"
            leis_ja_registradas.add(num_norma.casefold())
            if ref_norma not in refs:
                refs.append(ref_norma)

    from src.domain_fallbacks import obter_referencias_base_por_tema
    for base_ref in obter_referencias_base_por_tema(state.tema):
        leis = re.findall(r"\b\d{1,2}\.\d{3}/\d{4}\b", base_ref.casefold())
        if any(lei in leis_ja_registradas for lei in leis):
            continue
        eh_cf = "constituição" in base_ref.casefold() and "constituição" in body
        autor_match = re.match(r"^([A-ZÁÉÍÓÚÂÊÔÃÕÇ]+),", base_ref)
        autor_citado = bool(autor_match and re.search(r"\b" + re.escape(autor_match.group(1).casefold()) + r"\b", body))
        lei_citada = any(lei in body for lei in leis)
        if (eh_cf or lei_citada or autor_citado) and base_ref not in refs:
            refs.append(base_ref)

    return sorted(refs)
