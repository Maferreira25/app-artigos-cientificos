import logging
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from src.schemas import DocumentoAcademicoState
from src.utils.tex_env import resolver_ambiente_tex

logger = logging.getLogger(__name__)


class PdfExtractionError(ValueError):
    """Erro estruturado na extração de PDF com motivo e ação recomendada."""

    def __init__(self, message: str, *, code: str = "pdf_invalid", action: str = ""):
        super().__init__(message)
        self.code = code
        self.action = action


def _detectar_numero_impresso(texto: str, page_label: str = "") -> str | None:
    """Identifica eventual numeração impressa sem confundi-la com a página do arquivo."""
    label = (page_label or "").strip()
    if label and re.fullmatch(r"[ivxlcdmIVXLCDM]+|\d{1,5}", label):
        return label
    linhas = [ln.strip() for ln in (texto or "").splitlines() if ln.strip()]
    if not linhas:
        return None
    for candidata in (linhas[0], linhas[-1]):
        if re.fullmatch(r"\d{1,4}", candidata):
            return candidata
    return None


class AcademicPaperImporter:
    """Importador e Parser de Documentos Acadêmicos Existentes (.md, .txt, .docx, .pdf)."""

    def __init__(self):
        self.env = resolver_ambiente_tex()
        self.pandoc_bin = shutil.which("pandoc", path=self.env.get("PATH"))

    def converter_docx_para_markdown(self, docx_path: Path) -> str:
        """Converte documento DOCX para string Markdown via Pandoc ou python-docx."""
        if self.pandoc_bin:
            try:
                cmd = [self.pandoc_bin, str(docx_path), "-f", "docx", "-t", "markdown", "--wrap=none"]
                res = subprocess.run(cmd, capture_output=True, text=True, check=True, encoding="utf-8", timeout=30, env=self.env)
                if res.stdout.strip():
                    return res.stdout
            except Exception as exc:
                logger.debug("Conversão DOCX via Pandoc falhou, usando fallback python-docx: %s", exc)

        try:
            import docx
            doc = docx.Document(str(docx_path))
            blocos = [p.text for p in doc.paragraphs if p.text.strip()]
            return "\n\n".join(blocos)
        except Exception as e:
            raise RuntimeError(f"Não foi possível extrair texto do arquivo .docx: {e}")

    def extrair_paginas_pdf(self, pdf_source: Path | bytes) -> list[dict[str, Any]]:
        """Extrai texto página a página preservando página do arquivo e numeração impressa."""
        raw_bytes: bytes | None = None
        if isinstance(pdf_source, (bytes, bytearray)):
            raw_bytes = bytes(pdf_source)
            if not raw_bytes.startswith(b"%PDF-"):
                raise PdfExtractionError(
                    "O arquivo enviado não possui assinatura PDF válida (%PDF-).",
                    code="invalid_pdf_magic",
                    action="Envie um arquivo PDF legítimo, não renomeado de outro formato.",
                )

        # 1. Tenta PyMuPDF (fitz)
        try:
            import fitz  # PyMuPDF

            doc = fitz.open(stream=raw_bytes, filetype="pdf") if raw_bytes is not None else fitz.open(str(pdf_source))
            try:
                if doc.needs_pass:
                    raise PdfExtractionError(
                        "O PDF está protegido por senha ou restrição de leitura.",
                        code="pdf_encrypted",
                        action="Remova a senha/proteção do PDF e envie o arquivo novamente.",
                    )
                if len(doc) == 0:
                    raise PdfExtractionError(
                        "O PDF não possui páginas legíveis.",
                        code="pdf_empty",
                        action="Verifique o arquivo antes de reenviar.",
                    )
                paginas: list[dict[str, Any]] = []
                for idx, page in enumerate(doc, start=1):
                    texto = (page.get_text("text") or "").strip()
                    label = ""
                    try:
                        label = page.get_label() or ""
                    except Exception:
                        label = ""
                    printed = _detectar_numero_impresso(texto, label if label != str(idx) else "")
                    paginas.append({
                        "file_page": idx,
                        "printed_page": printed,
                        "text": texto,
                    })
                if not any(p["text"] for p in paginas):
                    raise PdfExtractionError(
                        "O PDF não contém texto selecionável (provável documento digitalizado sem OCR).",
                        code="pdf_no_text",
                        action="Execute OCR no PDF ou utilize uma versão com texto selecionável.",
                    )
                return paginas
            finally:
                doc.close()
        except PdfExtractionError:
            raise
        except Exception as exc:
            logger.debug("Extração PDF via PyMuPDF falhou, tentando pypdf: %s", exc)

        # 2. Fallback pypdf
        try:
            import io

            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw_bytes)) if raw_bytes is not None else PdfReader(str(pdf_source))
            if getattr(reader, "is_encrypted", False):
                raise PdfExtractionError(
                    "O PDF está protegido por senha ou restrição de leitura.",
                    code="pdf_encrypted",
                    action="Remova a senha/proteção do PDF e envie o arquivo novamente.",
                )
            paginas = []
            for idx, page in enumerate(reader.pages, start=1):
                texto = (page.extract_text() or "").strip()
                paginas.append({
                    "file_page": idx,
                    "printed_page": _detectar_numero_impresso(texto),
                    "text": texto,
                })
            if not paginas or not any(p["text"] for p in paginas):
                raise PdfExtractionError(
                    "O PDF não contém texto selecionável (provável documento digitalizado sem OCR).",
                    code="pdf_no_text",
                    action="Execute OCR no PDF ou utilize uma versão com texto selecionável.",
                )
            return paginas
        except PdfExtractionError:
            raise
        except Exception as exc:
            raise PdfExtractionError(
                f"Não foi possível extrair texto do arquivo .pdf: {exc}",
                code="pdf_corrupted",
                action="Verifique se o PDF está íntegro e tente novamente.",
            ) from exc

    def converter_pdf_para_markdown(self, pdf_path: Path) -> str:
        """Extrai texto de um documento PDF preservando o conteúdo das páginas não vazias."""
        paginas = self.extrair_paginas_pdf(pdf_path)
        return "\n\n".join(p["text"] for p in paginas if p["text"])

    def converter_odt_para_markdown(self, odt_path: Path) -> str:
        """Extrai texto de um documento ODT preservando títulos e parágrafos em Markdown."""
        import xml.etree.ElementTree as ET
        import zipfile

        try:
            with zipfile.ZipFile(odt_path) as zf:
                root = ET.fromstring(zf.read("content.xml"))
        except Exception as e:
            raise RuntimeError(f"Não foi possível extrair texto do arquivo .odt: {e}")

        body = root.find(".//{urn:oasis:names:tc:opendocument:xmlns:office:1.0}text")
        if body is None:
            raise RuntimeError("Arquivo .odt sem corpo de texto válido.")

        ns_text = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
        blocos: list[str] = []
        for el in body.iter():
            if el.tag not in (f"{ns_text}h", f"{ns_text}p"):
                continue
            texto = "".join(el.itertext()).strip()
            if not texto:
                continue
            if el.tag == f"{ns_text}h":
                sem_numero = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", texto)
                eh_titulo_real = len(texto) <= 120 and not texto.endswith((":", ";")) and ". " not in sem_numero
                if eh_titulo_real:
                    nivel = int(el.attrib.get(f"{ns_text}outline-level", "1") or 1)
                    blocos.append(f"{'#' * max(1, min(nivel, 6))} {texto}")
                else:
                    blocos.append(texto)
            else:
                m_num = re.match(r"^(\d+(?:\.\d+)*)\.?\s+\S+", texto)
                sem_numero = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", texto)
                eh_secao_canonica = texto.upper() in {
                    "INTRODUÇÃO", "INTRODUCAO", "METODOLOGIA",
                    "CONSIDERAÇÕES FINAIS", "CONSIDERACOES FINAIS",
                    "CONCLUSÃO", "CONCLUSAO", "REFERÊNCIAS", "REFERENCIAS",
                }
                if eh_secao_canonica or (
                    m_num
                    and len(texto) <= 120
                    and not texto.endswith((":", ";", "."))
                    and ". " not in sem_numero
                ):
                    nivel = 1 if eh_secao_canonica else min(6, m_num.group(1).count(".") + 1)
                    blocos.append(f"{'#' * nivel} {texto}")
                else:
                    blocos.append(texto)
        return "\n\n".join(blocos)

    def carregar_arquivo(self, arquivo_path: Path | str) -> str:
        """Carrega o texto em Markdown a partir de arquivo .md, .txt, .docx, .odt ou .pdf."""
        path = Path(arquivo_path)
        if not path.exists():
            raise FileNotFoundError(f"Arquivo não encontrado: {path}")

        ext = path.suffix.lower()
        if ext == ".docx":
            return self.converter_docx_para_markdown(path)
        elif ext == ".odt":
            return self.converter_odt_para_markdown(path)
        elif ext == ".pdf":
            return self.converter_pdf_para_markdown(path)
        elif ext in (".md", ".txt", ".markdown"):
            return path.read_text(encoding="utf-8")
        else:
            raise ValueError(f"Extensão não suportada: '{ext}'. Use .md, .txt, .docx, .odt ou .pdf.")

    @staticmethod
    def separar_referencias(texto: str) -> tuple[str, str]:
        """Separa a lista final sem enviar o corpo do artigo para consulta bibliográfica."""
        titulo = re.search(
            r"(?im)^[ \t]*(?:#{1,3}[ \t]+)?\**refer[eê]ncias(?: bibliogr[áa]ficas)?\**[ \t]*:?[ \t]*$",
            texto,
        )
        if not titulo:
            return texto, ""
        referencias = re.split(r"(?m)^\[\^\d+\]:", texto[titulo.end():], maxsplit=1)[0]
        return texto[:titulo.start()].rstrip(), referencias.strip()

    @staticmethod
    def _estrutura_artigo(texto: str) -> tuple[str, dict]:
        """Reconhece os títulos numerados do Word mesmo sem estilos de cabeçalho."""
        linhas = [linha.strip() for linha in texto.splitlines()]
        titulos = [re.sub(r"^#{1,3}\s+", "", linha).strip("* ") for linha in linhas]
        inicio = next((i for i, t in enumerate(titulos)
                       if re.match(r"^1\.?\s+Introdu[çc][aã]o\b", t, re.IGNORECASE) and len(t) <= 200), None)
        if inicio is None:
            return texto, {}
        campos = {}
        for i, t in enumerate(titulos[:inicio]):
            if re.fullmatch(r"Resumo", t, re.IGNORECASE):
                campo = "resumo"
            elif re.fullmatch(r"Abstract(?::.*)?", t, re.IGNORECASE):
                campo = "abstract"
                if ":" in t:
                    campos["titulo_en"] = t.split(":", 1)[1].strip()
            else:
                continue
            partes = []
            for j in range(i+1, inicio):
                if re.match(r"^(?:Abstract\b|Resumo\b|Palavras[- ]chave\s*:|Keywords\s*:)", titulos[j], re.IGNORECASE):
                    break
                if linhas[j]:
                    partes.append(linhas[j])
            campos[campo] = " ".join(partes)
        if not campos and not linhas[inicio].startswith("**"):
            return texto, {}
        for i in range(inicio, len(linhas)):
            t = titulos[i]
            if len(t) <= 200 and re.match(r"^\d{1,2}(?:\.\d+)*\.?\s+[A-ZÀ-ÖØ-Þ]", t):
                linhas[i] = ("### " if re.match(r"^\d+\.\d+", t) else "## ") + t
        return "\n".join(linhas), campos

    def parsear_para_estado(self, texto_markdown: str, titulo_fallback: str | None = None) -> DocumentoAcademicoState:
        """Analisa o texto do paper existente e decompõe em seções acadêmicas estruturadas."""
        texto_markdown, _ = self.separar_referencias(texto_markdown)
        texto_markdown, campos = self._estrutura_artigo(texto_markdown)
        linhas = [l.strip() for l in texto_markdown.splitlines() if l.strip()]
        
        # 1. Extração do Título
        titulo = titulo_fallback or ""
        for linha in linhas:
            if linha.startswith("# "):
                titulo = linha.replace("#", "").strip()
                break
        if not titulo and linhas:
            titulo = linhas[0].strip("* ")[:300]

        # 2. Decomposição das Seções (por cabeçalhos Markdown ## ou # numéricos)
        secoes: dict[str, str] = {}
        secao_atual: str | None = None
        buffer_secao: list[str] = []

        header_pattern = re.compile(r'^(#{1,3})\s+(.+)$')

        for linha in texto_markdown.splitlines():
            match = header_pattern.match(linha.strip())
            if match:
                header_level = len(match.group(1))
                header_text = match.group(2).strip()
                
                # Se for o título principal de nível 1 (# Titulo), não adiciona como capítulo
                if header_level == 1 and header_text.lower() == titulo.lower():
                    continue

                if secao_atual and header_level == 3 and re.match(r"^\d+\.\d+", header_text):
                    buffer_secao.append(linha)
                    continue

                # Salva a seção anterior se tiver conteúdo e um nome válido
                if secao_atual and buffer_secao:
                    texto_secao = "\n".join(buffer_secao).strip()
                    if texto_secao:
                        secoes[secao_atual] = texto_secao
                    buffer_secao = []
                
                secao_atual = header_text
            
            if secao_atual:
                buffer_secao.append(linha)

        if secao_atual and buffer_secao:
            texto_secao = "\n".join(buffer_secao).strip()
            if texto_secao:
                secoes[secao_atual] = texto_secao

        # Se nenhuma seção com cabeçalho foi detectada, agrupa o texto em uma seção padrão
        if not secoes and texto_markdown.strip():
            secoes["1. Introdução e Desenvolvimento"] = texto_markdown.strip()

        # 3. Inferência de Problema, Hipótese e Tema sobre o documento completo
        problema = ""
        hipotese = ""
        tema = ""

        p_match = re.search(r'(?:problema(?:\s+de\s+pesquisa)?|questão(?:\s+central)?):\s*([^\n\.\?]+[\.\?])', texto_markdown, re.IGNORECASE)
        if p_match:
            problema = p_match.group(1).strip()
        h_match = re.search(r'hipótese(?:\s+central)?:\s*([^\n\.\?]+[\.\?])', texto_markdown, re.IGNORECASE)
        if h_match:
            hipotese = h_match.group(1).strip()
        t_match = re.search(r'(?:tema(?:\s+central)?):\s*([^\n\.]+)', texto_markdown, re.IGNORECASE)
        if t_match:
            tema = t_match.group(1).strip()

        if not tema:
            tema = titulo
        if not problema:
            problema = f"Em que medida a controvérsia sobre '{tema}' impõe critérios uniformes de segurança jurídica e estabilidade das relações materiais?"
        if not hipotese:
            hipotese = f"Hipótese: A indefinição jurisprudencial sobre '{tema}' demanda parâmetros dogmáticos estritos e respeito à integridade dos precedentes qualificados."

        state = DocumentoAcademicoState(
            **campos,
            titulo=titulo,
            tema=tema,
            problema_pesquisa=problema,
            hipotese=hipotese,
            capitulos=secoes
        )

        return state

