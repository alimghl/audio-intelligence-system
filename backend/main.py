"""FastAPI application factory: middleware, error format, routes."""

import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.api import admin, auth, capabilities, transcriptions
from backend.api.openapi import API_DESCRIPTION, API_SUMMARY, TAGS, errors, operation_id
from backend.config import get_settings
from backend.db.setup import init_db
from backend.logsink import prune_logs
from backend.observability import bind_context, clear_context, configure_logging, get_logger
from backend.schemas import ErrorBody, ErrorResponse, HealthOut, WhoAmI
from backend.security import CurrentPrincipal
from backend.storage import check_storage_dirs

log = get_logger(__name__)

_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")  # reject odd values (log injection)
_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    503: "service_unavailable",
}


def _error(status_code: int, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    body = ErrorResponse(error=ErrorBody(code=_CODES.get(status_code, "error"), message=message))
    return JSONResponse(body.model_dump(), status_code=status_code, headers=headers)


def _register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _error(exc.status_code, str(exc.detail), getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()))
        return _error(422, f"{where}: {first.get('msg', 'invalid request')}")

    @app.exception_handler(Exception)
    async def unhandled_error(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error")  # full traceback in logs, never in the response
        return _error(500, "Internal server error")


async def _request_context(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Give every request an id, put it in all log lines and in the response header."""
    incoming = request.headers.get("X-Request-ID", "")
    request_id = incoming if _REQUEST_ID.match(incoming) else uuid4().hex
    clear_context()
    bind_context(request_id=request_id)
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    log.info(
        "request",
        method=request.method,
        path=request.url.path,
        status=response.status_code,
        duration_ms=round((time.perf_counter() - started) * 1000, 1),
    )
    return response


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    try:
        check_storage_dirs()
    except PermissionError as exc:
        log.error("storage_not_writable", data_dir=str(settings.data_dir), error=str(exc))
        raise
    init_db()
    if settings.log_to_db:
        pruned = prune_logs(settings.log_retention_days)
        if pruned:
            log.info("logs_pruned", removed=pruned)
    yield


def create_app() -> FastAPI:
    """Build the app. A factory makes tests easy: change settings, then call create_app()."""
    configure_logging()
    settings = get_settings()
    app = FastAPI(
        title="Audio Intelligence System",
        version="0.3.0",
        summary=API_SUMMARY,
        description=API_DESCRIPTION,
        openapi_tags=TAGS,
        generate_unique_id_function=operation_id,
        lifespan=_lifespan,
    )

    app.middleware("http")(_request_context)
    if settings.cors_origins:  # only needed for a browser SPA (e.g. React) on another origin
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["X-API-Key", "Authorization", "Content-Type", "X-Request-ID"],
            expose_headers=["X-Request-ID"],
        )
    _register_error_handlers(app)

    @app.get("/health", tags=["ops"], summary="Liveness check")
    def health() -> HealthOut:
        """Returns `ok` while the API process is serving requests.

        Roles: no authentication.
        """
        return HealthOut(status="ok")

    @app.get("/v1/whoami", tags=["ops"], summary="Check credentials", responses=errors(401))
    def whoami(principal: CurrentPrincipal) -> WhoAmI:
        """Who the API thinks you are. Use it to test a token or API key.

        Roles: any authenticated caller.
        """
        return WhoAmI(subject=principal.subject, role=principal.role)

    app.include_router(auth.router)
    app.include_router(capabilities.router)
    app.include_router(admin.router)
    app.include_router(transcriptions.router)
    app.include_router(transcriptions.media_router)
    return app


app = create_app()
