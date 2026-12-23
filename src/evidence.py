"""Identidade e origem das decisões efetivamente recuperadas."""
import json
import re

from src.schemas import PrecedenteJudicialSchema


COURT = r"STF|STJ|TJ[A-Z]{2}|TRF[1-6]"
CASE = re.compile(
    rf"\b(?:(?P<before>{COURT})\s*[-:–]?\s*)?"
    r"(?P<process>(?P<kind>REsp|AREsp|RE|ADI|ADC|ADPF|RMS|HC)\s+"
    r"(?P<number>\d+(?:[.-]\d+)*)(?:/(?P<uf>[A-Z]{2}))?)"
    rf"(?![\w/])(?:\s+(?:do |no |pelo )?(?P<after>{COURT})\b)?", re.I)


def case_key(match, court=""):
    kind = match["kind"].upper()
    courts = {v.upper() for v in (court, match["before"], match["after"]) if v}
    if kind in {"RESP", "ARESP"}:
        courts.add("STJ")
    elif kind in {"RE", "ADC", "ADPF"}:
        courts.add("STF")
    if len(courts) != 1:
        return None
    return courts.pop(), kind, re.sub(r"\D", "", match["number"]), (match["uf"] or "").upper()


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
