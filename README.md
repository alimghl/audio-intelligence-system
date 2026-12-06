# Audio Intelligence System

Upload audio recordings, get timestamped transcripts back. Jobs run asynchronously and can be used through a web app or a REST API.

**Stack:** Python 3.14 · FastAPI · Celery + Redis · PostgreSQL 17 · faster-whisper · ffmpeg · Streamlit

## What it does

- **Transcribes asynchronously:** uploads are validated, queued and processed by a worker.
- **Handles long audio:** recordings are split at pauses and checkpointed, so a retry resumes.
- **Uses pluggable speech engines:** local Whisper (CPU or GPU) or any OpenAI-compatible API.
- **Flags weak transcripts:** quality checks mark transcripts that need review without failing the job.
- **Offers a web app:** upload, track progress, play audio synced to the transcript, and export SRT, TXT or JSON.
- **Separates roles:** users see their own recordings; admins get a dashboard and logs.

Details: [Pipeline](docs/architecture.md#pipeline) · [Speech engines](docs/configuration.md#speech-to-text) · [Quality flags](docs/api.md#quality-flags) · [Roles](docs/api.md#roles-and-visibility)

## How it fits together

- **Web app** (Streamlit) talks only to the API.
- **API** (FastAPI) authenticates, validates uploads and stores jobs.
- **Queue** (Redis) carries job IDs to the worker.
- **Worker** (Celery) prepares the audio, transcribes it and saves the transcript.
- **Database** (PostgreSQL) holds users, jobs, transcripts and logs.

[![Architecture](docs/architecture-image.png)](docs/architecture-image.png)

Details: [Architecture](docs/architecture.md#request-flow)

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

Details: [Components](docs/architecture.md#components).

## Quick start

Requires Docker with Compose v2.

```bash
git clone git@github.com:alimghl/audio-intelligence-system.git
cd audio-intelligence-system
cp .env.example .env    # then set API_KEY, AUTH_SECRET and the SEED_USERS passwords
docker compose up -d --build
```

| Service | URL |
|---|---|
| Web app | http://localhost:8501 |
| REST API | http://localhost:8000 |
| API docs | http://localhost:8000/docs |

Sign in with an account from `SEED_USERS`.

Details: [Configuration](docs/configuration.md) · [Start, stop, update](docs/operations.md#starting-stopping-and-updating) · [Local development](docs/development.md#running-locally)

## Scaling

- **More jobs at once:** add workers with `docker compose up -d --scale worker=N`; they all take jobs from the same queue.
- **Faster jobs:** choose a smaller `STT_MODEL` or run a GPU worker.
- **Speed tracking:** the dashboard's **Speed** card shows how fast audio is transcribed, on CPU or GPU.

Details: [Scaling](docs/operations.md#scaling) · [GPU worker](docs/development.md#using-a-local-nvidia-gpu)

## Next plans

> **Not available yet.** These are planned and not part of the current release.

| Plan | What it adds |
|---|---|
| Parallel chunk transcription | Pieces of one long recording are transcribed by several workers at once. |
| Transcript Q&A | Ask questions about a transcript and get answers citing `[mm:ss]` times (in progress on `feature/rag`). |
| CI workflow | Lint and tests run automatically on every pull request. |
| Database migrations | Alembic, so schemas can change without losing data. |
| Shared storage | Network or object storage, so the API and workers can run on separate machines. |
| Token revocation | Disabling a user takes effect at once, not when their token expires. |

Current limits: [Architecture](docs/architecture.md#limitations) · [Security](docs/security.md#known-limitations)

## Documentation

| Guide | Covers |
|---|---|
| [Architecture](docs/architecture.md) | Components, pipeline, design decisions, limitations |
| [API](docs/api.md) | Authentication, job lifecycle, endpoints, examples |
| [Configuration](docs/configuration.md) | Every setting, production checklist |
| [Development](docs/development.md) | Local setup, tests, GPU, extending the system |
| [Operations](docs/operations.md) | Running, logs, storage, backups, troubleshooting |
| [Security](docs/security.md) | Auth model, input handling, known security gaps |
