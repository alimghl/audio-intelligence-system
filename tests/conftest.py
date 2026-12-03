from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from backend.config import get_settings
from backend.main import create_app

TEST_API_KEY = "test-key-123"


@pytest.fixture
def make_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., TestClient]]:
    """Build a fresh app with test settings. Extra env vars can be passed as keyword args."""

    def _make(**env: str) -> TestClient:
        monkeypatch.setenv("API_KEY", TEST_API_KEY)
        monkeypatch.setenv("APP_ENV", "test")
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        get_settings.cache_clear()
        return TestClient(create_app())

    yield _make
    get_settings.cache_clear()


@pytest.fixture
def client(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client()


@pytest.fixture
def auth() -> dict[str, str]:
    return {"X-API-Key": TEST_API_KEY}
