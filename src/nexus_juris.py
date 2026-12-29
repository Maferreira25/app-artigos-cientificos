"""Pesquisa textual nos registros públicos ativos do Nexus Juris."""
import logging
import re
from contextlib import closing
from datetime import date
from urllib.parse import urlsplit

from dotenv import dotenv_values

from src.evidence import CASE, case_key, unir_precedentes
from src.schemas import PrecedenteJudicialSchema

logger = logging.getLogger(__name__)
TRIBUNAIS = ("STF", "STJ", "TJGO")
SQL = """
WITH busca AS (
    SELECT to_tsquery('portuguese', %s) AS filtro,
           to_tsquery('portuguese', %s) AS termos,
           to_tsquery('portuguese', %s) AS prioridade
)
SELECT id, source, process_class, process_number, rapporteur, judgment_date::date,
       left(legal_thesis, 6000), left(content, 10000)
FROM public.jurisprudence CROSS JOIN busca
WHERE repository_scope = 'global' AND is_active IS TRUE
  AND source = ANY(%s) AND tribunal = source
  AND judgment_date IS NOT NULL AND process_number IS NOT NULL
  AND search_vector @@ filtro
ORDER BY (search_vector @@ prioridade) DESC, ts_rank(search_vector, termos) DESC,
         judgment_date DESC, id DESC
LIMIT %s
"""


def _consulta(tema):
    palavras = re.findall(r"[a-zà-ÿ]{4,40}|\d{4,10}", tema[:1500].casefold())
    ignorar = {"para", "como", "sobre", "entre", "quais", "análise", "estudo", "direito"}
    termos = [p for p in dict.fromkeys(palavras) if p not in ignorar][:24]
    if re.search(r"\b11\.?340\b", tema[:1500]):
        termos.extend(["11.340", "maria", "penha"])
    if not termos:
        return None
    grupos = []
    if {"maria", "penha"} <= set(termos):
        grupos.append("((maria & penha) | 11.340 | 11340 | (medida & protetiva))")
    if any(t.startswith("monitora") for t in termos) and any(t.startswith(("eletrôn", "eletron")) for t in termos):
        grupos.append("((monitora:* & eletrôn:*) | (monitora:* & eletron:*) | tornozeleir:*)")
    filtro = " & ".join(grupos or termos[:2])
    prioridade = filtro
    if "indisponibilidade" in termos or "escassez" in termos or "falta" in termos:
        prioridade = "(indisponibilidade | escassez | falta | atraso | demora)"
        if any(t.startswith(("equipamento", "tornozeleira")) for t in termos):
            prioridade += " & (equipamento | instalação | tornozeleira)"
    return filtro, " | ".join(termos), prioridade


def _linhas(arquivo, consulta, tribunais, limite):
    import psycopg2

    url = dotenv_values(arquivo, interpolate=False).get("DATABASE_URL")
    destino = urlsplit(url or "")
    if (destino.scheme not in {"postgres", "postgresql"} or
            not (destino.hostname or "").endswith((".supabase.com", ".supabase.co"))):
        raise ValueError("Configuração do Nexus inválida")
    with closing(psycopg2.connect(url, sslmode="require", connect_timeout=5)) as conn:
        conn.set_session(readonly=True, autocommit=False)
        with conn.cursor() as cursor:
            cursor.execute("SET LOCAL statement_timeout = '12s'")
            cursor.execute(SQL, (*consulta, tribunais, limite))
            return cursor.fetchall()


def _converter(linha, tribunais, termos):
    ident, tribunal, classe, numero, relator, data, tese, conteudo = linha
    if (tribunal not in tribunais or type(ident) is not int or ident <= 0
            or not isinstance(data, date) or not (relator or "").strip()):
        return None
    processo = (numero or "").strip()
    if processo[:1].isdigit():
        classe = (classe or "").strip()
        sigla = {"habeas corpus": "HC", "recurso especial": "REsp"}.get(classe.casefold(), classe)
        processo = f"{sigla} {processo}"
    match = CASE.fullmatch(processo)
    if not match or not case_key(match, tribunal):
        return None

    # Cada trecho vem de um único campo. Nunca anexar a tese como se fosse voto.
    if {"maria", "penha"} <= set(termos) and not re.search(
        r"maria da penha|11\.?340|violência doméstica", f"{conteudo or ''} {tese or ''}", re.IGNORECASE
    ):
        return None
    trechos = []
    for campo, bruto in (("content", conteudo), ("legal_thesis", tese)):
        texto = (bruto or "").strip().removeprefix("***Ementa***:").strip()
        if len(texto) < 60:
            continue
        partes = re.split(r"(?<=\.)\s+(?=\d+\. )", texto)
        for parte in partes:
            trecho = parte.strip()[:1200]
            if len(trecho) >= 60:
                texto_busca = trecho.casefold()
                pontos = sum(t in texto_busca for t in termos)
                if "indisponibilidade" in termos:
                    if "indisponibilidade" in texto_busca:
                        pontos += 8
                    elif re.search(r"atraso|demora|escassez", texto_busca):
                        pontos += 4
                # Preservar as ressalvas dos itens vizinhos quando o campo cabe no recorte.
                trechos.append((pontos, campo, texto if len(texto) <= 1200 else trecho))
    if not trechos:
        return None
    pontos, campo, trecho = max(trechos, key=lambda x: x[0])
    if not pontos:
        return None
    return PrecedenteJudicialSchema(
        origem="nexus", nexus_id=ident, nexus_campo=campo, tribunal=tribunal,
        processo=processo, relator=relator.strip(), data_julgamento=data.isoformat(),
        ementa=trecho,
    )


def buscar(arquivo, tema, limit, source_filter=None):
    """Falha isolada, sem registrar a DSN, a consulta ou mensagens do driver."""
    if not arquivo or not isinstance(tema, str) or type(limit) is not int or limit < 1:
        return []
    tribunais = list(TRIBUNAIS) if not source_filter else [
        t.upper() for t in source_filter if isinstance(t, str) and t.upper() in TRIBUNAIS
    ]
    consulta = _consulta(tema)
    if not tribunais or not consulta:
        return []
    try:
        linhas = _linhas(arquivo, consulta, tribunais, min(limit * 6, 120))
    except Exception as exc:
        logger.warning("Nexus Juris indisponível (%s). Acionando busca alternativa.", type(exc).__name__)
        return []
    palavras = consulta[1].split(" | ")
    casos = [_converter(linha, tribunais, palavras) for linha in linhas]
    selecionados = unir_precedentes(p for p in casos if p)
    if "indisponibilidade" in palavras:
        selecionados.sort(key=lambda p: "indisponibilidade" not in p.ementa.casefold())
    return selecionados[:limit]
