import os
import re
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Carrega variáveis de ambiente do arquivo .env no diretório raiz
_base_dir = Path(__file__).resolve().parent.parent
load_dotenv(_base_dir / ".env", override=False)

ASTRA_MODEL = "openai/gpt-6.3-astra"
ASTRA_CACHE_MODELS = {ASTRA_MODEL, "openai/gpt-6.2-astra"}
STRUCTURED_DEFENSE_MODELS = {ASTRA_MODEL, "openai/gpt-4o-mini"}


def _first_non_empty(*names: str) -> str | None:
    for name in names:
        value = os.getenv(name)
        if value and value.strip():
            return value.strip()
    return None

@dataclass
class PipelineConfig:
    # Servidor MCP de Jurisprudência (Padrão: MCP.AI)
    mcp_url: str = os.getenv("MCP_URL", os.getenv("MCP_SERVER_URL", os.getenv("JURISPRUDENCIA_MCP_URL", "https://api.mcp.ai/api/jurisprudencia/buscar")))
    mcp_bearer_token: str | None = _first_non_empty(
        "MCP_BEARER_TOKEN", "MCP_CLIENT_API_KEY", "MCP_BUILDER_TOKEN"
    )
    mcp_builder_token: str | None = _first_non_empty(
        "MCP_BUILDER_TOKEN", "MCP_CLIENT_API_KEY", "MCP_BEARER_TOKEN"
    )
    mcp_timeout: float = float(os.getenv("MCP_TIMEOUT", "10.0"))

    # Servidores MCP Especializados por Gate
    mcp_leis_url: str | None = os.getenv("MCP_LEIS_URL", None)
    mcp_academic_url: str | None = os.getenv("MCP_ACADEMIC_URL", None)
    mcp_datajud_url: str | None = os.getenv("MCP_DATAJUD_URL", None)
    mcp_international_url: str | None = os.getenv("MCP_INTERNATIONAL_URL", None)
    mcp_zotero_url: str = os.getenv("MCP_ZOTERO_URL", "http://localhost:23119")
    
    # Limiar acadêmico eliminatório
    approval_threshold: float = float(os.getenv("APPROVAL_THRESHOLD", "85.0"))
    
    # Diretórios de trabalho locais configuráveis
    base_dir: Path = _base_dir
    corpus_dir: Path = _base_dir / os.getenv("CORPUS_DIR", "corpus")
    drafts_dir: Path = _base_dir / os.getenv("DRAFTS_DIR", "drafts")
    output_dir: Path = _base_dir / os.getenv("OUTPUT_DIR", "output")
    templates_dir: Path = _base_dir / os.getenv("TEMPLATES_DIR", "templates")

    # Provedor e Chaves de API
    llm_provider: str = os.getenv(
        "LLM_PROVIDER",
        "gemini" if os.getenv("GEMINI_API_KEY") and not os.getenv("OPENROUTER_API_KEY") else "openrouter",
    ).lower()
    openrouter_api_key: str | None = os.getenv("OPENROUTER_API_KEY", None)
    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY", None)
    gemini_api_keys_raw: str = os.getenv("GEMINI_API_KEYS", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-4-carbon")
    gemini_thinking_level: str = os.getenv("GEMINI_THINKING_LEVEL", "high")
    gemini_base_url: str = os.getenv(
        "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta"
    )
    fallback_gpt_model: str = os.getenv("FALLBACK_GPT_MODEL", "openai/gpt-5.4")
    fallback_deepseek_model: str = os.getenv("FALLBACK_DEEPSEEK_MODEL", "deepseek/deepseek-v4-pro")

    nexus_juris_env: str | None = _first_non_empty("NEXUS_JURIS_ENV")

    # Acervo RAG Remoto (Supabase Storage + Qdrant Cloud)
    supabase_url: str | None = os.getenv("SUPABASE_URL", None)
    supabase_service_role_key: str | None = _first_non_empty("SUPABASE_READ_KEY", "SUPABASE_SERVICE_ROLE_KEY")
    supabase_bucket: str = os.getenv("SUPABASE_BUCKET", "corpus-rag")
    supabase_reader_uid: str = os.getenv("SUPABASE_READER_UID", "")
    supabase_reader_email: str = os.getenv("SUPABASE_READER_EMAIL", "")
    supabase_reader_password: str = os.getenv("SUPABASE_READER_PASSWORD", "")
    qdrant_url: str | None = os.getenv("QDRANT_URL", None)
    qdrant_api_key: str | None = os.getenv("QDRANT_API_KEY", None)
    qdrant_collection: str = os.getenv("QDRANT_COLLECTION", "jurisprudencia_rag")
    qdrant_additional_judicial_collections: str = os.getenv("QDRANT_ADDITIONAL_JUDICIAL_COLLECTIONS", "")
    qdrant_book_collection: str = os.getenv("QDRANT_BOOK_COLLECTION", "")

    # Cadastro e Ingestão Isolada de Livros em PDF (separado do perfil leitor dos agentes)
    books_write_supabase_key: str | None = _first_non_empty("BOOKS_WRITE_SUPABASE_KEY", "SUPABASE_BOOKS_WRITE_KEY")
    books_storage_bucket: str = os.getenv("BOOKS_STORAGE_BUCKET", "livros-rag")
    books_supabase_table: str = os.getenv("BOOKS_SUPABASE_TABLE", "livros_rag")
    books_qdrant_collection: str = _first_non_empty("BOOKS_QDRANT_COLLECTION", "QDRANT_BOOK_COLLECTION") or "livros_rag"
    books_upload_token: str | None = _first_non_empty("BOOKS_UPLOAD_TOKEN")
    gemini_embedding_model: str = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")

    # Persistência Local de Jobs Web (SQLite)
    jobs_db_path: Path = _base_dir / os.getenv("JOBS_DB_PATH", "output/jobs.db")
    max_job_history: int = int(os.getenv("MAX_JOB_HISTORY", "50"))
    export_validation_enabled: bool = os.getenv("EXPORT_VALIDATION_ENABLED", "true").lower() in ("1", "true", "yes")
    export_validation_strict: bool = os.getenv("EXPORT_VALIDATION_STRICT", "false").lower() in ("1", "true", "yes")

    # Modelos por Papel Acadêmico (Quadro 2)
    model_supervisor: str = os.getenv("MODEL_SUPERVISOR", "deepseek/deepseek-v4-pro")
    model_writer: str = os.getenv("MODEL_WRITER", "deepseek/deepseek-v4-pro")
    model_research_advisor: str = os.getenv("MODEL_RESEARCH_ADVISOR", "anthropic/claude-sonnet-4.6")
    model_literature: str = os.getenv("MODEL_LITERATURE", "deepseek/deepseek-v4-pro")
    model_methodology: str = os.getenv("MODEL_METHODOLOGY", "deepseek/deepseek-v4-pro")
    model_defense: str = os.getenv("MODEL_DEFENSE", ASTRA_MODEL)
    model_counter_review: str = os.getenv("MODEL_COUNTER_REVIEW", "").strip()
    model_arbiter: str = os.getenv("MODEL_ARBITER", "").strip()

    def ensure_directories(self) -> None:
        """Garante a existência de todos os diretórios locais de trabalho."""
        self.corpus_dir.mkdir(parents=True, exist_ok=True)
        self.drafts_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.templates_dir.mkdir(parents=True, exist_ok=True)

    def all_gemini_keys(self) -> list[str]:
        """Retorna todas as chaves Gemini configuradas (principal + extras) sem duplicatas."""
        chaves: list[str] = []
        bruto = [self.gemini_api_key or ""] + [
            item.strip() for item in re.split(r"[,;\n]+", self.gemini_api_keys_raw or "")
        ]
        for chave in bruto:
            limpa = chave.strip()
            if limpa and limpa not in chaves:
                chaves.append(limpa)
        return chaves

    @staticmethod
    def mask_secret(value: str | None) -> str:
        """Mascara segredos para exibição segura na interface."""
        limpa = (value or "").strip()
        if not limpa:
            return ""
        return f"****{limpa[-4:]}" if len(limpa) > 4 else "****"

    def save_provider_settings(self, updates: dict[str, str], env_path: Path | None = None) -> None:
        """Persiste chaves/modelos no .env e atualiza a configuração em memória."""
        alvo = env_path or (self.base_dir / ".env")
        linhas = alvo.read_text(encoding="utf-8").splitlines() if alvo.exists() else []
        pendentes = dict(updates)
        novas_linhas: list[str] = []
        for linha in linhas:
            if "=" in linha and not linha.lstrip().startswith("#"):
                chave = linha.split("=", 1)[0].strip()
                if chave in pendentes:
                    novas_linhas.append(f"{chave}={pendentes.pop(chave)}")
                    continue
            novas_linhas.append(linha)
        for chave, valor in pendentes.items():
            novas_linhas.append(f"{chave}={valor}")
        alvo.write_text("\n".join(novas_linhas) + "\n", encoding="utf-8")

        mapa_campos = {
            "GEMINI_API_KEY": "gemini_api_key",
            "GEMINI_API_KEYS": "gemini_api_keys_raw",
            "OPENROUTER_API_KEY": "openrouter_api_key",
            "FALLBACK_GPT_MODEL": "fallback_gpt_model",
            "FALLBACK_DEEPSEEK_MODEL": "fallback_deepseek_model",
            "LLM_PROVIDER": "llm_provider",
            "GEMINI_MODEL": "gemini_model",
            "GEMINI_THINKING_LEVEL": "gemini_thinking_level",
        }
        for env_key, valor in updates.items():
            os.environ[env_key] = valor
            attr = mapa_campos.get(env_key)
            if attr:
                setattr(self, attr, valor.lower() if env_key == "LLM_PROVIDER" else (valor or None if env_key in {"GEMINI_API_KEY", "OPENROUTER_API_KEY"} else valor))

config = PipelineConfig()
selected_models = ContextVar("selected_models", default=None)


def model_for(role: str) -> str:
    atual = selected_models.get() or {}
    if role in {"counter_review", "arbiter"} and role in atual:
        return atual[role]  # A escolha vazia desativa a configuração do ambiente.
    return atual.get(role) or getattr(config, f"model_{role}")


def modelos_banca(preferencias: dict[str, str] | None = None) -> tuple[str, str, str] | None:
    """Resolve os papéis no contexto da execução ou na seleção prestes a ser salva."""
    papeis = ("defense", "counter_review", "arbiter")
    if preferencias is None:
        modelos = tuple(model_for(k) for k in papeis)
    else:
        modelos = tuple(preferencias.get(k, getattr(config, f"model_{k}")) for k in papeis)
    if not any(modelos[1:]):
        return None
    if not all(isinstance(m, str) and re.fullmatch(r"[a-z0-9_-]+/[a-z0-9._-]+", m) for m in modelos):
        raise ValueError("Selecione contraparecerista e árbitro juntos ou desative ambos.")
    autores = {m.split("/", 1)[0] for m in modelos}
    if len(autores) != 3 or "openrouter" in autores:
        raise ValueError("Escolha três modelos de desenvolvedores diferentes para a banca.")
    return modelos
