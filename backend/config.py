from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables / .env (12-factor)."""

    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")

    # App
    app_env: Literal["local", "test", "prod"] = "local"
    log_level: str = "INFO"
    api_key: SecretStr = SecretStr("change-me")
    data_dir: Path = Path("./data")
    cors_origins: Annotated[list[str], NoDecode] = []  # comma-separated in .env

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

    # Limits and chunking
    max_upload_mb: int = 500
    max_duration_s: int = 3 * 60 * 60
    job_chunk_s: int = 600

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

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key and self.llm_model)


@lru_cache
def get_settings() -> Settings:
    return Settings()
