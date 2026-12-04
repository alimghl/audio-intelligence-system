# Architecture

## Components

| Component | Location | Responsibility |
|---|---|---|
| **API** | `backend/main.py`, `backend/api/` | Auth, upload validation, job creation, status/transcript/audio endpoints. |
| **Worker** | `backend/worker/` | Celery worker (`--concurrency=1`, late acks) consuming job IDs from Redis. |
| **Pipeline** | `backend/pipeline/` | Audio normalization, pause-aligned chunking, runner, cleanup, quality checks, SRT export. |
| **Engines** | `backend/engines/` | `Transcriber` protocol + implementations (`faster_whisper`, `openai_compatible`, `fake`) and capabilities. |
| **Database** | `backend/db/` | SQLAlchemy 2 models (`users`, `jobs`, `segments`, `app_logs`) in PostgreSQL 17. |
| **Frontend** | `frontend/` | Thin Streamlit client; talks exclusively to the REST API. |

API and worker share the `backend` Docker image; only the entrypoint command differs.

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
    A->>A: Auth, extension/language check, stream to disk, ffprobe
    A->>D: Insert job (QUEUED)
    A->>R: Enqueue job_id
    A-->>C: 202 Accepted (job_id)

    R->>W: Deliver job_id
    W->>D: Mark PROCESSING, increment attempts
    W->>F: Normalize to 16 kHz mono WAV, split at pauses
    W->>W: Load model, transcribe chunks (checkpoint each)
    W->>D: Post-process, assess quality, save segments, mark DONE

    loop until DONE or FAILED
        C->>A: GET /v1/transcriptions/{id}
        A->>D: Read job state
        A-->>C: status, stage, progress
    end
    C->>A: GET /v1/transcriptions/{id}/result
    A-->>C: JSON segments or SRT
```

## Pipeline & long-audio handling

`process_job` (`backend/pipeline/runner.py`) runs six timed stages, updating `progress` and `stage_timings` in PostgreSQL:

| Stage | Progress | Behavior |
|---|---|---|
| `normalize` | `0.08` | `ffmpeg` converts input to 16 kHz mono WAV (atomic rename). When `AUDIO_PREPROCESS=true`, applies an 80 Hz high-pass filter and EBU R128 loudness normalization without trimming, preserving original timestamps. |
| `split` | `0.10` | Splits recordings longer than `JOB_CHUNK_S + JOB_CHUNK_SEARCH_S` evenly into ~`JOB_CHUNK_S` (600 s) chunks, shifting cuts up to `JOB_CHUNK_SEARCH_S` (60 s) into the quietest nearby pause. |
| `load_model` | `0.15` | Loads the cached STT engine and warms it up on 1 s of silence so GPU/driver errors surface early. |
| `transcribe` | `0.92` | Transcribes chunk by chunk (multi-piece jobs report `transcribe:i/n`), writing checkpoints to `chunks/NNNN.json` and stitching chunk timestamps. Retries reuse matching checkpoints. If no language hint was given, the first confident chunk (>= 60%) locks the language for the remaining chunks. |
| `postprocess` | `0.95` | Trims punctuation spacing, drops symbol-only lines and known Whisper silence hallucinations, collapses consecutive duplicates, and fixes overlaps. |
| `save` | `1.00` | Replaces existing segments for the job (idempotent), stores the quality report, and marks `DONE`. |

`quality.assess` runs just before `save`; `chunks/` is deleted after it.

## Retries & error handling

- `TransientError` (`ffmpeg` timeout, CUDA/OOM, OpenAI-compatible `429`/`5xx`/network errors) -> job returns to `QUEUED` (`stage = "waiting to retry"`) with exponential backoff (10 s up to 300 s, max `JOB_MAX_RETRIES=3`).
- `PermanentError` (corrupt media, no audio stream, invalid API credentials) -> job fails immediately (`FAILED`) without retrying.
- Worker crashes are handled via Celery `acks_late` + `reject_on_worker_lost`, and segment replacement on `save` keeps retries idempotent.

## STT engines & capabilities

All engines implement the `Transcriber` protocol (`load()`, `transcribe()`). Engine capabilities (accepted formats, supported languages, auto-detect support, limits) are declared statically in `backend/engines/capabilities.py`, combined with service limits (`MAX_UPLOAD_MB`, `MAX_DURATION_S`), and exposed via `GET /v1/capabilities`. The upload endpoint and Streamlit UI both enforce the same response.

Audio is decoded directly from the normalized WAV (bypassing `faster-whisper`'s PyAV decoder for PyAV 15 compatibility).

## Data & storage

- **PostgreSQL:** `users` (seeded from `SEED_USERS` on startup without overwriting existing rows), `jobs` (status, stage, progress, timings, `quality` JSON), `segments` (PK `(job_id, idx)`), and `app_logs` (DB log sink with `LOG_RETENTION_DAYS` pruning).
- **Disk (`DATA_DIR`):** `data/jobs/<job_id>/` stores `original.<ext>` (for downloads/playback), `audio.wav`, and temporary `chunks/`.

## Design decisions

| Decision | Rationale |
|---|---|
| Job state in PostgreSQL; Redis carries only `job_id` | Status, progress, and retries survive broker restarts and stay queryable via SQL. |
| Validate uploads synchronously before queuing | Rejects unsupported extensions, oversized streams, and non-audio files immediately instead of after a queue wait. |
| Separate `TransientError` and `PermanentError` | Centralizes retry policy and avoids wasting retries on bad input. |
| `404` on unauthorized job IDs | Prevents existence probing across user accounts. |
| Audio-only uploads | Rejects video containers up front so bandwidth isn't wasted uploading unused video streams. |
| Quality flags never fail a job | Low-confidence or language-mismatched transcripts remain accessible with a `needs_review` flag and plain-language warning. |
| Thin Streamlit client | Keeps all auth, validation, and business rules in the API so another frontend can drop in without backend changes. |
