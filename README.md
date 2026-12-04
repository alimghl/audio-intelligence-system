# Audio Intelligence System

Turn call recordings into searchable, timestamped transcripts. Upload an audio file, let a background worker transcribe it with [Whisper](https://github.com/SYSTRAN/faster-whisper), then read the result in a web app that plays the audio from any line, or fetch it through a documented REST API as JSON or SRT subtitles.

| | |
|---|---|
| **Version** | 0.1.0 |
| **Runtime** | Python 3.14, FastAPI, Celery, PostgreSQL, Redis |
| **Speech-to-text** | faster-whisper (CTranslate2), CPU or NVIDIA GPU |
| **Interface** | Streamlit web app and a REST API (Swagger UI at `/docs`) |

---

## Contents

- [Features](#features)
- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Using the API](#using-the-api)
- [Documentation](#documentation)
- [Project layout](#project-layout)
- [Technology](#technology)
- [Status and roadmap](#status-and-roadmap)
- [Known limitations](#known-limitations)

---

## Features

**Transcription**
- Upload `.aac`, `.flac`, `.m4a`, `.mp3`, `.mp4`, `.oga`, `.ogg`, `.opus`, `.wav`, `.webm` or `.wma` files up to 500 MB and 3 hours.
- The language is detected automatically, or you can name it to skip detection.
- Every transcript line carries start and end times and a confidence score.
- Download the transcript as JSON, or as an SRT subtitle file.

**Reliable background processing**
- Uploads return immediately with a job ID; a worker processes the file and reports progress and per-stage timings.
- Temporary failures (GPU out of memory, timeouts) are retried with exponential backoff; permanent ones (corrupt audio) fail fast with a readable message.
- Job state lives in PostgreSQL, so a restarted worker never loses track of a job.

**Web app**
- Sign in, upload through a drop zone, and follow each recording through its stages.
- An interactive transcript: click a line to play from that moment, search with highlighted matches, change the playback speed, and spot lines the model was unsure about.
- Export to SRT, TXT or JSON.
- An administrator dashboard with usage per user, uploads per day, languages and every recording in the system.

**Access control**
- Accounts with two roles: `user` sees their own recordings, `admin` sees everyone's.
- Service clients can call the API with an API key.
- Passwords are stored as salted scrypt hashes; sessions use signed tokens.

---

## How it works

```mermaid
flowchart LR
    Browser["Web app<br/>(Streamlit)"] -->|REST| API["API<br/>(FastAPI)"]
    Client["Scripts and<br/>services"] -->|REST + API key| API
    API -->|job state, users,<br/>segments| DB[("PostgreSQL")]
    API -->|job ID| Queue[("Redis")]
    API -->|uploaded audio| Files[("Data volume")]
    Queue --> Worker["Worker<br/>(Celery)"]
    Worker --> Files
    Worker -->|progress, result| DB
    Worker --> Whisper["faster-whisper"]
```

1. The API checks the upload (type, size, readable audio, duration), stores the file and creates a job in PostgreSQL.
2. It then puts only the job ID on the Redis queue and answers `202 Accepted`.
3. The worker converts the audio to 16 kHz mono WAV, loads the model, transcribes, and saves the segments. Each stage updates the job's progress.
4. Clients poll the job until it is `DONE`, then fetch the transcript.

See [docs/architecture.md](docs/architecture.md) for the full design.

---

## Quick start

The whole stack runs with Docker Compose.

**Prerequisites:** [Docker](https://docs.docker.com/get-docker/) with Compose v2. About 3 GB of free disk space for images and the speech model.

```bash
git clone git@github.com:alimghl/audio-intelligence-system.git
cd audio-intelligence-system
cp .env.example .env
```

Open `.env` and set `API_KEY` and `AUTH_SECRET` to your own values (see [Configuration](docs/configuration.md)). The accounts in `SEED_USERS` are created on first start; change their passwords before sharing the system with anyone.

Optionally check that the default ports are free:

```bash
./scripts/check_ports.sh
```

Start everything:

```bash
docker compose up -d --build
```

| Service | URL |
|---|---|
| Web app | http://localhost:8501 |
| API | http://localhost:8000 |
| Swagger UI | http://localhost:8000/docs |
| ReDoc | http://localhost:8000/redoc |

Sign in with a user from `SEED_USERS` (the example file ships `admin` and `demo`), upload a recording and open it when it finishes.

> **First run:** the first transcription downloads the Whisper `small` model (about 480 MB) into `./models`, so it takes longer. The web app shows a "Loading the speech model" stage meanwhile. Later runs reuse the cache.

Stop the stack with `docker compose down`. Add `-v` to also delete the database volume.

---

## Using the API

Sign in, upload a file, poll the job, and download the transcript:

```bash
# 1. Get a token (the examples use jq to read JSON)
TOKEN=$(curl -s -X POST http://localhost:8000/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username": "demo", "password": "change-me-demo"}' | jq -r .access_token)

# 2. Upload audio; the language is optional
JOB=$(curl -s -X POST http://localhost:8000/v1/transcriptions \
  -H "Authorization: Bearer $TOKEN" \
  -F file=@call-recording.mp3 -F language=en | jq -r .job_id)

# 3. Poll until status is DONE or FAILED
curl -s http://localhost:8000/v1/transcriptions/$JOB -H "Authorization: Bearer $TOKEN"

# 4. Download the transcript
curl -s "http://localhost:8000/v1/transcriptions/$JOB/result?format=srt" \
  -H "Authorization: Bearer $TOKEN" -o call-recording.srt
```

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/auth/login` | Exchange a username and password for a token |
| `GET` | `/v1/auth/me` | The signed-in user |
| `POST` | `/v1/transcriptions` | Upload audio and start a job |
| `GET` | `/v1/transcriptions` | List recent jobs |
| `GET` | `/v1/transcriptions/{id}` | Job status, progress and timings |
| `GET` | `/v1/transcriptions/{id}/result` | Transcript as JSON or SRT |
| `GET` | `/v1/transcriptions/{id}/audio` | Download the original file |
| `GET` | `/v1/transcriptions/{id}/audio-link` | Signed URL for in-browser playback |
| `GET` | `/v1/admin/overview` | Usage statistics (administrators and service clients) |
| `GET` | `/health` | Liveness check |

The complete reference, with request and response examples for every endpoint, is in [docs/api.md](docs/api.md). The same contract is published as OpenAPI at `/openapi.json`.

---

## Documentation

| Document | What it covers |
|---|---|
| [docs/api.md](docs/api.md) | Authentication, roles, every endpoint, errors, job lifecycle |
| [docs/architecture.md](docs/architecture.md) | Components, request flow, job pipeline, data model, error handling |
| [docs/configuration.md](docs/configuration.md) | Every environment variable, with defaults and a production checklist |
| [docs/development.md](docs/development.md) | Local setup, Make targets, tests, GPU, extending the pipeline |
| [docs/security.md](docs/security.md) | Authentication model, access rules, input handling, known gaps |
| [docs/operations.md](docs/operations.md) | Running, storage, logs and troubleshooting |
| [PROGRESS.md](PROGRESS.md) | Build log and remaining work |

---

## Project layout

```
backend/
  api/            REST routes: auth, transcriptions, admin
  db/             SQLAlchemy models, sessions, startup setup
  engines/        Speech-to-text engines behind one interface
  pipeline/       Audio preparation, job runner, subtitle export
  worker/         Celery app and the transcription task
  config.py       Typed settings loaded from the environment
  security.py     Passwords, tokens, signed links, request principal
  schemas.py      API contract (Pydantic models)
  main.py         Application factory, middleware, error format
frontend/         Streamlit web app (talks to the API only)
tests/            Unit tests and a slow real-model test
docs/             Project documentation
scripts/          Helper scripts
docker-compose.yml, Dockerfile, Makefile, pyproject.toml
```

---

## Technology

| Layer | Choice | Why |
|---|---|---|
| API | FastAPI, Pydantic v2 | Typed requests and responses, generated OpenAPI documentation |
| Jobs | Celery with Redis | Long transcriptions run outside the request; late acknowledgement means a crashed worker's job is picked up again |
| Database | PostgreSQL 17 (pgvector image) | Source of truth for users, jobs and segments |
| Speech-to-text | faster-whisper | Fast Whisper inference on CPU and GPU, with timestamps for every segment |
| Audio | ffmpeg, ffprobe | Validation and conversion of almost any input format |
| Web app | Streamlit | Quick to build, talks to the API like any other client |
| Tooling | uv, Ruff, pytest, Docker | Reproducible installs, linting and tests |

---

## Status and roadmap

**Available in 0.1.0:** accounts and roles, upload and background transcription, retries, JSON and SRT export, signed audio links, the interactive web app and the administrator dashboard.

**Planned:**
- Long recordings split into chunks with a checkpoint after each one, so a retry resumes instead of restarting.
- Questions and answers over a transcript, with `[mm:ss]` citations that jump to the audio.
- Continuous integration.

Details are tracked in [PROGRESS.md](PROGRESS.md).

---

## Known limitations

- Login tokens are stateless and cannot be revoked before they expire (12 hours by default).
- The login endpoint has no rate limit.
- Database tables are created automatically on start-up; there are no migrations yet, so a schema change needs a manual step on a database with data you want to keep.
- Uploads and transcripts are stored on a local volume, not object storage.
- The web app keeps the sign-in in the browser session, so refreshing the page signs you out.
- `STT_ENGINE=openai_compatible` is accepted by the configuration but not implemented.

More detail, and how to mitigate each point, is in [docs/security.md](docs/security.md) and [docs/operations.md](docs/operations.md).
