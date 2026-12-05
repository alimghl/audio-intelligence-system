from collections.abc import Callable
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from backend.api import transcriptions
from tests.backend.helpers import requires_ffmpeg, write_wav

Login = Callable[[str], dict[str, str]]


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> list[UUID]:
    jobs: list[UUID] = []
    monkeypatch.setattr(transcriptions, "enqueue", jobs.append)
    return jobs


def test_regular_users_cannot_read_the_overview(api: TestClient, login: Login) -> None:
    response = api.get("/v1/admin/overview", headers=login("alice"))

    assert response.status_code == 403


def test_overview_requires_credentials(api: TestClient) -> None:
    assert api.get("/v1/admin/overview").status_code == 401


@requires_ffmpeg
def test_admin_sees_usage_per_user(
    api: TestClient, login: Login, queued: list[UUID], tmp_path: Path
) -> None:
    for name, who in (("a.wav", "alice"), ("b.wav", "alice"), ("c.wav", "bob")):
        with write_wav(tmp_path / name, 2).open("rb") as fh:
            api.post("/v1/transcriptions", headers=login(who), files={"file": (name, fh)})

    admin = login("root")
    data = api.get("/v1/admin/overview", headers=admin).json()
    listed = api.get("/v1/transcriptions", headers=admin).json()["items"]

    assert data["users"] == 3
    assert data["jobs"] == 3
    assert data["active"] == 3
    assert len(data["daily"]) == 14
    assert data["daily"][-1]["jobs"] == 3
    by_user = {row["username"]: row for row in data["per_user"]}
    assert by_user["alice"]["jobs"] == 2
    assert by_user["alice"]["full_name"] == "Alice"
    assert by_user["bob"]["jobs"] == 1
    assert by_user["root"]["jobs"] == 0
    assert {job["owner"] for job in listed} == {"alice", "bob"}
    assert {job["owner_name"] for job in listed} == {"Alice", None}
