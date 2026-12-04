"""Observability: logs stored for administrators, the log API, and the extra metrics."""

import logging
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend import logsink
from backend.config import get_settings
from backend.db.models import LogEvent
from backend.db.session import session_scope
from backend.db.setup import init_db
from backend.observability import bind_context, clear_context, configure_logging, get_logger

Login = Callable[[str], dict[str, str]]


def _add(session, **fields) -> None:
    defaults = {"level": "info", "service": "api", "logger": "test", "event": "something"}
    session.add(LogEvent(**{**defaults, **fields}))


@pytest.fixture
def stored_logging(test_env: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Real logging setup with the database sink switched on, undone afterwards."""
    monkeypatch.setenv("LOG_TO_DB", "true")
    get_settings.cache_clear()
    init_db()
    root = logging.getLogger()
    saved = root.handlers[:], root.level
    configure_logging(service="worker")
    yield
    root.handlers[:], root.level = saved
    clear_context()


def _rows() -> list[LogEvent]:
    with session_scope() as session:
        return list(session.scalars(select(LogEvent).order_by(LogEvent.id)))


# ---------- the sink ----------


@pytest.mark.usefixtures("stored_logging")
def test_log_lines_are_stored_with_their_context() -> None:
    bind_context(job_id="3f2a0c1e-0000-0000-0000-000000000001", request_id="req-42")

    get_logger("tests").warning("quality_flagged", flags=["too_few_words"], words=1)

    (row,) = [r for r in _rows() if r.event == "quality_flagged"]
    assert row.level == "warning"
    assert row.service == "worker"
    assert row.job_id == "3f2a0c1e-0000-0000-0000-000000000001"
    assert row.request_id == "req-42"
    assert row.data == {"flags": ["too_few_words"], "words": 1}


@pytest.mark.usefixtures("stored_logging")
def test_debug_lines_are_not_stored() -> None:
    get_logger("tests").debug("chatty_detail")

    assert [r for r in _rows() if r.event == "chatty_detail"] == []


@pytest.mark.usefixtures("stored_logging")
def test_stdlib_library_logs_are_captured_too() -> None:
    logging.getLogger("some.library").error("connection reset by peer")

    (row,) = [r for r in _rows() if r.event == "connection reset by peer"]
    assert row.level == "error"
    assert row.logger == "some.library"


@pytest.mark.parametrize(
    ("entry", "stored"),
    [
        ({"event": "request", "method": "GET", "status": 200}, False),
        ({"event": "request", "method": "GET", "status": 404}, True),
        ({"event": "request", "method": "POST", "status": 202}, True),
        ({"event": "job_done"}, True),
    ],
)
def test_routine_polling_requests_are_left_out(entry: dict, stored: bool) -> None:
    assert logsink.should_store(entry) is stored


def test_a_broken_database_never_breaks_logging(
    test_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken():
        raise RuntimeError("database is down")

    monkeypatch.setattr(logsink, "session_scope", broken)
    handler = logsink.DatabaseLogHandler("api")
    handler.setFormatter(logging.Formatter('{"event": "%(message)s", "level": "info"}'))
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "hello", None, None)

    handler.emit(record)  # must not raise

    assert handler._paused_until > 0  # and it backs off instead of retrying on every line


def test_old_logs_are_pruned(test_env: Path) -> None:
    init_db()
    with session_scope() as session:
        _add(session, event="old", ts=datetime.now(UTC) - timedelta(days=30))
        _add(session, event="recent", ts=datetime.now(UTC) - timedelta(days=1))

    removed = logsink.prune_logs(retention_days=14)

    assert removed == 1
    assert [r.event for r in _rows()] == ["recent"]


# ---------- the admin API ----------


def test_only_administrators_can_read_logs(api: TestClient, login: Login) -> None:
    assert api.get("/v1/admin/logs").status_code == 401
    assert api.get("/v1/admin/logs", headers=login("alice")).status_code == 403
    assert api.get("/v1/admin/logs", headers=login("root")).status_code == 200


def test_service_clients_can_read_logs(api: TestClient, auth: dict[str, str]) -> None:
    assert api.get("/v1/admin/logs", headers=auth).status_code == 200


def test_logs_come_back_newest_first_and_filter(api: TestClient, login: Login) -> None:
    with session_scope() as session:
        _add(session, event="startup")
        _add(session, event="job_done", service="worker", job_id="job-1")
        _add(session, event="quality_flagged", level="warning", service="worker", job_id="job-1")
        _add(session, event="job_failed", level="error", service="worker", job_id="job-2")
    admin = login("root")

    def events(**params: str) -> list[str]:
        r = api.get("/v1/admin/logs", headers=admin, params=params)
        assert r.status_code == 200
        return [item["event"] for item in r.json()["items"]]

    assert events()[0] == "job_failed"
    assert events(level="warning") == ["job_failed", "quality_flagged"]
    assert events(level="error") == ["job_failed"]
    assert events(service="api") == ["startup"]
    assert events(job_id="job-1") == ["quality_flagged", "job_done"]
    assert events(q="flagged") == ["quality_flagged"]


def test_log_pages_can_be_walked_backwards(api: TestClient, login: Login) -> None:
    with session_scope() as session:
        for number in range(5):
            _add(session, event=f"event-{number}")
    admin = login("root")

    first = api.get("/v1/admin/logs", headers=admin, params={"limit": 2}).json()
    second = api.get(
        "/v1/admin/logs",
        headers=admin,
        params={"limit": 2, "before_id": first["next_before_id"]},
    ).json()

    assert [i["event"] for i in first["items"]] == ["event-4", "event-3"]
    assert [i["event"] for i in second["items"]] == ["event-2", "event-1"]
    assert first["next_before_id"] is not None


def test_unknown_level_is_rejected(api: TestClient, login: Login) -> None:
    r = api.get("/v1/admin/logs", headers=login("root"), params={"level": "loud"})

    assert r.status_code == 422


def test_overview_counts_recent_errors(api: TestClient, login: Login) -> None:
    with session_scope() as session:
        _add(session, level="error", event="job_crashed")
        _add(session, level="error", event="old", ts=datetime.now(UTC) - timedelta(days=3))
        _add(session, level="warning", event="not_an_error")

    data = api.get("/v1/admin/overview", headers=login("root")).json()

    assert data["log_errors_24h"] == 1
