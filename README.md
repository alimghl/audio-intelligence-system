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

[![Architecture](docs/ais_architecture.png)](docs/ais_architecture.png)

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

## Choose the speech engine

Transcription runs either locally or through a cloud API:

| `STT_ENGINE` | Runs on | Needs |
|---|---|---|
| `faster_whisper` (default) | Your machine, local Whisper model | Nothing extra; `small` ships in the Docker image |
| `openai_compatible` | A cloud or self-hosted API, e.g. Groq or OpenAI | API address, model and usually a key |

**To switch:**

1. Open `.env` in the project root (created from `.env.example` in Quick start). The `STT_*` lines are already there; edit them, don't add new ones.
2. Set the values for the engine you want:

   Local (default):

   ```env
   STT_ENGINE=faster_whisper
   STT_MODEL=small
   ```

   Cloud, for example Groq:

   ```env
   STT_ENGINE=openai_compatible
   STT_API_BASE_URL=https://api.groq.com/openai/v1
   STT_API_MODEL=whisper-large-v3-turbo
   STT_API_KEY=your-api-key
   ```

3. Restart the API and worker so they read the new values:

   ```bash
   docker compose up -d --force-recreate api worker
   ```

4. Check the active engine; `engine` in the answer should show your choice:

   ```bash
   curl -s http://localhost:8000/v1/capabilities -H "X-API-Key: <API_KEY from .env>"
   ```

Details: [Speech-to-text settings](docs/configuration.md#speech-to-text) · [OpenAI-compatible APIs](docs/configuration.md#speech-to-text-over-an-openai-compatible-api)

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
