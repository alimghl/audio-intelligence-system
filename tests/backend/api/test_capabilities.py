"""Capabilities: the UI and the upload endpoint must agree on what the speech model accepts."""

from collections.abc import Callable
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from backend.api import transcriptions
from backend.config import Settings
from backend.engines import capabilities
from backend.engines.capabilities import (
    EngineCapabilities,
    effective_capabilities,
    whisper_capabilities,
)
from backend.pipeline.audio import SUPPORTED_EXTENSIONS
from tests.backend.helpers import requires_ffmpeg, write_wav

MakeClient = Callable[..., TestClient]


def test_multilingual_whisper_accepts_many_languages_and_detects() -> None:
    caps = whisper_capabilities("small")

    assert len(caps.languages) >= 90
    assert caps.languages["hi"] == "Hindi"
    assert caps.auto_detect


def test_english_only_models_say_so() -> None:
    caps = whisper_capabilities("small.en")

    assert caps.languages == {"en": "English"}
    assert not caps.auto_detect


def test_video_containers_are_not_accepted() -> None:
    assert ".mp4" not in SUPPORTED_EXTENSIONS
    assert ".mp3" in SUPPORTED_EXTENSIONS
    assert ".wav" in SUPPORTED_EXTENSIONS


def test_effective_limits_take_the_stricter_of_engine_and_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    strict = EngineCapabilities(
        languages={"en": "English"},
        formats=frozenset({".wav", ".mp3"}),
        max_duration_s=600,
        max_upload_mb=25,
    )
    monkeypatch.setattr(capabilities, "engine_capabilities", lambda _settings: strict)

    caps = effective_capabilities(Settings(max_upload_mb=500, max_duration_s=10_800))

    assert caps.formats == {".wav", ".mp3"}
    assert caps.max_duration_s == 600  # the engine's limit is lower than the service's
    assert caps.max_upload_mb == 25


def test_service_limits_apply_when_the_engine_has_none() -> None:
    caps = effective_capabilities(Settings(stt_engine="fake", max_upload_mb=100))

    assert caps.max_upload_mb == 100
    assert caps.formats == SUPPORTED_EXTENSIONS


def test_capabilities_need_no_model_to_be_loaded() -> None:
    caps = effective_capabilities(Settings(stt_engine="faster_whisper", stt_model="large-v3"))

    assert caps.model == "large-v3"
    assert "hi" in caps.languages


# ---------- API ----------


def test_capabilities_endpoint_requires_credentials(api: TestClient) -> None:
    assert api.get("/v1/capabilities").status_code == 401


def test_capabilities_endpoint_describes_the_deployment(
    api: TestClient, auth: dict[str, str]
) -> None:
    body = api.get("/v1/capabilities", headers=auth).json()

    assert body["engine"] == "fake"
    assert ".mp3" in body["formats"]
    assert ".mp4" not in body["formats"]
    assert {"code": "hi", "name": "Hindi"} in body["languages"]
    assert body["auto_detect"] is True
    assert body["max_upload_mb"] == 500
    assert body["chunk_threshold_s"] == 660


def test_english_only_model_is_reported_to_clients(
    make_client: MakeClient, auth: dict[str, str]
) -> None:
    with make_client(STT_ENGINE="faster_whisper", STT_MODEL="tiny.en") as client:
        body = client.get("/v1/capabilities", headers=auth).json()

    assert body["languages"] == [{"code": "en", "name": "English"}]
    assert body["auto_detect"] is False


def _upload(client: TestClient, auth: dict[str, str], path: Path, **form: str):
    with path.open("rb") as fh:
        return client.post(
            "/v1/transcriptions", headers=auth, files={"file": (path.name, fh)}, data=form
        )


def test_video_upload_is_rejected_before_anything_is_stored(
    api: TestClient, auth: dict[str, str], tmp_path: Path
) -> None:
    clip = tmp_path / "meeting.mp4"
    clip.write_bytes(b"not really a video")

    response = _upload(api, auth, clip)

    assert response.status_code == 415
    assert ".mp3" in response.json()["error"]["message"]
    assert not (tmp_path / "data" / "jobs").exists()


@requires_ffmpeg
def test_unsupported_language_is_refused_with_a_clear_message(
    make_client: MakeClient,
    auth: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    queued: list[UUID] = []
    monkeypatch.setattr(transcriptions, "enqueue", queued.append)
    wav = write_wav(tmp_path / "talk.wav", 2)

    with make_client(STT_ENGINE="faster_whisper", STT_MODEL="tiny.en") as client:
        wrong = _upload(client, auth, wav, language="hi")
        no_choice = _upload(client, auth, wav)
        right = _upload(client, auth, wav, language="en")

    assert wrong.status_code == 422
    assert "tiny.en" in wrong.json()["error"]["message"]
    assert "does not support language 'hi'" in wrong.json()["error"]["message"]
    assert no_choice.status_code == 422
    assert "cannot detect" in no_choice.json()["error"]["message"]
    assert right.status_code == 202
    assert len(queued) == 1  # the refused uploads never reached the queue


@requires_ffmpeg
def test_multilingual_models_accept_any_listed_language(
    api: TestClient, auth: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(transcriptions, "enqueue", lambda _job_id: None)
    wav = write_wav(tmp_path / "talk.wav", 2)

    assert _upload(api, auth, wav, language="hi").status_code == 202
    assert _upload(api, auth, wav, language="xx").status_code == 422
