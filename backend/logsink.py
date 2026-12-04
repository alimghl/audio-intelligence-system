"""Keep application logs in the database so administrators can read them in the web app.

Logs still go to stdout as JSON (that is what a log shipper or `docker logs` reads). This
handler additionally stores INFO-and-above lines from both the API and the worker in the
`app_logs` table, where the admin API and dashboard query them.

Design notes:
- Logging must never break the app: every failure is swallowed.
- If the database is down, the sink pauses for a while instead of stalling every log call.
- Routine successful GET requests (status polling, health checks) are not stored, or they
  would drown out everything else.
- Old rows are deleted after LOG_RETENTION_DAYS.
"""

import json
import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete

from backend.db.models import LogEvent
from backend.db.session import session_scope

# Keys that have their own column; everything else goes into the JSON `data` column.
_COLUMN_KEYS = {"event", "level", "logger", "timestamp", "request_id", "job_id"}
_PAUSE_AFTER_FAILURE_S = 30.0
_MAX_EVENT_CHARS = 200
_MAX_VALUE_CHARS = 2000
LEVELS = ("debug", "info", "warning", "error", "critical")


def should_store(entry: dict[str, Any]) -> bool:
    """Skip high-volume, low-value lines: successful GET requests."""
    if entry.get("event") != "request":
        return True
    return not (entry.get("method") == "GET" and int(entry.get("status", 500)) < 400)


class DatabaseLogHandler(logging.Handler):
    """Writes each record to app_logs. Expects a formatter that renders JSON."""

    def __init__(self, service: str, level: int = logging.INFO) -> None:
        super().__init__(level)
        self.service = service
        self._busy = threading.local()
        self._paused_until = 0.0

    def emit(self, record: logging.LogRecord) -> None:
        if getattr(self._busy, "active", False) or time.monotonic() < self._paused_until:
            return  # recursion (a log line about writing a log line) or database down
        self._busy.active = True
        try:
            entry = json.loads(self.format(record))
            if should_store(entry):
                self._store(entry)
        except Exception:
            self._paused_until = time.monotonic() + _PAUSE_AFTER_FAILURE_S
        finally:
            self._busy.active = False

    def _store(self, entry: dict[str, Any]) -> None:
        data = {key: _clip(value) for key, value in entry.items() if key not in _COLUMN_KEYS}
        with session_scope() as session:
            session.add(
                LogEvent(
                    level=str(entry.get("level", "info")).lower(),
                    service=self.service,
                    logger=str(entry.get("logger", ""))[:96],
                    event=str(entry.get("event", ""))[:_MAX_EVENT_CHARS],
                    request_id=_text(entry.get("request_id")),
                    job_id=_text(entry.get("job_id")),
                    data=data,
                )
            )


def _text(value: object) -> str | None:
    return None if value is None else str(value)[:64]


def _clip(value: Any) -> Any:
    if isinstance(value, str) and len(value) > _MAX_VALUE_CHARS:
        return value[:_MAX_VALUE_CHARS] + "…"
    return value


def prune_logs(retention_days: int) -> int:
    """Delete log rows older than the retention period. Returns how many were removed."""
    cutoff = datetime.now(UTC) - timedelta(days=retention_days)
    with session_scope() as session:
        return session.execute(delete(LogEvent).where(LogEvent.ts < cutoff)).rowcount or 0
