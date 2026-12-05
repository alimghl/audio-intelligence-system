import pytest

from backend.config import Settings


def test_cors_origins_parsed_from_comma_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://a.com, http://b.com,")
    assert Settings().cors_origins == ["http://a.com", "http://b.com"]


def test_empty_optional_keys_become_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "")
    settings = Settings(_env_file=None)  # ignore a developer's own .env
    assert settings.llm_api_key is None
    assert settings.llm_enabled is False


def test_invalid_engine_fails_at_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STT_ENGINE", "not-a-real-engine")
    with pytest.raises(ValueError):
        Settings()
