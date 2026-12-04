"""Structured logging: JSON in containers, readable output in a local terminal."""

import logging
import sys

import structlog

from backend.config import get_settings

_NOISY = ("uvicorn", "uvicorn.error", "uvicorn.access", "celery", "httpx")


def configure_logging() -> None:
    """Route structlog and stdlib logging (uvicorn, celery, libraries) through one formatter."""
    settings = get_settings()
    pretty = settings.app_env == "local" and sys.stdout.isatty()

    shared: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,  # adds request_id / job_id bound earlier
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]
    renderer: list[structlog.types.Processor] = (
        [structlog.dev.ConsoleRenderer()]
        if pretty
        else [structlog.processors.dict_tracebacks, structlog.processors.JSONRenderer()]
    )

    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, *renderer],
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(settings.log_level.upper())
    for name in _NOISY:  # let library loggers flow to our handler instead of their own
        lib = logging.getLogger(name)
        lib.handlers = []
        lib.propagate = True
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)  # our middleware logs requests


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a structured logger. Use: log = get_logger(__name__)."""
    return structlog.get_logger(name)


def bind_context(**values: object) -> None:
    """Attach values (request_id, job_id) to every log line in this request or task."""
    structlog.contextvars.bind_contextvars(**values)


def clear_context() -> None:
    """Remove bound values; call at the start of each request or task."""
    structlog.contextvars.clear_contextvars()
