"""Fixtures for backend tests: an isolated app with SQLite, a temp data folder and the fake engine.

Nothing here needs PostgreSQL, Redis, a model download or network access, so the suite runs
the same on a laptop and in CI.
"""

import json
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import get_settings
from backend.db.session import reset_engine
from backend.engines.factory import get_transcriber
from backend.main import create_app

TEST_API_KEY = "test-key-123"
TEST_USERS = [
    {"username": "alice", "password": "alice-password", "role": "user", "full_name": "Alice"},
    {"username": "bob", "password": "bob-password", "role": "user"},
    {"username": "root", "password": "root-password", "role": "admin"},
]


def _reset_caches() -> None:
    get_settings.cache_clear()
    get_transcriber.cache_clear()
    reset_engine()


@pytest.fixture
def test_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    """Isolated settings: SQLite database and data folder in tmp_path, fake STT engine."""
    env = {
        "API_KEY": TEST_API_KEY,
        "APP_ENV": "test",
        "DATABASE_URL": f"sqlite:///{tmp_path / 'test.db'}",
        "DATA_DIR": str(tmp_path / "data"),
        "STT_ENGINE": "fake",
        "LOG_TO_DB": "false",  # tests opt in to the database log sink explicitly
        "SEED_USERS": json.dumps(TEST_USERS),
        "AUTH_SECRET": "test-secret-that-is-long-enough-for-hs256",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    _reset_caches()
    yield tmp_path
    _reset_caches()


@pytest.fixture
def make_client(test_env: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., TestClient]:
    """Build a fresh app with test settings. Extra env vars can be passed as keyword args."""

    def _make(**env: str) -> TestClient:
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        _reset_caches()
        return TestClient(create_app())

    return _make


@pytest.fixture
def client(make_client: Callable[..., TestClient]) -> TestClient:
    """App without startup hooks: no database. Enough for middleware and auth tests."""
    return make_client()


@pytest.fixture
def api(make_client: Callable[..., TestClient]) -> Iterator[TestClient]:
    """App with startup hooks: tables created and test users seeded."""
    with make_client() as test_client:
        yield test_client


@pytest.fixture
def auth() -> dict[str, str]:
    return {"X-API-Key": TEST_API_KEY}


@pytest.fixture
def login(api: TestClient) -> Callable[[str], dict[str, str]]:
    """Sign in as one of TEST_USERS and return the Authorization header."""

    def _login(username: str) -> dict[str, str]:
        password = next(u["password"] for u in TEST_USERS if u["username"] == username)
        response = api.post("/v1/auth/login", json={"username": username, "password": password})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return _login
