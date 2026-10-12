"""Application configuration.

Every tunable lives here and is read from environment variables (or `.env`). Nested groups
use a double underscore, for example `RAG__TOP_K=8`. No other module reads the environment.
"""

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The width of the `chunks.embedding` column. Changing it needs a migration and a full re-index.
EMBEDDING_DIMENSIONS = 384


class ChunkingSettings(BaseModel):
    """Sizes are in approximate tokens (see `verity.ingestion.tokens`)."""

    strategy: Literal["recursive", "fixed"] = "recursive"
    # The default local model reads at most 256 word pieces, so larger chunks would be
    # silently truncated before embedding. Raise this only with a longer-context model.
    chunk_size: int = Field(default=200, ge=40, le=2000)
    chunk_overlap: int = Field(default=40, ge=0, le=500)

    @model_validator(mode="after")
    def overlap_smaller_than_size(self) -> Self:
        if self.chunk_overlap * 2 > self.chunk_size:
            raise ValueError("chunk_overlap must be at most half of chunk_size")
        return self


class RagSettings(BaseModel):
    mode: Literal["hybrid", "semantic", "lexical"] = "hybrid"
    # Passages fetched from each retriever before fusion.
    candidates: int = Field(default=30, ge=1, le=200)
    # Passages that reach the model.
    top_k: int = Field(default=6, ge=1, le=30)
    # Minimum cosine similarity. A question is only answered when at least one passage clears it.
    similarity_threshold: float = Field(default=0.25, ge=0, le=1)
    rrf_k: int = Field(default=60, ge=1)
    semantic_weight: float = Field(default=1.0, ge=0)
    # Low on purpose. Full-text search matches any shared word, so on questions phrased unlike the
    # document it is often wrong. This is enough for exact codes to win. See EVALUATION.md.
    lexical_weight: float = Field(default=0.3, ge=0)
    reranker: Literal["none", "sentence", "cross_encoder"] = "sentence"
    rerank_candidates: int = Field(default=20, ge=1, le=100)
    cross_encoder_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    max_context_tokens: int = Field(default=2400, ge=100, le=100_000)
    # Earlier turns given to the model for follow-up questions.
    history_turns: int = Field(default=4, ge=0, le=20)
    # Share of a cited sentence's key terms that must appear in the cited passage.
    citation_support_threshold: float = Field(default=0.35, ge=0, le=1)


class DemoSettings(BaseModel):
    """A public demonstration where anyone gets a private, short-lived workspace.

    The daily limits count questions, not money, because a cancelled answer is billed by the
    provider without its usage ever being reported. Together with `llm_max_output_tokens` they
    bound what a day can cost.
    """

    enabled: bool = False
    # A guest's workspace and files are deleted once they are this old.
    lifetime_hours: int = Field(default=24, ge=1)
    questions_per_day: int = Field(default=100, ge=1)
    questions_per_address_per_day: int = Field(default=20, ge=1)
    # Uploads and re-indexing together, for one guest.
    uploads_per_day: int = Field(default=5, ge=0)
    guests_per_day: int = Field(default=300, ge=1)
    guests_per_address_per_hour: int = Field(default=10, ge=1)
    # Sample documents copied into every new workspace.
    documents_path: Path = Path("./evaluation/corpus")
    # Their vectors, written by `python -m verity.services.demo`. Without it they are embedded
    # for each guest.
    vectors_path: Path | None = None


# What each answer provider uses for the settings that were left out. The two free ones cost nothing
# per token, so the cost estimate is zero.
_LLM_DEFAULTS: dict[str, dict[str, Any]] = {
    "ollama": {
        "llm_model": "verity-qwen3.5",
        "llm_reasoning_effort": "none",
        "llm_max_output_tokens": 1500,
        # Without a graphics processor, reading the passages alone can take minutes.
        "llm_timeout_seconds": 600,
        "llm_input_cost_per_mtok": 0,
        "llm_output_cost_per_mtok": 0,
    },
    "groq": {
        "llm_model": "openai/gpt-oss-120b",
        # Each model has its own daily limit, so this one takes over when the first runs out.
        "llm_fallback_model": "openai/gpt-oss-20b",
        "llm_reasoning_effort": "low",
        # Free use is limited in tokens a minute and a day.
        "llm_max_output_tokens": 1500,
        "llm_input_cost_per_mtok": 0,
        "llm_output_cost_per_mtok": 0,
    },
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_nested_delimiter="__", extra="ignore", env_ignore_empty=True
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    log_json: bool = True

    # The application role. It must not own the tables or be a superuser, otherwise
    # PostgreSQL skips row-level security. Migrations use the owner role.
    database_url: str = "postgresql+psycopg://verity_app:verity_app@localhost:5432/verity"
    migration_database_url: str | None = None
    db_pool_size: int = 10
    redis_url: str = "redis://localhost:6379/0"

    # Browser-facing origin. Used for the CSRF origin check and invitation links.
    public_origin: str = "http://localhost:3000"
    session_cookie_name: str = "verity_session"
    session_ttl_hours: int = Field(default=12, ge=1)
    session_absolute_ttl_hours: int = Field(default=24 * 7, ge=1)
    invitation_ttl_hours: int = Field(default=72, ge=1)
    registration_enabled: bool = True
    # Set when the API has a public address of its own but only the web application may use it.
    # Requests must then carry this value, and the web application names the caller's address.
    proxy_secret: SecretStr | None = None
    # Reverse proxies in front of the API whose X-Forwarded-For entry can be trusted.
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)

    storage_backend: Literal["local", "s3"] = "local"
    storage_local_path: Path = Path("./data/files")
    s3_bucket: str | None = None
    s3_region: str | None = None
    s3_endpoint_url: str | None = None

    max_upload_bytes: int = Field(default=25 * 1024 * 1024, ge=1024)
    max_document_pages: int = 1000
    max_document_characters: int = 5_000_000

    embedding_provider: Literal["local", "openai"] = "local"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    # Directory holding a pre-downloaded ONNX model. Without it the model is fetched on first use.
    embedding_model_path: Path | None = None
    embedding_batch_size: int = Field(default=64, ge=1, le=2048)

    # `ollama` runs an open model on this machine and `groq` an open model on Groq's servers.
    # `extractive` quotes the best sentences and calls no model. It is an explicit development
    # mode and the interface labels every answer it produces.
    llm_provider: Literal["openai", "ollama", "groq", "extractive"] = "openai"
    openai_api_key: SecretStr | None = None
    openai_base_url: str | None = None
    ollama_base_url: str = "http://localhost:11434/v1"
    groq_api_key: SecretStr | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    # The defaults from here on are for OpenAI. `_LLM_DEFAULTS` has those of the other providers.
    llm_model: str = "gpt-6.1-terra"
    # Asked when the first model refuses or fails before it has written anything.
    llm_fallback_model: str | None = None
    # Includes the hidden reasoning of models that reason, so it is well above a typical answer.
    llm_max_output_tokens: int = Field(default=4000, ge=50)
    llm_temperature: float | None = None
    llm_reasoning_effort: Literal["none", "minimal", "low", "medium", "high"] | None = None
    llm_timeout_seconds: float = 60
    # USD per million tokens, used only for the cost estimate in analytics.
    llm_input_cost_per_mtok: float = 1.00
    llm_output_cost_per_mtok: float = 5.00
    embedding_cost_per_mtok: float = 0.02

    rate_limit_login_per_minute: int = 10
    rate_limit_register_per_hour: int = 20
    rate_limit_questions_per_minute: int = 20
    rate_limit_uploads_per_minute: int = 30
    rate_limit_requests_per_minute: int = 600

    # `thread` runs jobs inside the API process, for a single small server without a worker. The
    # time limit for hostile files then does not apply, so keep the document limits low.
    job_runner: Literal["celery", "thread"] = "celery"
    # A document that is still waiting or processing after this long is queued again.
    stale_job_minutes: int = Field(default=30, ge=1)

    demo: DemoSettings = DemoSettings()
    chunking: ChunkingSettings = ChunkingSettings()
    rag: RagSettings = RagSettings()

    @model_validator(mode="before")
    @classmethod
    def fill_llm_defaults(cls, values: dict[str, Any]) -> dict[str, Any]:
        return _LLM_DEFAULTS.get(values.get("llm_provider", ""), {}) | values

    @field_validator("public_origin")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @model_validator(mode="after")
    def check_production(self) -> Self:
        if self.storage_backend == "s3" and not self.s3_bucket:
            raise ValueError("S3_BUCKET is required when STORAGE_BACKEND=s3")
        if self.demo.enabled and self.registration_enabled:
            raise ValueError("DEMO__ENABLED needs REGISTRATION_ENABLED=false")
        if self.environment == "production":
            if not self.public_origin.startswith("https://"):
                raise ValueError("PUBLIC_ORIGIN must use https in production")
            if self.llm_provider == "extractive":
                raise ValueError("LLM_PROVIDER=extractive is a development mode")
        return self

    @property
    def llm_ready(self) -> bool:
        """Whether the chosen provider has the key it needs."""
        match self.llm_provider:
            case "openai":
                return self.openai_api_key is not None
            case "groq":
                return self.groq_api_key is not None
            case _:
                return True

    @property
    def secure_cookies(self) -> bool:
        return self.public_origin.startswith("https://")


@lru_cache
def get_settings() -> Settings:
    return Settings()
