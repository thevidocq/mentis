"""Application settings, read from environment variables."""

from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Built-in secret for local development only: refused outside MENTIS_ENV=development/test.
DEV_SECRET_KEY = "dev-only-change-me"
# Values from .env.example that must be replaced before the first start.
PLACEHOLDER = "CHANGE_ME"
NON_PRODUCTION_ENVS = {"development", "dev", "test"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MENTIS_", env_file=".env", extra="ignore")

    # "production" (default) refuses placeholder secrets at startup; "development" and "test" allow them.
    env: str = "production"

    # Database URL, e.g. postgresql+psycopg://user:pass@postgres:5432/mentis
    database_url: str = "sqlite:///./mentis-dev.db"

    # Secret used to sign short-lived MFA challenge tokens. Must be long and random in production.
    secret_key: str = Field(default=DEV_SECRET_KEY, min_length=16)
    # Key rotation: previous MENTIS_SECRET_KEY values, comma separated. Stored secrets encrypted with
    # them still decrypt (and are re-encrypted with the current key when saved again).
    secret_key_previous: str = ""

    # Session cookie settings.
    session_cookie_name: str = "mentis_session"
    session_ttl_hours: int = 12
    # Set to False only for local HTTP testing; behind HTTPS keep True.
    cookie_secure: bool = True
    # First Super Admin from the browser. Off: use `python -m app.cli create-admin` on the server.
    web_setup: bool = False
    # Interactive API documentation at /api/docs (development only).
    api_docs: bool = False

    # MFA challenge lifetime (between password check and TOTP code).
    mfa_challenge_ttl_seconds: int = 300

    # Requests per minute per client IP to the endpoints usable without a session (sign-in, 2FA,
    # password reset, invitations, setup). 0 turns the limit off.
    auth_rate_per_minute: int = 30
    # Per signed-in user, per minute: chat questions, integration Test / Try a lookup, document exports.
    chat_rate_per_minute: int = 30
    lookup_rate_per_minute: int = 20
    export_rate_per_minute: int = 10

    # Login lockout.
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    # Issuer name shown in authenticator apps.
    totp_issuer: str = "Mentis"

    # Object storage (MinIO) for original documents and page images.
    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "mentis"
    minio_secret_key: str = "change-me"
    minio_bucket: str = "mentis-documents"
    minio_secure: bool = False

    # Job queue (Redis) for the ingestion worker.
    redis_url: str = "redis://redis:6379/0"

    # Upload limits.
    max_upload_mb: int = 50
    # Download all documents as a ZIP: originals are capped (the ZIP is built in /tmp, a tmpfs).
    export_max_mb: int = 300
    # Uncompressed size limit for DOCX/PPTX/XLSX (zip containers), against zip bombs.
    max_unzipped_mb: int = 300
    # Parsing limits per version.
    max_pages: int = 1000
    ingest_timeout_seconds: int = 1800

    # Vector database.
    qdrant_url: str = "http://qdrant:6333"
    qdrant_api_key: str | None = None

    # Embeddings: any OpenAI-compatible /embeddings endpoint (TEI, Ollama, vLLM, OpenAI).
    # These are the defaults; the Super Admin can change them in the panel.
    embedding_url: str = "http://embeddings/v1"
    embedding_model: str = "BAAI/bge-m3"
    embedding_api_key: str | None = None
    # Comma-separated origins (https://host[:port]) the embedding service may be moved to from the
    # admin page; empty = any. Every document and question is sent there, so pin it in production.
    embedding_allowed_urls: str = ""
    embedding_batch_size: int = 16  # texts per request to the embedding service: lower = less memory on small hosts
    # Texts per request for Reprocess (answers keep running meanwhile): small, so a chat question waits for one small batch
    # at most, not for a whole document (on a CPU embedding service a batch of 16 takes ~20-30 s).
    embedding_background_batch_size: int = 2
    embedding_timeout_seconds: int = 120

    # Chat retrieval: passages sent to the LLM and the minimum similarity to keep one.
    # Reranker (cross-encoder, services/reranker): reads each candidate passage together with the
    # question and reorders them. Empty URL = off (the hybrid search order is used as is).
    reranker_url: str = ""
    reranker_candidates: int = 30       # passages of the hybrid search it reads per question
    reranker_timeout_seconds: int = 60  # a slow CPU; on timeout the hybrid order is used
    chat_passages: int = 8
    chat_min_score: float = 0.3
    # Linked passages (services/linking): passages of other documents that name the host, address or
    # code the best passages give for the question's subject. Added after the `chat_passages`; 0 = off.
    chat_linked_passages: int = 2
    # Languages an answer may be written in (services/language): the question's is identified among them
    # and given to the model. Codes: it, en, fr, de, es, pt, nl, pl, ro, cs, sv, da, fi, el, hu, tr, ru, uk.
    answer_languages: str = "it,en,fr,de,es,pt,nl"

    # Base URL users open in the browser; used to build invitation links.
    public_url: str = "http://localhost"
    invitation_ttl_hours: int = 72
    chat_share_days: int = 30                     # a shared chat link expires after this
    password_reset_ttl_minutes: int = 60          # link emailed from the sign-in page
    password_reset_admin_ttl_hours: int = 24      # link created by an admin

    @model_validator(mode="after")
    def _refuse_placeholder_secrets(self) -> "Settings":
        problems = insecure_settings(self)
        if problems:
            raise ValueError(
                "Refusing to start with insecure settings: " + "; ".join(problems)
                + ". Generate values with: openssl rand -hex 32 (see INSTALL.md)."
                + " For local development only, set MENTIS_ENV=development."
            )
        return self


def _url_password(url: str) -> str | None:
    try:
        return urlsplit(url).password
    except ValueError:
        return None


def insecure_settings(s: Settings) -> list[str]:
    """Secrets that are unset or still the shipped placeholders (empty outside production)."""
    if s.env.strip().lower() in NON_PRODUCTION_ENVS:
        return []
    problems = []
    if s.secret_key == DEV_SECRET_KEY:
        problems.append("MENTIS_SECRET_KEY is not set (built-in development value)")
    candidates = {
        "MENTIS_SECRET_KEY": s.secret_key,
        "MINIO_ROOT_PASSWORD": s.minio_secret_key,
        "QDRANT_API_KEY": s.qdrant_api_key or "",
        "POSTGRES_PASSWORD": _url_password(s.database_url) or "",
        "REDIS_PASSWORD": _url_password(s.redis_url) or "",
    }
    problems += [f"{name} is still the {PLACEHOLDER} placeholder" for name, value in candidates.items() if PLACEHOLDER in value]
    return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
