"""Tests for storage path helpers and fail-fast write verification."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.storage import check_storage_dirs, ensure_writable_dir


def test_ensure_writable_dir_creates_and_cleans_probe(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "jobs"
    ensure_writable_dir(target)
    assert target.is_dir()
    assert list(target.iterdir()) == []


def test_ensure_writable_dir_fails_with_clear_message(tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(PermissionError, match="sudo chown -R 1000:1000"):
        ensure_writable_dir(blocker / "jobs")


def test_check_storage_dirs_checks_hf_home_when_requested(
    test_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hf = test_env / "models"
    monkeypatch.setenv("HF_HOME", str(hf))
    from backend.config import get_settings

    get_settings.cache_clear()
    check_storage_dirs(include_hf_home=True)
    assert (test_env / "data").is_dir()
    assert not (test_env / "data" / "jobs").exists()
    assert hf.is_dir()


def test_api_startup_fails_fast_when_storage_unwritable(make_client, tmp_path: Path) -> None:
    blocker = tmp_path / "blocked-data"
    blocker.write_text("file", encoding="utf-8")
    app = make_client(DATA_DIR=str(blocker)).app
    with pytest.raises(PermissionError, match="not writable"), TestClient(app):
        pass
