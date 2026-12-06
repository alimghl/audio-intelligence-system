# Architecture

How the system is built and why. Settings are in [configuration](configuration.md); running it is in [operations](operations.md).

[![Architecture](architecture-image.png)](architecture-image.png)

## Components

| Component | Location | Responsibility |
|---|---|---|
| **API** | `backend/main.py`, `backend/api/` | Auth, upload validation, job creation, status, transcript and audio endpoints |
| **Worker** | `backend/worker/` | Celery worker (`--concurrency=1`, late acks) that consumes job IDs from Redis |
| **Pipeline** | `backend/pipeline/` | Audio preparation, pause-aligned chunking, runner, cleanup, quality checks, SRT export |
| **Engines** | `backend/engines/` | `Transcriber` protocol, `faster_whisper`, `openai_compatible` and `fake` engines, capabilities |
| **Database** | `backend/db/` | SQLAlchemy 2 models and start-up seeding |
| **Frontend** | `frontend/` | Thin Streamlit client that talks only to the REST API |

The API and worker share one Docker image; only the command differs.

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
    W->>F: Normalize to 16 kHz mono WAV, split long audio at pauses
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

## Pipeline

`process_job` (`backend/pipeline/runner.py`) runs timed stages and records `stage`, `progress` and `stage_timings` on the job. `split` runs only for long audio, so short recordings go straight from `normalize` to `transcribe`.

| Stage | Progress | Behavior |
|---|---|---|
| `normalize` | `0.08` | `ffmpeg` converts to 16 kHz mono WAV. With `AUDIO_PREPROCESS=true` it also removes rumble and evens out loudness, without trimming, so timestamps match the original. |
| `split` | `0.12` | Long audio only: recordings longer than `JOB_CHUNK_S + JOB_CHUNK_SEARCH_S` are cut into ~`JOB_CHUNK_S` pieces, each cut moved into the quietest pause nearby. The threshold is served as `chunk_threshold_s` by `GET /v1/capabilities`. |
| `transcribe` | `0.92` | Loads the cached engine first (warmed up on 1 s of silence, so GPU errors surface early), then transcribes piece by piece (`transcribe:i/n`) and checkpoints each piece to `chunks/NNNN.json`. A retry reuses matching checkpoints. Without a language hint, the first confident piece (≥ 60%) fixes the language for the rest. |
| `postprocess` | `0.95` | Fixes punctuation spacing, drops symbol-only lines and known Whisper silence hallucinations, merges repeats, fixes overlaps. |
| `save` | `1.00` | Stores the quality report (assessed just before), replaces the job's segments (idempotent) and marks `DONE`. `chunks/` is deleted afterwards. |

## Retries and errors

- **`TransientError`** (ffmpeg timeout, CUDA out of memory, API `429`/`5xx`/network): the job returns to `QUEUED` with stage `waiting to retry`. Backoff runs from 10 s up to 300 s, at most `JOB_MAX_RETRIES` times.
- **`PermanentError`** (corrupt media, no audio stream, rejected API credentials): the job fails at once.
- **Worker crash:** Celery `acks_late` and `reject_on_worker_lost` redeliver the job; `save` replaces segments, so a rerun is safe.

## Engines and capabilities

- Every engine implements `Transcriber` (`load()`, `transcribe()`).
- Each engine declares its formats, languages, auto-detect support and limits in `backend/engines/capabilities.py`.
- These are combined with `MAX_UPLOAD_MB` and `MAX_DURATION_S` and served at `GET /v1/capabilities`. The upload endpoint and the web app enforce the same answer.
- Audio is decoded from the normalized WAV directly, bypassing faster-whisper's PyAV decoder.

## Data

PostgreSQL tables:

- `users`: seeded from `SEED_USERS`; existing rows are never overwritten
- `jobs`: status, stage, progress, timings and the `quality` report
- `segments`: transcript lines, keyed by `(job_id, idx)`
- `app_logs`: stored log lines, pruned after `LOG_RETENTION_DAYS`

Files live under `DATA_DIR`; see [storage](operations.md#storage).

## Design decisions

| Decision | Rationale |
|---|---|
| Job state in PostgreSQL; Redis carries only `job_id` | Status, progress and retries survive broker restarts and stay queryable. |
| Validate uploads before queuing | Bad files are rejected at once, not after a queue wait. |
| Separate transient and permanent errors | One retry policy; no retries wasted on bad input. |
| `404` for other users' jobs | Job IDs cannot be probed. |
| Audio-only uploads | No bandwidth wasted on video streams that would be discarded. |
| Quality flags never fail a job | Weak transcripts stay available with a `needs_review` flag. |
| Thin Streamlit client | All rules live in the API, so another frontend can replace it. |

## Limitations

- **No migrations:** tables are created on start-up; add Alembic before changing schemas with real data.
- **Single host:** API and worker share a local `./data` folder; several hosts need shared or object storage.
- **Containers run on CPU:** for a GPU, run the worker on the host ([development](development.md#using-a-local-nvidia-gpu)).

Security gaps are listed in [security](security.md#known-limitations); planned work is in the [README](../README.md#next-plans).
