from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_DEV_API_KEY = "change-me"
_DEV_AUTH_SECRET = "dev-only-secret-change-me-before-any-deployment"  # noqa: S105 - placeholder


class SeedUser(BaseModel):
    """A user created at startup if missing. Passwords are hashed before they are stored."""

    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.@-]+$")
    password: SecretStr = Field(min_length=8)
    role: Literal["user", "admin"] = "user"
    full_name: str | None = Field(default=None, max_length=128)


class Settings(BaseSettings):
    """All configuration comes from environment variables / .env (12-factor)."""

    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")

    # App
    app_env: Literal["local", "test", "prod"] = "local"
    log_level: str = "INFO"
    log_to_db: bool = True  # also store logs in the database for the admin log viewer
    log_retention_days: int = Field(default=14, ge=1)
    api_key: SecretStr = SecretStr(_DEV_API_KEY)
    data_dir: Path = Path("./data")
    cors_origins: Annotated[list[str], NoDecode] = []  # comma-separated in .env

    # Auth
    auth_secret: SecretStr = SecretStr(_DEV_AUTH_SECRET)
    auth_token_ttl_min: int = Field(default=720, ge=5)
    seed_users: list[SeedUser] = []  # JSON list in .env

    # Infra
    database_url: str = "postgresql+psycopg://app:app@localhost:5432/transcripts"
    redis_url: str = "redis://localhost:6379/0"

    # Speech-to-text
    stt_engine: Literal["faster_whisper", "openai_compatible", "fake"] = "faster_whisper"
    stt_model: str = "small"
    stt_device: Literal["auto", "cpu", "cuda"] = "auto"
    stt_compute_type: str = "auto"
    stt_batch_size: int = 4
    stt_api_base_url: str = "https://api.groq.com/openai/v1"
    stt_api_key: SecretStr | None = None
    hf_home: Path | None = None  # model cache shared by Docker and local runs

    # Audio pre-processing
    audio_preprocess: bool = True  # high-pass + loudness normalization before speech-to-text

    # Limits and chunking
    max_upload_mb: int = 500
    max_duration_s: int = 3 * 60 * 60
    job_chunk_s: int = Field(default=600, ge=60)  # target length of one piece of long audio
    job_chunk_search_s: int = Field(default=60, ge=0)  # how far a cut may move to find silence
    job_max_retries: int = 3

    # RAG
    embed_model: str = "BAAI/bge-small-en-v1.5"
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_api_key: SecretStr | None = None
    llm_model: str | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def _no_dev_secrets_in_prod(self) -> Self:
        if self.app_env == "prod":
            if self.api_key.get_secret_value() == _DEV_API_KEY:
                raise ValueError("API_KEY must be changed when APP_ENV=prod")
            if self.auth_secret.get_secret_value() == _DEV_AUTH_SECRET:
                raise ValueError("AUTH_SECRET must be set when APP_ENV=prod")
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key and self.llm_model)


@lru_cache
def get_settings() -> Settings:
    return Settings()
