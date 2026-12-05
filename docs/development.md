# Development & configuration

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (manages Python 3.14 from `.python-version` and locked dependencies)
- `ffmpeg` and `ffprobe` (required for the worker and audio tests)
- Docker with Compose v2 (for PostgreSQL/Redis or the full stack)

## Running locally

### Docker with live reload

```bash
cp .env.example .env
make dev
```

`make dev` uses `docker-compose.dev.yml` to mount `backend/`, `frontend/`, and `.streamlit/` for live reload. After `git checkout`, `rebase`, or `stash`, re-run `make dev` so containers re-bind recreated directories.

### Native processes + Docker infra

```bash
uv sync
make infra      # starts postgres and redis
make api        # FastAPI with reload (:8000)
make worker     # Celery worker (or `make worker-gpu` for local CUDA)
make frontend   # Streamlit UI (:8501)
```

## Make targets

| Target | Purpose |
|---|---|
| `make dev` / `make up` / `make down` | Run Docker stack (live reload / standard build / stop) |
| `make infra` | Start only PostgreSQL and Redis |
| `make api`, `make worker`, `make frontend` | Run app services locally |
| `make worker-gpu`, `make gpu-check` | Run local worker with CUDA libraries (`gpu` group) / verify CTranslate2 GPU |
| `make stt FILE=...`, `make stt-gpu FILE=...` | Run the STT engine CLI directly without API/DB |
| `make test`, `make test-backend`, `make test-frontend` | Run fast test suites (SQLite + `fake` engine / mocked HTTP) |
| `make test-slow` | Run integration tests (`samples/jfk.flac` with `tiny.en`, and `openai_compatible` if configured) |
| `make lint`, `make fmt` | Ruff lint + format check / auto-fix |
| `make openapi` | Regenerate `docs/openapi.json` |

## Testing

Backend and frontend suites are decoupled: `tests/frontend/` never imports `backend` (uses `httpx.MockTransport`), and `tests/backend/` runs without Streamlit installed.

- **Unit (`tests/backend/unit/`):** config, schemas, engines, audio/chunking, post-processing, quality rules, pipeline, DB setup. Audio tests skip automatically if `ffmpeg` is missing.
- **API (`tests/backend/api/`):** FastAPI `TestClient` against temporary SQLite + `fake` engine (including `test_openapi.py`, which enforces summaries, error specs, and `Roles:` docstrings on routes).
- **Integration (`tests/backend/integration/`):** marked `slow`; requires `samples/jfk.flac` (git-ignored) and downloads `tiny.en` on first run.

## Using a local NVIDIA GPU

Docker images exclude CUDA libraries (`docker-compose.yml` pins `STT_DEVICE=cpu`). To run transcription on an NVIDIA GPU (CUDA 12 driver):

1. Verify GPU visibility: `make gpu-check` (first run downloads ~670 MB `cuBLAS` into the `gpu` group; no system CUDA toolkit needed).
2. Stop the container worker so it doesn't compete for jobs: `docker compose stop worker`.
3. Start the local GPU worker: `make worker-gpu`.

With `STT_DEVICE=auto`, CTranslate2 selects `int8_float16` on CUDA and falls back to CPU (`int8`) with a warning if GPU libraries cannot load. Set `STT_DEVICE=cuda` to fail fast instead.

## Using an OpenAI-compatible STT API

To offload transcription (Groq, OpenAI, or a self-hosted Whisper server) without a local model or GPU:

```env
STT_ENGINE=openai_compatible
STT_API_BASE_URL=https://api.groq.com/openai/v1
STT_API_MODEL=whisper-large-v3-turbo
STT_API_KEY=...
```

Both `STT_API_BASE_URL` and `STT_API_MODEL` are required at startup when `STT_ENGINE=openai_compatible`. Pieces are encoded (FLAC by default) and capped by `STT_API_MAX_UPLOAD_MB` (25 MB default).

## Key configuration & security notes

Application settings are defined in `backend/config.py`; Compose and web-app variables are listed in [configuration.md](configuration.md). All are documented in [.env.example](../.env.example).

- **Production guard:** setting `APP_ENV=prod` refuses startup if `API_KEY` is `change-me` or `AUTH_SECRET` is unset; replace the `.env.example` placeholders yourself.
- **User seeding:** `SEED_USERS` only inserts accounts that do not yet exist; changing passwords/roles in `.env` does not update existing DB rows.
- **Browser audio playback:** `PUBLIC_API_URL` must be reachable from the user's browser (Compose sets `http://localhost:${API_PORT:-8000}` for the frontend container).
- **Compose overrides:** `docker-compose.yml` overrides `DATABASE_URL`, `REDIS_URL`, `DATA_DIR`, `HF_HOME`, and `STT_DEVICE` inside containers.
- **Database logs:** `LOG_TO_DB=true` writes INFO+ structured logs to `app_logs` (pruned after `LOG_RETENTION_DAYS`); `GET /health` and successful job status polls are excluded.

## Extending the system

### Add a pipeline stage

1. Write the work as a function in `backend/pipeline/` that raises `TransientError` or `PermanentError` for failures.
2. In `process_job` (`backend/pipeline/runner.py`), wrap the call in `with _stage(job_id, "<name>", timings):`.
3. Add the stage to `_PROGRESS_AFTER` with the progress value it reaches when it completes. Values must increase in stage order and the last is `1.0`.
4. Add the stage name to the table in [api.md](api.md#job-lifecycle) and [architecture.md](architecture.md#pipeline--long-audio-handling).
5. Make the stage safe to run twice; retries and worker restarts re-run the job.

### Add a speech engine

1. Implement the `Transcriber` interface from `backend/engines/base.py`: a `name`, `load()` and `transcribe()` returning a `Transcription`.
2. Map the engine's failures to `TransientError` or `PermanentError`.
3. Register it in `backend/engines/factory.py` and add its name to the `stt_engine` options in `backend/config.py`.
4. Add tests alongside `tests/backend/unit/test_engines.py`.

### Add an endpoint

1. Add the route to a router in `backend/api/` (or a new router included in `backend/main.py`). Give the decorator a `summary` and `responses=errors(...)` listing its error codes, and end the docstring with a `Roles:` line; `test_openapi.py` fails for a route without them.
2. Depend on `CurrentPrincipal` to require authentication; check `principal.sees_all_jobs` or `principal.role` for role rules.
3. Declare request and response models in `backend/schemas.py` and set the function's return type. Add `Field(description=...)` so they show up in Swagger UI.
4. Raise `HTTPException` for errors; the shared handler converts it to the standard format.
5. Add tests covering success, the `401` case, and the role or ownership rules.
6. Update [api.md](api.md) and run `make openapi` to refresh `docs/openapi.json`.
7. A route that must work without credentials also has to be added to `PUBLIC_OPERATIONS` in `tests/backend/api/test_openapi.py`, which makes it a deliberate decision.

---

## Repository conventions

- **Branches:** work happens on feature branches and is merged by pull request.
- **Commit messages:** `type: subject` where the type is `feat`, `fix`, `docs`, `test`, `refactor` or `chore`, in lower case with no trailing period. `chore` subjects end with the current version, for example `chore: project scaffold (v0.1.0)`. Add a bullet list in the body explaining what changed and why.
- **Before pushing:** `make lint` and `make test` both pass.
- **Secrets:** never commit `.env`. It is git-ignored; `.env.example` holds placeholders only.
