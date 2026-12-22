import os
import secrets
from typing import Optional, ClassVar
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict, DotEnvSettingsSource
from dotenv import find_dotenv
import logging

# Load .env from the root directory
# load_dotenv(find_dotenv()) # REMOVED - Rely on Pydantic model_config

DEPLOYMENT_MODES = frozenset({"public", "internal"})


class Settings(BaseSettings):
    """Application settings loaded from environment variables using pydantic-settings."""
    
    # API Keys
    groq_api_key: str = Field(default=os.getenv("GROQ_API_KEY", ""))
    gemini_api_key: str = Field(default=os.getenv("GOOGLE_GEMINI_API_KEY", ""))
    cohere_api_key: str = Field(default=os.getenv("COHERE_API_KEY", ""))
    openrouter_api_key: str = Field(default=os.getenv("OPENROUTER_API_KEY", ""))
    # Free-tier defaults keep dying: llama-3.3-8b:free was delisted (2026-08-27),
    # then gemma-4-31b-it:free was blocked by our OpenRouter account data policy;
    # free endpoints may train on prompts, which the policy excludes (404 "no
    # endpoints", found by evals/chat_smoke.py 2026-09-01). Paid qwen3.8-27b has
    # ~10 hosts, passes the policy, and won the chat smoke on answer quality.
    openrouter_default_model: str = Field(default=os.getenv("OPENROUTER_DEFAULT_MODEL", "qwen/qwen3.8-27b"))
    openrouter_base_url: str = Field(default=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"))
    openrouter_timeout: float = Field(default=float(os.getenv("OPENROUTER_TIMEOUT", "60.0")))
    openrouter_max_retries: int = Field(default=int(os.getenv("OPENROUTER_MAX_RETRIES", "3")))
    openrouter_backoff_factor: float = Field(default=float(os.getenv("OPENROUTER_BACKOFF_FACTOR", "0.8")))
    # Toggle to enable OpenRouter usage for assistant queries (keeps behavior dynamic)
    openrouter_enabled: bool = Field(default=os.getenv("OPENROUTER_ENABLED", "false").lower() == "true")
    
    # Google Custom Search keys (used by web_search_service)
    google_api_key: str = Field(default=os.getenv("GOOGLE_API_KEY", ""))
    google_cse_id: str = Field(default=os.getenv("GOOGLE_CSE_ID", ""))
    
    # Meta Llama Configuration
    meta_llama_enabled: bool = Field(default=os.getenv("META_LLAMA_ENABLED", "false").lower() == "true")
    meta_llama_model: str = Field(default=os.getenv("META_LLAMA_MODEL", "meta-llama/llama-4-maverick-17b-128e-instruct"))
    meta_llama_timeout: float = Field(default=float(os.getenv("META_LLAMA_TIMEOUT", "30.0")))
    meta_llama_api_key: str = Field(default=os.getenv("META_LLAMA_API_KEY", ""))
    
    # Anthropic (Claude) — benchmark reference / final fallback tier (spec §4.3)
    anthropic_enabled: bool = Field(default=os.getenv("ANTHROPIC_ENABLED", "true").lower() == "true")
    anthropic_api_key: str = Field(default=os.getenv("ANTHROPIC_API_KEY", ""))
    anthropic_model: str = Field(default=os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5"))

    # Local chat tier (qwen3:8b on the existing Ollama box; spec §4.3-4.4)
    ollama_chat_enabled: bool = Field(default=os.getenv("OLLAMA_CHAT_ENABLED", "true").lower() == "true")
    ollama_chat_model: str = Field(default=os.getenv("OLLAMA_CHAT_MODEL", "qwen3:8b"))
    ollama_chat_timeout: float = Field(default=float(os.getenv("OLLAMA_CHAT_TIMEOUT", "20.0")))
    # Context window requested from Ollama, in tokens. 0 = the server's default.
    # A local-only install should set 8192: a long resume plus its JSON answer
    # does not fit in Ollama's default window.
    ollama_num_ctx: int = Field(default=int(os.getenv("OLLAMA_NUM_CTX", "0")))
    # Wall-clock budget for one assistant turn across every tier and tool
    # (services/tool_loop.py). Keep it under nginx's 300s proxy_read_timeout.
    assistant_turn_budget_s: float = Field(default=float(os.getenv("ASSISTANT_TURN_BUDGET_S", "90")))

    # Provider chain order (comma-separated; unknown/unconfigured names are skipped)
    llm_provider_order: str = Field(default=os.getenv("LLM_PROVIDER_ORDER", "ollama,openrouter,anthropic"))
    # Per-task chain override (ADR 0002): resume parsing is low-volume and
    # schema-critical, so it routes to the eval winner first instead of the
    # local tier; chat and everything else stay local-first (ADR 0001). An
    # entry may pin a model (`openrouter:google/gemini-2.5-flash-lite`) — the
    # same spec syntax as `evals/run_eval.py --providers`. Any other task_type
    # becomes routable by adding `llm_provider_order_<task_type>`.
    # gemini-3.1-flash-lite replaced gemini-2.5-flash-lite in December 2026:
    # the older model has no zero-data-retention endpoint on OpenRouter, so an
    # account that allows only such endpoints gets HTTP 404 on every call and
    # the chain falls through to the local tier (ADR 0002, amendment).
    llm_provider_order_resume_parsing: str = Field(
        default=os.getenv(
            "LLM_PROVIDER_ORDER_RESUME_PARSING",
            "openrouter:google/gemini-3.1-flash-lite,anthropic,ollama",
        )
    )
    # Scans, photos and screenshots: send the page image to the hosted parsing
    # model to be read, with OCR as a second reader (image_reading.py). Images
    # only ever go to a hosted provider already in the parsing chain above and
    # never to Ollama, so a local-only install sends none whatever this says.
    # Set false to read pictures with OCR alone.
    image_reading_enabled: bool = Field(default=os.getenv("IMAGE_READING_ENABLED", "true").lower() == "true")
    # ATS Phase E job description drafts. Empty means the default chain.
    llm_provider_order_job_description: str = Field(
        default=os.getenv("LLM_PROVIDER_ORDER_JOB_DESCRIPTION", "")
    )
    # Track 2 Phase 6 feedback summaries. Empty means the default chain, so a
    # private deployment keeps them on the local model.
    llm_provider_order_feedback_summary: str = Field(
        default=os.getenv("LLM_PROVIDER_ORDER_FEEDBACK_SUMMARY", "")
    )
    
    # Database settings
    postgres_conn: str = Field(
        default="postgresql://user:password@localhost:5432/ats_db",
        env=["POSTGRES_CONN", "DATABASE_URL"]
    )

    # Embeddings (Ollama over the existing Cloudflare tunnel; spec §4.2)
    ollama_base_url: str = Field(default=os.getenv("OLLAMA_BASE_URL", "https://ollama.sentienttrader.ai"))
    ollama_embed_model: str = Field(default=os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text"))
    ollama_embed_timeout: float = Field(default=float(os.getenv("OLLAMA_EMBED_TIMEOUT", "20.0")))
    
    # Redis settings
    redis_host: str = Field(default=os.getenv("REDIS_HOST", "localhost"))
    redis_port: int = Field(default=int(os.getenv("REDIS_PORT", "6379")))
    redis_password: Optional[str] = Field(default=os.getenv("REDIS_PASSWORD", None))
    # Logical database index. Production shares a Redis server with another
    # system that owns db 0, so this MUST be honored wherever a client is built.
    redis_db: int = Field(default=int(os.getenv("REDIS_DB", "0")))

    # Demo abuse cap: parses per IP per day on the public parse endpoints.
    # The per-minute rate limit lives in nginx; this bounds the daily total.
    parse_daily_limit: int = Field(default=int(os.getenv("PARSE_DAILY_LIMIT", "20")))
    
    # MinIO settings
    minio_endpoint: str = Field(default=os.getenv("MINIO_ENDPOINT", "localhost:9000"))
    minio_access_key: str = Field(default=os.getenv("MINIO_ACCESS_KEY", "minioadmin"))
    minio_secret_key: str = Field(default=os.getenv("MINIO_SECRET_KEY", "minioadmin"))
    
    # Application settings
    api_version: str = Field(default=os.getenv("API_VERSION", "v1"))
    enable_swagger: bool = Field(default=os.getenv("ENABLE_SWAGGER", "true").lower() == "true")

    # Auth (spec §2). No JWT_SECRET in the environment means a fresh random
    # secret per process: every token dies on restart, which is inconvenient but
    # never insecure. A shipped default would be the opposite trade.
    jwt_secret: str = Field(
        default_factory=lambda: os.getenv("JWT_SECRET") or secrets.token_urlsafe(48)
    )
    jwt_algorithm: str = Field(default=os.getenv("JWT_ALGORITHM", "HS256"))
    jwt_expiry_hours: int = Field(default=int(os.getenv("JWT_EXPIRY_HOURS", "24")))
    demo_user_email: str = Field(default=os.getenv("DEMO_USER_EMAIL", "demo@recruitiq.local"))
    # `public` (default) is the portfolio demo: a visitor is signed in as the
    # read-only demo account and every read answers anonymously. `internal` is
    # a company install holding real candidates: no demo login, demo tokens are
    # refused, and every route outside INTERNAL_ANONYMOUS_PATHS needs a staff
    # session. The web app reads the same variable for its copy and redirects.
    deployment_mode: str = Field(default=os.getenv("DEPLOYMENT_MODE", "public"))
    # Candidate retention window in days (pilot plan Track 1 #6). 0 or unset
    # means off. scripts/retention.py erases candidates inactive for longer,
    # and only in internal mode; see backend/services/retention_service.py.
    retention_days: int = Field(default=int(os.getenv("RETENTION_DAYS", "0") or 0))

    # Outbound email (ATS Phase E). No host or no from address means "no
    # transport": the composer offers the finished text to copy instead of
    # sending. Real values live in /etc/recruitiq/env on the droplet, never
    # in git.
    smtp_host: str = Field(default=os.getenv("SMTP_HOST", ""))
    smtp_port: int = Field(default=int(os.getenv("SMTP_PORT", "587")))
    smtp_username: str = Field(default=os.getenv("SMTP_USERNAME", ""))
    smtp_password: str = Field(default=os.getenv("SMTP_PASSWORD", ""))
    smtp_from: str = Field(default=os.getenv("SMTP_FROM", ""))
    smtp_starttls: bool = Field(default=os.getenv("SMTP_STARTTLS", "true").lower() == "true")
    # Where candidate-facing links point. Status links in email are built
    # from this, never from a request's Host header.
    public_app_url: str = Field(default=os.getenv("PUBLIC_APP_URL", "http://localhost:3000"))
    
    # Resume parser settings
    LLM_VALIDATE_ADDRESSES: bool = Field(default=os.getenv("LLM_VALIDATE_ADDRESSES", "false").lower() == "true")
    # Experience extraction behavior
    # If true, prefer clean, model-native experience data without heuristic merges
    EXPERIENCE_CLEAN_MODE: bool = Field(default=os.getenv("EXPERIENCE_CLEAN_MODE", "true").lower() == "true")
    # If true, disable any resume/person specific heuristics (e.g., special pattern tweaks)
    DISABLE_RESUME_SPECIFIC_HEURISTICS: bool = Field(default=os.getenv("DISABLE_RESUME_SPECIFIC_HEURISTICS", "true").lower() == "true")
    # Optional: allow merging LLM and regex experience when clean mode is off
    ENABLE_EXPERIENCE_FALLBACK_MERGE: bool = Field(default=os.getenv("ENABLE_EXPERIENCE_FALLBACK_MERGE", "false").lower() == "true")
    
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        # `.env` files have lowest priority
        env_file=find_dotenv(),
        env_file_encoding='utf-8',
        extra='ignore'  # Ignore extra fields from .env
    )

    @field_validator("deployment_mode")
    @classmethod
    def _check_deployment_mode(cls, value: str) -> str:
        mode = (value or "public").strip().lower()
        if mode not in DEPLOYMENT_MODES:
            raise ValueError(
                f"DEPLOYMENT_MODE must be one of {sorted(DEPLOYMENT_MODES)}, got {value!r}"
            )
        return mode

    @property
    def is_internal(self) -> bool:
        return self.deployment_mode == "internal"


# Singleton instance of settings
_settings = None

def get_settings():
    """Return a singleton instance of Settings"""
    global _settings
    if _settings is None:
        env_path = find_dotenv()
        logging.info(f"Loading Settings from .env: '{env_path or 'not found'}'")
        _settings = Settings()
    return _settings
