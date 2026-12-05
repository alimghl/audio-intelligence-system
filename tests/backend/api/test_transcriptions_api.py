from collections.abc import Callable
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from backend.api import transcriptions
from backend.engines.fake import FakeTranscriber
from backend.pipeline.runner import process_job
from tests.backend.helpers import requires_ffmpeg, write_wav

pytestmark = requires_ffmpeg

Login = Callable[[str], dict[str, str]]


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> list[UUID]:
    """Capture jobs handed to the worker instead of sending them to Redis."""
    jobs: list[UUID] = []
    monkeypatch.setattr(transcriptions, "enqueue", jobs.append)
    return jobs


def _upload(api: TestClient, headers: dict[str, str], path: Path, **form: str):
    with path.open("rb") as fh:
        return api.post(
            "/v1/transcriptions", headers=headers, files={"file": (path.name, fh)}, data=form
        )


def test_upload_creates_a_queued_job(
    api: TestClient, login: Login, queued: list[UUID], tmp_path: Path
) -> None:
    headers = login("alice")

    r = _upload(api, headers, write_wav(tmp_path / "meeting.wav", 3), language="en")

    assert r.status_code == 202
    job_id = r.json()["job_id"]
    assert r.json()["status"] == "QUEUED"
    assert queued == [UUID(job_id)]

    detail = api.get(f"/v1/transcriptions/{job_id}", headers=headers).json()
    assert detail["filename"] == "meeting.wav"
    assert detail["duration_s"] == pytest.approx(3, abs=0.05)
    assert detail["owner"] == "alice"


def test_full_flow_from_upload_to_subtitles(
    api: TestClient, login: Login, queued: list[UUID], tmp_path: Path
) -> None:
    headers = login("alice")
    job_id = _upload(api, headers, write_wav(tmp_path / "talk.wav", 12)).json()["job_id"]

    process_job(queued[0], transcriber=FakeTranscriber(segment_s=5))

    detail = api.get(f"/v1/transcriptions/{job_id}", headers=headers).json()
    assert detail["status"] == "DONE"
    assert detail["progress"] == 1.0
    assert set(detail["stage_timings"]) == {
        "normalize",
        "split",
        "load_model",
        "transcribe",
        "postprocess",
        "save",
    }

    result = api.get(f"/v1/transcriptions/{job_id}/result", headers=headers).json()
    assert [(s["start"], s["end"]) for s in result["segments"]] == [(0, 5), (5, 10), (10, 12)]
    assert result["engine"]["name"] == "fake"

    srt = api.get(f"/v1/transcriptions/{job_id}/result?format=srt", headers=headers)
    assert srt.headers["content-type"].startswith("application/x-subrip")
    assert srt.text.startswith("1\n00:00:00,000 --> 00:00:05,000\n")

    audio = api.get(f"/v1/transcriptions/{job_id}/audio", headers=headers)
    assert audio.status_code == 200
    assert audio.content[:4] == b"RIFF"


def test_result_is_409_until_the_job_is_done(
    api: TestClient, login: Login, queued: list[UUID], tmp_path: Path
) -> None:
    headers = login("alice")
    job_id = _upload(api, headers, write_wav(tmp_path / "a.wav", 1)).json()["job_id"]

    r = api.get(f"/v1/transcriptions/{job_id}/result", headers=headers)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "conflict"


def test_users_only_see_their_own_jobs(
    api: TestClient, login: Login, queued: list[UUID], tmp_path: Path
) -> None:
    alice, bob, root = login("alice"), login("bob"), login("root")
    job_id = _upload(api, alice, write_wav(tmp_path / "private.wav", 1)).json()["job_id"]

    assert api.get("/v1/transcriptions", headers=bob).json()["items"] == []
    assert api.get(f"/v1/transcriptions/{job_id}", headers=bob).status_code == 404
    assert api.get(f"/v1/transcriptions/{job_id}/audio", headers=bob).status_code == 404

    admin_view = api.get("/v1/transcriptions", headers=root).json()["items"]
    assert [job["job_id"] for job in admin_view] == [job_id]


def test_unsupported_extension_is_rejected(
    api: TestClient, login: Login, queued: list[UUID], tmp_path: Path
) -> None:
    notes = tmp_path / "notes.txt"
    notes.write_text("not audio")

    r = _upload(api, login("alice"), notes)

    assert r.status_code == 415
    assert queued == []


def test_corrupt_audio_is_rejected_and_not_stored(
    api: TestClient, login: Login, queued: list[UUID], test_env: Path
) -> None:
    broken = test_env / "broken.mp3"
    broken.write_bytes(b"\x00" * 2048)

    r = _upload(api, login("alice"), broken)

    assert r.status_code == 422
    assert "audio" in r.json()["error"]["message"].lower()
    assert not any((test_env / "data" / "jobs").glob("*/*"))
    assert queued == []


def test_too_long_audio_is_rejected(
    make_client: Callable[..., TestClient], queued: list[UUID], tmp_path: Path
) -> None:
    with make_client(MAX_DURATION_S="1") as api:
        token = api.post(
            "/v1/auth/login", json={"username": "alice", "password": "alice-password"}
        ).json()["access_token"]
        r = _upload(api, {"Authorization": f"Bearer {token}"}, write_wav(tmp_path / "x.wav", 3))

    assert r.status_code == 422
    assert "limit" in r.json()["error"]["message"]


def test_queue_outage_marks_the_job_failed(
    api: TestClient, login: Login, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def broken_queue(_: UUID) -> None:
        raise ConnectionError("redis is down")

    monkeypatch.setattr(transcriptions, "enqueue", broken_queue)
    headers = login("alice")

    r = _upload(api, headers, write_wav(tmp_path / "a.wav", 1))

    assert r.status_code == 503
    jobs = api.get("/v1/transcriptions", headers=headers).json()["items"]
    assert [job["status"] for job in jobs] == ["FAILED"]


def test_signed_audio_link_works_without_headers_and_supports_seeking(
    api: TestClient, login: Login, queued: list[UUID], tmp_path: Path
) -> None:
    headers = login("alice")
    job_id = _upload(api, headers, write_wav(tmp_path / "a.wav", 2)).json()["job_id"]

    link = api.get(f"/v1/transcriptions/{job_id}/audio-link", headers=headers).json()
    full = api.get(link["url"])
    partial = api.get(link["url"], headers={"Range": "bytes=100-199"})

    assert full.status_code == 200
    assert full.headers["content-disposition"].startswith("inline")
    assert partial.status_code == 206
    assert partial.content == full.content[100:200]


def test_tampered_or_expired_audio_links_are_rejected(
    api: TestClient, login: Login, queued: list[UUID], tmp_path: Path
) -> None:
    headers = login("alice")
    job_id = _upload(api, headers, write_wav(tmp_path / "a.wav", 1)).json()["job_id"]
    url = api.get(f"/v1/transcriptions/{job_id}/audio-link", headers=headers).json()["url"]

    tampered = url[:-4] + ("0000" if not url.endswith("0000") else "1111")
    expired = f"/v1/media/{job_id}/audio?expires=1&signature=" + url.rsplit("=", 1)[1]

    assert api.get(tampered).status_code == 403
    assert api.get(expired).status_code == 403
    assert api.get(f"/v1/media/{job_id}/audio").status_code == 422
