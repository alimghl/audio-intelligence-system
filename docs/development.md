# Development guide

Everything you need to run, test and extend the project on your own machine.

## Contents

- [Prerequisites](#prerequisites)
- [Set up](#set-up)
- [Running the stack](#running-the-stack)
- [Make targets](#make-targets)
- [Testing](#testing)
- [Code style](#code-style)
- [Using a GPU](#using-a-gpu)
- [Trying the speech engine directly](#trying-the-speech-engine-directly)
- [Extending the system](#extending-the-system)
- [Repository conventions](#repository-conventions)

---

## Prerequisites

| Tool | Version | Needed for |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | recent | Installs Python and the locked dependencies |
| Python | 3.14 (uv installs it from `.python-version`) | The backend and web app |
| ffmpeg and ffprobe | any recent | Audio inspection and conversion. Required for running the worker and for the audio tests. |
| Docker with Compose v2 | recent | PostgreSQL and Redis, or the full stack |
| NVIDIA GPU, driver, CUDA 12 | optional | Faster transcription. See [Using a GPU](#using-a-gpu). |

---

## Set up

```bash
git clone git@github.com:alimghl/audio-intelligence-system.git
cd audio-intelligence-system
cp .env.example .env
uv sync
```

`uv sync` creates `.venv` with the locked runtime and development dependencies. The web app and GPU libraries are optional groups that `make` installs on demand.

---

## Running the stack

### Everything in Docker

```bash
docker compose up --build
```

This builds the images and starts the API, worker, web app, PostgreSQL and Redis. Code changes need a rebuild. Containers use the CPU. See the [README](../README.md#quick-start) for URLs.

### Processes on your machine, services in Docker

Running the application processes locally gives fast reloads and lets the worker use your GPU. Use four terminals:

```bash
make infra      # PostgreSQL and Redis in Docker
make api        # API with auto-reload on http://localhost:8000
make worker     # Celery worker (or: make worker-gpu)
make frontend   # Streamlit on http://localhost:8501
```

`.env` already points at `localhost` for the database and Redis, which is what these processes use. The first `make api` creates the tables and seeds the users from `SEED_USERS`.

Stop the infrastructure with `docker compose down`.

---

## Make targets

| Target | What it does |
|---|---|
| `make infra` | Start PostgreSQL and Redis in the background |
| `make api` | Run the API with auto-reload |
| `make worker` | Run the Celery worker on CPU or the detected device (one job at a time) |
| `make worker-gpu` | Run the worker with the CUDA libraries on the library path |
| `make gpu-check` | Print how many GPUs CTranslate2 sees and which precisions they support |
| `make stt FILE=path` | Transcribe one file from the command line, no API or database |
| `make stt-gpu FILE=path` | The same with CUDA libraries on the path |
| `make frontend` | Run the Streamlit app against `http://localhost:8000` |
| `make up` / `make down` | `docker compose up --build` / `docker compose down` |
| `make test` | Run the unit tests (the slow test is excluded) |
| `make test-slow` | Run only the real-model test |
| `make lint` | Check lint and formatting without changing files |
| `make fmt` | Fix lint issues and format the code |

---

## Testing

```bash
make test
```

The suite needs no Docker, GPU, Redis, PostgreSQL or model download:

- Tests use an isolated SQLite database and data folder under a temporary directory, with the `fake` speech engine (`tests/conftest.py`).
- The queue is replaced: tests patch `enqueue` to capture job IDs, then call `process_job` directly, so the full upload-to-transcript path runs in one process.
- Tests that need `ffmpeg` generate their own WAV files and are skipped automatically when `ffmpeg` is not installed.

Useful fixtures in `tests/conftest.py`:

| Fixture | Provides |
|---|---|
| `client` | An app without start-up hooks (no database). Enough for middleware and auth checks. |
| `api` | An app with start-up hooks: tables created and test users seeded (`alice`, `bob`, `root` as admin). |
| `login` | A function that signs in as a test user and returns the `Authorization` header. |
| `auth` | The `X-API-Key` header for the service role. |
| `make_client` | A factory to build the app with extra environment variables. |

| Test file | Covers |
|---|---|
| `test_smoke.py`, `test_api_basics.py` | Health, error format, request IDs, CORS |
| `test_security.py`, `test_auth.py` | API key, Bearer tokens, password hashing, login, seeding |
| `test_config.py`, `test_schemas.py` | Settings parsing and validation |
| `test_engines.py` | Fake engine, segment mapping, factory, GPU fallback, error mapping |
| `test_audio.py` | `ffprobe` and `ffmpeg` on generated audio, corrupt and video-only files |
| `test_transcriptions_api.py` | Upload to result, ownership, and the 409, 413, 415, 422 and 503 paths |
| `test_admin_api.py` | Admin-only access, per-user usage, trend |
| `test_pipeline.py` | Stages, idempotent re-runs, retry policy, SRT format |
| `test_transcript_player.py` | The transcript player component |
| `tests/integration/test_whisper_real.py` | Real `tiny.en` model, `make test-slow` |

The slow test downloads `tiny.en` on first run and reads `samples/jfk.flac`. The `samples/` folder is git-ignored, so place the short JFK speech recording there yourself.

---

## Code style

[Ruff](https://docs.astral.sh/ruff/) handles linting and formatting (configured in `pyproject.toml`): line length 100, target Python 3.14, and the rule sets `E`, `F`, `I` (imports), `UP`, `B`, `SIM`, `S` (security) and `ASYNC`. Run `make fmt` before committing and `make lint` to check.

Conventions:

- Add type hints to everything; the schemas and settings are the contract.
- Raise `PermanentError` or `TransientError` inside the pipeline so the worker applies the right retry policy.
- Route code stays thin: validation and HTTP concerns in `backend/api/`, work in `backend/pipeline/`.
- Log with `get_logger(__name__)` and structured fields (`log.info("job_created", size_bytes=...)`), never string formatting.

---

## Using a GPU

The Docker images contain no CUDA libraries, so containers always use the CPU. To use an NVIDIA GPU, run the worker on your machine instead:

1. Install an NVIDIA driver with CUDA 12 support.
2. `make gpu-check` should report at least one GPU and list the supported compute types.
3. Stop the Compose worker (`docker compose stop worker`), keep the other services running, and start `make worker-gpu`.

`STT_DEVICE=auto` uses the GPU when it works and falls back to the CPU with a warning when it does not. `STT_DEVICE=cuda` fails loudly instead, which is useful to confirm the GPU is actually in use. GPU runs need only `libcublas.so.12`, provided by the optional `gpu` dependency group; cuDNN is not required.

If a job fails with a CUDA or out-of-memory message, it is retried automatically. Persistent failures usually mean the model is too large for the card: set a smaller `STT_MODEL` or lower `STT_BATCH_SIZE`.

---

## Trying the speech engine directly

```bash
make stt FILE=path/to/recording.mp3
```

This loads the configured engine, transcribes the file and prints each segment with its time range, without involving the API, queue or database. Add a language code with `uv run python -m backend.engines path/to/recording.mp3 en`.

---

## Extending the system

### Add a pipeline stage

1. Write the work as a function in `backend/pipeline/` that raises `TransientError` or `PermanentError` for failures.
2. In `process_job` (`backend/pipeline/runner.py`), wrap the call in `with _stage(job_id, "<name>", timings):`.
3. Add the stage to `_PROGRESS_AFTER` with the progress value it reaches when it completes. Values must increase in stage order and the last is `1.0`.
4. Add the stage name to the table in [api.md](api.md#job-lifecycle) and [architecture.md](architecture.md#the-job-pipeline).
5. Make the stage safe to run twice; retries and worker restarts re-run the job.

### Add a speech engine

1. Implement the `Transcriber` interface from `backend/engines/base.py`: a `name`, `load()` and `transcribe()` returning a `Transcription`.
2. Map the engine's failures to `TransientError` or `PermanentError`.
3. Register it in `backend/engines/factory.py` and add its name to the `stt_engine` options in `backend/config.py`.
4. Add tests alongside `tests/unit/test_engines.py`.

### Add an endpoint

1. Add the route to a router in `backend/api/` (or a new router included in `backend/main.py`).
2. Depend on `CurrentPrincipal` to require authentication; check `principal.sees_all_jobs` or `principal.role` for role rules.
3. Declare request and response models in `backend/schemas.py` and set the function's return type. Add `Field(description=...)` so they show up in Swagger UI.
4. Raise `HTTPException` for errors; the shared handler converts it to the standard format.
5. Add tests covering success, the `401` case, and the role or ownership rules.
6. Update [api.md](api.md).

---

## Repository conventions

- **Branches:** work happens on feature branches and is merged by pull request.
- **Commit messages:** `type: subject` where the type is `feat`, `fix`, `docs`, `test`, `refactor` or `chore`, in lower case with no trailing period. `chore` subjects end with the current version, for example `chore: project scaffold (v0.1.0)`. Add a bullet list in the body explaining what changed and why.
- **Before pushing:** `make lint` and `make test` both pass.
- **Secrets:** never commit `.env`. It is git-ignored; `.env.example` holds placeholders only.
