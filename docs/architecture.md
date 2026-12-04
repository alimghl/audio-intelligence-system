# Architecture

How the system is put together, how a recording flows through it, and why it is built that way.

## Contents

- [Components](#components)
- [Request flow](#request-flow)
- [The job pipeline](#the-job-pipeline)
- [Retries and error handling](#retries-and-error-handling)
- [Speech-to-text engines](#speech-to-text-engines)
- [Data model](#data-model)
- [File storage](#file-storage)
- [Cross-cutting concerns](#cross-cutting-concerns)
- [Design decisions](#design-decisions)

---

## Components

| Component | Code | Responsibility |
|---|---|---|
| **API** | `backend/main.py`, `backend/api/` | Authenticates callers, validates uploads, creates jobs, serves status, transcripts and audio. Never runs speech-to-text. |
| **Worker** | `backend/worker/` | A Celery process that takes a job ID from the queue and runs the pipeline. |
| **Pipeline** | `backend/pipeline/` | Audio preparation (`audio.py`), the stage runner (`runner.py`) and subtitle export (`subtitles.py`). |
| **Engines** | `backend/engines/` | Speech-to-text behind a small interface, so the pipeline does not depend on a specific model. |
| **Database** | `backend/db/` | SQLAlchemy models for users, jobs and segments, plus session handling and start-up setup. |
| **Web app** | `frontend/` | A Streamlit app. It is an API client like any other and holds no business logic. |
| **PostgreSQL** | Compose service `postgres` | The source of truth for users, jobs and transcripts. |
| **Redis** | Compose service `redis` | The Celery message broker. It carries only job IDs. |
| **Data volume** | `./data` | Uploaded and converted audio files. |

The API and the worker are built from the same image (`backend` target in the `Dockerfile`) and share the same settings; only the start command differs. The web app is a separate, smaller image.

---

## Request flow

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant A as API
    participant D as PostgreSQL
    participant R as Redis
    participant W as Worker
    participant F as Data volume

    C->>A: POST /v1/transcriptions (file)
    A->>A: Authenticate, check type, size and language format
    A->>F: Stream upload to disk
    A->>A: ffprobe: is it audio? how long?
    A->>D: Insert job (QUEUED)
    A->>R: Send job ID
    A-->>C: 202 Accepted, job_id

    R->>W: Deliver job ID
    W->>D: Mark PROCESSING, count the attempt
    W->>F: Convert to 16 kHz mono WAV
    W->>W: Load model, transcribe
    W->>D: Save segments, mark DONE

    loop until DONE or FAILED
        C->>A: GET /v1/transcriptions/{id}
        A->>D: Read job
        A-->>C: status, stage, progress
    end
    C->>A: GET /v1/transcriptions/{id}/result
    A-->>C: Segments as JSON or SRT
```

Two properties are worth noting:

- **The queue message is only an ID.** All state (status, progress, errors, results) lives in PostgreSQL, so Redis can be flushed or restarted without losing history, and any process can answer a status request.
- **The upload is validated before it is queued.** A corrupt file or one that is too long is rejected in the request with a clear message instead of failing later in the background.

---

## The job pipeline

`process_job` in `backend/pipeline/runner.py` runs one job through four timed stages. Each stage records its duration in `stage_timings` and moves `progress` forward when it completes.

| # | Stage | What happens | Progress after |
|---|---|---|---|
| 1 | `normalize` | `ffprobe` inspects the upload; `ffmpeg` converts it to 16 kHz mono 16-bit WAV, the format Whisper expects. The result is written to a temporary name and renamed, so a retry never sees a half-written file. | 0.10 |
| 2 | `load_model` | Load the model and run it once on a second of silence, so GPU problems surface here. Instant when the model is already loaded in the process. The first run on a machine downloads the model. | 0.15 |
| 3 | `transcribe` | Batched faster-whisper inference with voice-activity filtering. Returns segments with start and end times and a confidence score. | 0.95 |
| 4 | `save` | Replace the job's segments in the database and mark the job `DONE`, together with language, engine details and timings. | 1.00 |

**Idempotence:** saving first deletes any existing segments for the job, so running a job again (after a retry or a worker crash) produces the same end state. A job that is already `DONE` is skipped.

**Extending it:** new work, such as chunking long audio or building search indexes, is added as another stage in this function, with an entry in the progress table, without changing the job contract the API exposes.

---

## Retries and error handling

Failures are split into two kinds, defined in `backend/errors.py`:

| Class | Meaning | Examples | Result |
|---|---|---|---|
| `TransientError` | Might work if tried again | `ffmpeg` timeout, GPU out of memory or CUDA error | Retried with backoff |
| `PermanentError` | Will not improve on retry | Corrupt audio, no audio stream, empty audio | Job marked `FAILED` immediately |

The Celery task (`backend/worker/tasks.py`) applies the policy:

- **Temporary failure:** the job goes back to `QUEUED` with stage `waiting to retry` and the reason in `error`. The retry delay is 10 s, 20 s, 40 s, 80 s, 160 s and then 300 s at most. After `JOB_MAX_RETRIES` retries (3 by default, so up to four attempts in total) the job is marked `FAILED` with "Gave up after repeated temporary errors".
- **Permanent failure:** the job is marked `FAILED` and the readable reason is stored in `error`.
- **Unexpected exception:** the job is marked `FAILED` with a generic message, and the full traceback is logged.
- **Worker crash or restart:** the task is acknowledged late and rejected if the worker is lost, so the message returns to the queue and another worker picks it up.

Worker settings are chosen for long jobs: one job per process (`--concurrency=1`) and no prefetching, so a busy worker never holds work that an idle one could take.

### API error format

The API converts every failure, including validation errors and unexpected exceptions, to the same body, `{"error": {"code", "message"}}`. Stack traces are logged, never returned. See [API reference](api.md#errors).

---

## Speech-to-text engines

The pipeline depends on a `Transcriber` interface (`backend/engines/base.py`):

```python
class Transcriber(Protocol):
    name: str
    def load(self) -> None: ...
    def transcribe(self, audio_path: Path, *, language: str | None = None) -> Transcription: ...
```

`STT_ENGINE` selects the implementation (`backend/engines/factory.py`). The factory is cached, so a process loads its model once.

| Engine | Status | Use |
|---|---|---|
| `faster_whisper` | Implemented | Local Whisper inference via CTranslate2. The default. |
| `fake` | Implemented | A deterministic stand-in used by the tests. No model download. |
| `openai_compatible` | Not implemented | Accepted by the configuration, raises `NotImplementedError` when selected. |

**Device selection** (`backend/engines/device.py`): with `STT_DEVICE=auto` the engine uses the GPU when CUDA sees one and otherwise the CPU. The default precision is `int8` on CPU and `int8_float16` on GPU. If the GPU is present but its libraries cannot be loaded, `auto` falls back to the CPU and logs a warning; `STT_DEVICE=cuda` fails instead of falling back. The Docker images contain no CUDA libraries, so containers always use the CPU (see [development](development.md#using-a-gpu)).

**Audio loading:** the pipeline passes normalized 16 kHz mono WAV, which is read directly. Any other input is decoded with `ffmpeg`. The engine avoids faster-whisper's built-in decoder because it is incompatible with PyAV 15 and newer.

---

## Data model

Tables are defined in `backend/db/models.py` and created at API start-up.

```mermaid
erDiagram
    users ||--o{ jobs : uploads
    jobs ||--o{ segments : contains

    users {
        uuid id PK
        string username UK
        string full_name
        string password_hash
        string role
        bool is_active
        datetime created_at
    }
    jobs {
        uuid id PK
        uuid owner_id FK
        string filename
        int size_bytes
        string language_hint
        string status
        string stage
        float progress
        json stage_timings
        int attempts
        text error
        float duration_s
        string language
        json engine
        datetime created_at
        datetime updated_at
        datetime started_at
        datetime finished_at
    }
    segments {
        uuid job_id PK
        int idx PK
        float start_s
        float end_s
        text text
        float avg_logprob
    }
```

- **`users.role`** is `user` or `admin`. Users are created from the `SEED_USERS` setting on start-up; existing users are never modified, so later edits are not overwritten.
- **`jobs.owner_id`** is set to null if the user is deleted, which keeps the job and its transcript. Uploads made with an API key also have no owner.
- **`jobs.status`** is one of `QUEUED`, `PROCESSING`, `DONE`, `FAILED`, stored as text.
- **`segments`** belong to a job and are removed with it. Their primary key is `(job_id, idx)`.

**Schema changes:** tables are created with `create_all`, which adds missing tables but never alters existing ones. Before changing the schema of a database that holds data you want to keep, introduce migrations (Alembic is the planned tool).

---

## File storage

Files live under `DATA_DIR` (`./data` locally, `/data` in containers), one folder per job:

```
data/jobs/<job_id>/
  original.<ext>   the upload, kept for playback and download
  audio.wav        16 kHz mono WAV used as the speech-to-text input
```

The API and the worker must see the same directory; in Compose both mount `./data`. Production deployments with more than one host would replace this volume with object storage.

---

## Cross-cutting concerns

**Configuration** (`backend/config.py`) is a typed settings class read from environment variables and `.env`. Secrets are typed so they are not printed when settings are displayed, invalid values stop the application at start-up, and with `APP_ENV=prod` the application refuses to start while `API_KEY` or `AUTH_SECRET` still hold their placeholder values. See [configuration](configuration.md).

**Logging** (`backend/observability.py`) uses structlog. Output is JSON in containers and readable text in a local terminal. API log lines carry `request_id`; worker log lines carry `job_id` and the attempt number. Standard-library loggers (Uvicorn, Celery) are routed through the same formatter.

**Authentication** is a single dependency, `CurrentPrincipal`, used by every protected route. Routes never read headers themselves. See [security](security.md).

**CORS** is off by default. Setting `CORS_ORIGINS` allows a browser app on another origin to call the API.

**OpenAPI** documentation is generated from the route and schema definitions in `backend/api/` and `backend/schemas.py`, and published at `/docs`, `/redoc` and `/openapi.json`.

---

## Design decisions

| Decision | Reason |
|---|---|
| Job state in PostgreSQL, not in the Celery result backend | Status survives broker restarts, can be queried and reported on, and the broker stays a thin transport. |
| Only the job ID goes on the queue | Small messages, no stale copies of data, and retries always read current state. |
| Validate the upload in the request | Users learn about a bad file immediately instead of after a queue wait. |
| Engines behind an interface | Models can be swapped or added without touching the pipeline, and tests run with a fake engine. |
| Transient and permanent errors are separate types | The retry policy is decided in one place and bad input never wastes retries. |
| The web app only talks to the API | Everything it can do is available to other clients, and it can be replaced without touching the backend. |
| 404 for other users' recordings | Does not reveal whether an ID exists. |
| Late acknowledgement, one job per worker | A crashed worker's job is redelivered; long jobs do not block each other behind a prefetch. |
