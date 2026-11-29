import re
import time
from pathlib import Path
from typing import List, Tuple
from src.schemas import DocumentoAcademicoState
from src.domain_fallbacks import obter_referencias_base_por_tema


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


def ordenar_chaves_capitulos(chaves: List[str]) -> List[str]:
    """Garante ordenação canônica estrita para os capítulos do documento (ABNT NBR 6022 / 14724)."""
    def _peso(k: str) -> Tuple[int, str]:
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


def gerar_referencias_tematicas(state: DocumentoAcademicoState) -> List[str]:
    """Gera referências bibliográficas e jurisprudenciais estritamente contextuais (ABNT NBR 6023)."""
    refs: List[str] = obter_referencias_base_por_tema(state.tema)

    for p in state.precedentes_mcp:
        ref_prec = f"BRASIL. {p.tribunal}. *{p.processo}*. Relator: {p.relator}, julgado em {p.data_julgamento}."
        if ref_prec not in refs:
            refs.append(ref_prec)

    for art in state.artigos_pesquisados_web:
        nome_autor = art.autores.strip()
        if "," in nome_autor:
            sobrenome_fmt = nome_autor
        else:
            partes = nome_autor.split()
            if len(partes) > 1:
                sobrenome_fmt = f"{partes[-1].upper()}, {' '.join(partes[:-1])}"
            else:
                sobrenome_fmt = nome_autor.upper()

        ref_art = f"{sobrenome_fmt}. {art.titulo}. *{art.periodico_ou_repositorio}*{f', {art.ano}' if art.ano else ''}.{f' Disponível em: <{art.doi_ou_url}>.' if art.doi_ou_url else ''}"
        if ref_art not in refs:
            refs.append(ref_art)

    return sorted(refs)
