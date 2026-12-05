# Audio Intelligence System

Asynchronous audio transcription service with a FastAPI backend, Celery/Redis workers, PostgreSQL persistence, and a Streamlit UI. Upload recordings via the web app or REST API, transcribe them with local `faster-whisper` or an OpenAI-compatible STT API, inspect timestamped transcripts with synced audio playback, and export JSON or SRT.

**Stack:** Python 3.14 · FastAPI · Celery + Redis · PostgreSQL 17 (pgvector image) · faster-whisper · ffmpeg · Streamlit

## Quick start (Docker Compose)

Prerequisites: Docker with Compose v2 (~3 GB free disk space for images and the default Whisper model).

```bash
git clone git@github.com:alimghl/audio-intelligence-system.git
cd audio-intelligence-system
cp .env.example .env
```

Update `API_KEY`, `AUTH_SECRET`, and the `SEED_USERS` passwords in `.env`, then start the stack:

```bash
docker compose up -d --build
```

| Service | URL |
|---|---|
| Web app (Streamlit) | http://localhost:8501 |
| REST API | http://localhost:8000 |
| Swagger UI / ReDoc | http://localhost:8000/docs · http://localhost:8000/redoc |

Sign in using an account from `SEED_USERS` (`.env.example` ships `admin` and `demo` with placeholder passwords).

> **First run:** the default `small` Whisper model (~480 MB) is preloaded during `docker compose up -d --build`, so the first transcription job starts immediately; other models download into `./models` on first use.

Stop with `docker compose down` (add `-v` to wipe the PostgreSQL volume).

## Key capabilities

- **Async transcription pipeline:** uploads are validated synchronously (extension allow-list, streaming byte cap, `ffprobe` audio/duration check), saved to disk, and queued by job ID (`202 Accepted`).
- **Long-audio support:** `ffmpeg` normalizes audio to 16 kHz mono WAV (with optional 80 Hz high-pass and EBU R128 loudness normalization, without trimming so timestamps stay exact). Recordings longer than `JOB_CHUNK_S + JOB_CHUNK_SEARCH_S` (~11 min) are split at quiet pauses into ~10-minute pieces, checkpointed per piece for crash/retry resume, and cleaned up post-transcription.
- **Pluggable STT engines:** `faster_whisper` (CPU or local NVIDIA GPU), `openai_compatible` (Groq, OpenAI, or self-hosted Whisper APIs—no local GPU/model needed), and `fake` (deterministic test double). Capabilities are published at `GET /v1/capabilities` so the UI and upload validator share one source of truth.
- **Quality checks:** completed transcripts are flagged (without failing the job) for empty output, excessive silence, low word count, low segment confidence, repetition loops, or language mismatch.
- **Interactive web app:** upload recordings, track per-stage progress, click any segment to seek audio via signed Range-capable URLs, search transcripts, export SRT/TXT/JSON, and view admin metrics and structured DB logs.
- **Auth & roles:** salted `scrypt` passwords, HS256 Bearer tokens for users (`user` / `admin`), and `X-API-Key` for service clients. Regular users see only their own jobs; other users' job IDs return `404`.

## API quick example

Full interactive docs are at `/docs` and exported in [docs/openapi.json](docs/openapi.json).

```bash
# 1. Authenticate
TOKEN=$(curl -s -X POST http://localhost:8000/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username": "demo", "password": "change-me-demo"}' | jq -r .access_token)

# 2. Upload audio (language is optional)
JOB=$(curl -s -X POST http://localhost:8000/v1/transcriptions \
  -H "Authorization: Bearer $TOKEN" \
  -F file=@call-recording.mp3 -F language=en | jq -r .job_id)

# 3. Poll status until DONE or FAILED
curl -s "http://localhost:8000/v1/transcriptions/$JOB" -H "Authorization: Bearer $TOKEN"

# 4. Fetch transcript (json or srt)
curl -s "http://localhost:8000/v1/transcriptions/$JOB/result?format=srt" \
  -H "Authorization: Bearer $TOKEN" -o call-recording.srt
```

## Local development & tests

Requires `uv`, `ffmpeg`/`ffprobe`, and Docker (for Postgres/Redis).

```bash
uv sync
make infra      # start PostgreSQL and Redis in Docker
make api        # FastAPI with reload (:8000)
make worker     # Celery worker (or `make worker-gpu` for local CUDA)
make frontend   # Streamlit UI (:8501)
```

Run tests and linting (backend tests use SQLite + `fake` engine; frontend tests mock HTTP calls):

```bash
make test       # backend + frontend suites (excludes slow real-model tests)
make lint       # ruff check + format check
```

## Project layout

```text
backend/
  api/            FastAPI routes (auth, transcriptions, capabilities, admin)
  db/             SQLAlchemy 2 models, sessions, startup seeding
  engines/        Transcriber protocol, faster-whisper, OpenAI-compatible, fake
  pipeline/       ffprobe/ffmpeg audio prep, pause-aligned chunking, runner, quality, SRT
  worker/         Celery app and retry-aware task wrapper
  config.py       pydantic-settings configuration
  logsink.py      Database log sink for admin log viewer
  security.py     scrypt hashing, JWTs, HMAC media links, Principal dependency
  schemas.py      Pydantic v2 API contracts
  main.py         App factory, X-Request-ID middleware, unified error handler
frontend/         Streamlit client (talks to REST API only)
tests/            Independent backend (unit/api/integration) and frontend suites
docs/             Architecture, API, configuration, development, operations and security guides; OpenAPI schema
```

## Documentation

- [Architecture & design decisions](docs/architecture.md)
- [API conventions, lifecycle & endpoints](docs/api.md)
- [Configuration reference](docs/configuration.md)
- [Development, testing & GPU setup](docs/development.md)
- [Operations, logs & troubleshooting](docs/operations.md)
- [Security model & known limitations](docs/security.md)

## Known limitations & next steps

- **Stateless JWTs & no login rate limit:** tokens cannot be revoked prior to expiry (`AUTH_TOKEN_TTL_MIN`, 12h default); put TLS and rate limiting on a reverse proxy in production.
- **No DB migrations yet:** tables are created via `create_all` on startup; Alembic should be added before evolving schemas with persistent data.
- **Local file storage:** `./data` is mounted as a shared volume between API and worker; multi-host deployments require shared/object storage.
- **Browser session state:** Streamlit stores the auth token in session state, so a page refresh signs out.
- **Containers run on CPU:** Docker images omit CUDA libraries; run `make worker-gpu` on the host for GPU transcription.
- **Planned:** parallel chunk transcription across workers, CI workflow, and transcript Q&A with `[mm:ss]` citations (staged on `feature/rag`).
