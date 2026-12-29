"""Identidade e origem das decisões efetivamente recuperadas."""
import json
import re

from src.schemas import PrecedenteJudicialSchema

COURT = r"STF|STJ|TJ[A-Z]{2}|TRF[1-6]"
CASE = re.compile(
    rf"\b(?:(?P<before>{COURT})\b\s*[-:–,]?\s*(?:n[oa]\s+)?)?"
    r"(?P<process>(?P<kind>(?:(?:AgRg|AgInt|EDcl) (?:no|na|nos|nas) )*"
    r"(?:REsp|AREsp|RE|ADI|ADC|ADPF|RMS|HC|RHC|Apelação Cível|Apelação Criminal|Agravo de Instrumento))\s+"
    r"(?:n(?:[.º°]|ro\.)+\s*)?(?P<number>\d+(?:[.-]\d+)*)(?:/(?P<uf>[A-Z]{2}))?)"
    rf"(?![\w/])(?:\s+(?:do |no |pelo )?(?P<after>{COURT})\b)?", re.IGNORECASE)


def case_key(match, court=""):
    kind = match["kind"].upper()
    courts = {v.upper() for v in (court, match["before"], match["after"]) if v}
    if kind.split()[-1] in {"RESP", "ARESP"}:
        courts.add("STJ")
    elif kind.split()[-1] in {"RE", "ADC", "ADPF"}:
        courts.add("STF")
    if len(courts) != 1:
        return None
    return courts.pop(), kind, re.sub(r"\D", "", match["number"]), (match["uf"] or "").upper()


def unir_precedentes(*grupos):
    """Preserva a primeira ocorrência da identidade completa, inclusive classe e UF."""
    unicos = {}
    for grupo in grupos:
        for p in grupo:
            match = CASE.fullmatch(p.processo)
            chave = case_key(match, p.tribunal) if match else None
            unicos.setdefault(chave or (p.tribunal.upper(), p.processo.casefold()), p)
    return list(unicos.values())


_CNJ = re.compile(r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}")
_CNJ_CURTO = re.compile(r"\d{7}-\d{2}")


def citacoes_identificadas(texto, precedentes):
    """Uma chamada abreviada só herda o tribunal explicitado no texto se for inequívoca."""
    mencoes = list(CASE.finditer(texto))
    explicitas = {case_key(m) for m in mencoes if m["before"] or m["after"]} - {None}
    conhecidas = set()
    cnj = set()
    for precedente in precedentes:
        if precedente.origem not in {"mcp", "qdrant", "rag", "oficial", "datajud", "nexus"}:
            continue
        processo = CASE.search(precedente.processo)
        if processo and (chave := case_key(processo, precedente.tribunal)):
            conhecidas.add(chave)
            if _CNJ.fullmatch(processo["number"]):
                cnj.add(chave)
    for mencao in mencoes:
        chave = case_key(mencao)
        if _CNJ_CURTO.fullmatch(mencao["number"]) and chave not in conhecidas:
            # O prefixo só resolve se a chamada completa, com tribunal, aparece no texto.
            candidatas = [k for k in cnj if case_key(mencao, k[0]) == (k[0], k[1], k[2][:9], k[3])]
            if len(candidatas) == 1 and candidatas[0] in explicitas:
                chave = candidatas[0]
        elif not chave and not mencao["before"] and not mencao["after"]:
            candidatas = [k for k in conhecidas if case_key(mencao, k[0]) == k]
            if len(candidatas) == 1 and (candidatas[0] in explicitas or _CNJ.fullmatch(mencao["number"])):
                chave = candidatas[0]
        yield mencao, chave


def recovered_cases(raw):
    """Lê registros da resposta de pesquisa sem preencher dados ausentes por inferência."""
    found = {}

    def visit(value):
        if isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            process = (value.get("processo") or value.get("identificacao")
                       or value.get("numeracao") or value.get("citacao")
                       or value.get("titulo"))
            if isinstance(process, str):
                if process[:1].isdigit() and value.get("classe"):
                    process = f"{value['classe']} {process}"
                record(process, value)
            else:
                for item in value.values():
                    if isinstance(item, (list, dict)):
                        visit(item)
        elif isinstance(value, str):
            for line in value.splitlines():
                record(line, {})

    def record(line, data):
        match = CASE.search(line)
        if not match:
            return
        key = case_key(match, str(data.get("tribunal") or data.get("autoridade") or "").strip())
        if not key:
            return
        found[key] = PrecedenteJudicialSchema(
            tribunal=key[0], processo=match["process"], origem="mcp",
            relator=str(data.get("relator") or ""), data_julgamento=str(data.get("data_julgamento") or ""),
            ementa=str(data.get("ementa") or data.get("trecho") or line),
            link_oficial=next((data[k] for k in ("url","link") if isinstance(data.get(k),str)), None))

    try:
        payload = json.loads(raw)
    except (ValueError, TypeError):
        payload = raw
    visit(payload)
    return list(found.values())
