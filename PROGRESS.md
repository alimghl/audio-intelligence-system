# Project Progress

Async audio transcription pipeline: upload audio → background job → timestamped transcript → Q&A over the transcript with `[mm:ss]` citations.

_Last updated: 2026-12-03_

## At a glance

| Area | Status |
|---|---|
| Scaffold, tooling, Docker Compose stack | ✅ Done |
| Logging, config, auth, error format, API schemas | ✅ Done |
| Speech-to-text engines (faster-whisper, fake, GPU→CPU fallback) | ✅ Done (real-model test not run yet) |
| Audio validation and normalization (ffprobe / ffmpeg) | ⬜ Not started |
| Database (jobs, segments, chunks) | ⬜ Not started |
| Job API + Celery worker (end-to-end transcription) | ⬜ Not started |
| Streamlit UI | ⬜ Placeholder only |
| Long audio (chunking, checkpoints, retries, progress) | ⬜ Not started |
| Q&A over transcripts (embeddings, pgvector, citations) | ⬜ Not started |
| CI, README, demo | ⬜ Not started |

**Health:** `make test` → 30 passed, 1 deselected (slow real-model test). `make lint` → clean.

## Roadmap

| Step | Scope | Status |
|---|---|---|
| 01–06 | Environment, scaffold, uv, config, Docker, Compose stack | ✅ `e76bd81` |
| 07 | Structured logging, API schemas, auth principal, CORS, error envelope | ✅ `19cc30a` |
| 08 | STT engines: `Transcriber` protocol, batched faster-whisper, GPU→CPU fallback, fake engine, CLI | ✅ `7e17cc9`, `7371201` |
| 09 | Audio: ffprobe validation, ffmpeg → 16 kHz mono WAV, fail fast on corrupt input | ⬜ Next |
| 10 | DB: `jobs` + `segments` tables, repository layer | ⬜ |
| 11 | API + worker: upload, status, result (json/srt), audio. **Milestone A: end-to-end** | ⬜ |
| 12 | Streamlit UI: upload/record, live status, transcript table, click-to-play, SRT download. **Milestone B** | ⬜ |
| 13 | Long audio: ~10 min chunks at silence, checkpoints, retry with backoff, progress % | ⬜ |
| 14 | Q&A: chunks → fastembed → pgvector, `/ask` with citations, extractive fallback | ⬜ |
| 15 | Ship: GitHub Actions CI, README, demo video | ⬜ |

Steps 13 and 14 are the stretch goals (Milestone C). If time runs short they can be described in the README instead of built.

## What is built

### Scaffold and infrastructure
- Python 3.14, uv lockfile, Ruff, pytest, Make targets for every workflow ([Makefile](Makefile)).
- Multi-stage [Dockerfile](Dockerfile): `backend` image (API + worker, with ffmpeg) and `frontend` image (Streamlit). Non-root user.
- [docker-compose.yml](docker-compose.yml): `api`, `worker`, `frontend`, `postgres` (pgvector, pg17), `redis`, with health checks and shared `data/` + `models/` volumes.
- [.env.example](.env.example) documents every setting; [scripts/check_ports.sh](scripts/check_ports.sh) checks for port conflicts.
- Optional `gpu` dependency group plus `make worker-gpu`, `make gpu-check`, `make stt-gpu`.

### Cross-cutting foundations
- **Config** ([backend/config.py](backend/config.py)): typed pydantic-settings, secrets as `SecretStr`, invalid values fail at startup.
- **Logging** ([backend/observability.py](backend/observability.py)): structlog JSON logs with `request_id` (and `job_id` later) bound to every line.
- **Auth** ([backend/security.py](backend/security.py)): `X-API-Key` checked in constant time behind one `get_principal()` dependency, so JWT/OIDC can be added without touching routes.
- **Errors** ([backend/main.py](backend/main.py), [backend/errors.py](backend/errors.py)): one envelope `{"error": {"code", "message"}}`, no stack traces in responses; `TransientError` (retry) vs `PermanentError` (fail fast).
- **Request IDs**: incoming `X-Request-ID` is validated (no log injection) or generated, and returned on the response.
- **CORS**: off by default, enabled by `CORS_ORIGINS`.
- **API contract** ([backend/schemas.py](backend/schemas.py)): `Segment`, `Chunk`, `TranscriptResult`, `JobCreated`, `JobDetail`, `AskRequest`/`AskResponse`, `Citation`, with timestamp validation.
- **Routes live today:** `GET /health` (public), `GET /v1/whoami` (API key).

### Speech-to-text engines
- [backend/engines/base.py](backend/engines/base.py): `Transcriber` protocol and `Transcription` result. The pipeline depends only on this.
- [backend/engines/faster_whisper_engine.py](backend/engines/faster_whisper_engine.py): batched inference with `without_timestamps=False` for fine-grained segments, model warm-up on load, thread-safe lazy loading.
- [backend/engines/device.py](backend/engines/device.py): `STT_DEVICE=auto|cpu|cuda` and compute-type selection. `auto` falls back to CPU if the GPU fails; `cuda` fails fast.
- Error mapping: missing file / decode error → `PermanentError`; CUDA / out-of-memory → `TransientError`.
- [backend/engines/fake.py](backend/engines/fake.py): deterministic engine for tests and CI (no model download, no network).
- [backend/engines/factory.py](backend/engines/factory.py): one cached engine per process; faster-whisper is imported lazily so the API process never loads it.
- CLI: `make stt FILE=...` / `make stt-gpu FILE=...`.

### Tests
| File | Covers |
|---|---|
| `tests/unit/test_smoke.py` | Health endpoint |
| `tests/unit/test_api_basics.py` | Error envelope, request IDs, CORS |
| `tests/unit/test_security.py` | API key accepted / rejected, public health route |
| `tests/unit/test_config.py` | CORS parsing, empty values, invalid STT engine |
| `tests/unit/test_schemas.py` | Timestamp and Q&A input validation |
| `tests/unit/test_engines.py` | Fake engine, segment mapping, factory caching, GPU fallback, error mapping |
| `tests/integration/test_whisper_real.py` | Real `tiny.en` model on `samples/jfk.flac` (`make test-slow`) |

## What is left

### Speech-to-text engines: verify on real audio
- [x] Commit the engine layer.
- [ ] Download samples (`samples/jfk.flac`, `samples/multilingual.mp3`) and run `make test-slow`.
- [ ] Confirm the GPU path: `make stt-gpu FILE=samples/jfk.flac`.

### Step 09: audio validation and normalization
- [ ] `ffprobe` check: readable, has an audio stream, duration ≤ `MAX_DURATION_S` (3 h).
- [ ] Upload size limit `MAX_UPLOAD_MB` (500 MB).
- [ ] `ffmpeg` → 16 kHz mono WAV; argument lists only, always a timeout.
- [ ] Corrupt / unsupported input → `PermanentError` with a clear message.
- [ ] Unit tests with small generated audio files.

### Step 10: database
- [ ] SQLAlchemy 2 models: `jobs` (status, progress, stage, stage timings, error, language, duration) and `segments`.
- [ ] Session setup and repository functions.
- [ ] Schema creation on startup (or migrations).

### Step 11: job API and worker (Milestone A)
- [ ] `POST /v1/transcriptions` (multipart) → `202` + `job_id`.
- [ ] `GET /v1/transcriptions/{id}`: status, progress, stage timings, error.
- [ ] `GET /v1/transcriptions/{id}/result?format=json|srt`.
- [ ] `GET /v1/transcriptions/{id}/audio` for the player.
- [ ] Celery task: normalize → transcribe → save; `acks_late`, retry `TransientError` with backoff, fail fast on `PermanentError`.
- [ ] Bind `job_id` into worker logs.
- [ ] Unit tests with the fake engine; one end-to-end check through Docker Compose.

### Step 12: Streamlit UI (Milestone B)
- [ ] Upload or record audio.
- [ ] Poll and show live status / progress.
- [ ] Transcript table; clicking a row plays the audio from that timestamp.
- [ ] SRT download. No business logic in the frontend; base URL from `API_URL`.

### Step 13: long audio
- [ ] Split into ~10-minute chunks at silence (`JOB_CHUNK_S`).
- [ ] Checkpoint each chunk so a retry resumes instead of restarting.
- [ ] Offset timestamps so they keep increasing across chunks.
- [ ] Report progress %.

### Step 14: Q&A over transcripts
- [ ] Build ~45–60 s timestamped chunks from segments.
- [ ] Embed with fastembed `bge-small-en-v1.5` (384-dim), store in pgvector.
- [ ] `POST /v1/transcriptions/{id}/ask` → answer with `[mm:ss]` citations.
- [ ] Extractive mode when no LLM key is set (return matching chunks with timestamps).
- [ ] UI: clicking a citation plays the audio there.

### Step 15: ship
- [ ] GitHub Actions CI: lint + unit tests.
- [ ] README: setup, architecture, API usage, design decisions, out-of-scope list.
- [ ] Demo video.

## Open issues and decisions

- `STT_ENGINE=openai_compatible` is accepted by config but raises `NotImplementedError`. Build it in step 13 if time allows, otherwise remove the option.
- Local runs ignore `HF_HOME` from `.env` (pydantic-settings does not export it to the environment), so models cache in `~/.cache/huggingface`. Fix in step 15.
- `nvidia-cudnn-cu12` in the `gpu` group is probably unneeded (CTranslate2 4.9.1 only loads `libcublas.so.12`). Verify and drop.
- `API_KEY` defaults to `change-me`. Consider rejecting that value when `APP_ENV=prod`.
- `MAX_UPLOAD_MB`, `MAX_DURATION_S`, `JOB_CHUNK_S` and the `llm_enabled` flag are defined but not used yet (steps 09, 13, 14).
- The Celery app has a broker but no tasks or result handling yet (step 11).
- [README.md](README.md) is a title only.

## Out of scope (documented, not built)

JWT/RBAC and user accounts, S3 storage, Kubernetes/Terraform, speaker diarization, PII redaction, webhooks, real-time streaming, model evaluation script, React frontend.
