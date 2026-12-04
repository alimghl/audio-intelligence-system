# Project Progress

Async audio transcription pipeline: upload audio → background job → timestamped transcript → Q&A over the transcript with `[mm:ss]` citations.

_Last updated: 2026-12-03_

## At a glance

| Area | Status |
|---|---|
| Scaffold, tooling, Docker Compose stack | ✅ Done |
| Logging, config, error format, API schemas | ✅ Done |
| Speech-to-text engines (faster-whisper, fake, GPU→CPU fallback) | ✅ Done |
| Users and login (seeded from `.env`, Bearer tokens, roles) | ✅ Done |
| Audio validation and normalization (ffprobe / ffmpeg) | ✅ Done |
| Database (users, jobs, segments) | ✅ Done |
| Job API + Celery worker (end-to-end transcription) | ✅ Done — **Milestone A** |
| Streamlit UI (login, library, subtitles with click-to-play) | ✅ Done — **Milestone B** |
| Long audio (chunking, checkpoints, progress per chunk) | ⬜ Not started |
| Q&A over transcripts (embeddings, pgvector, citations) | ⬜ Not started |
| CI, README, demo | ⬜ Not started |

**Health:** `make test` → 80 passed, 1 deselected (slow real-model test). `make lint` → clean.

**Verified with real audio:** an 88 s call recording (`assets/sample.mp3`) went through the Docker stack end to end (upload → normalize → Whisper `small` on CPU → 32 timestamped lines, English detected) in 18 s, and the subtitle page plays the selected line.

## Roadmap

| Step | Scope | Status |
|---|---|---|
| 01–06 | Environment, scaffold, uv, config, Docker, Compose stack | ✅ `e76bd81` |
| 07 | Structured logging, API schemas, auth principal, CORS, error envelope | ✅ `19cc30a` |
| 08 | STT engines: `Transcriber` protocol, batched faster-whisper, GPU→CPU fallback, fake engine, CLI | ✅ `7e17cc9`, `7371201` |
| 09 | Audio: ffprobe validation, ffmpeg → 16 kHz mono WAV, fail fast on corrupt input | ✅ Uncommitted |
| 10 | DB: users, jobs, segments; seeding from `.env` | ✅ Uncommitted |
| 11 | API + worker: login, upload, list, status, result (json/srt), audio. **Milestone A** | ✅ Uncommitted |
| 12 | Streamlit UI: themed login, library, live status, subtitles with click-to-play, downloads. **Milestone B** | ✅ Uncommitted |
| 13 | Long audio: ~10 min chunks at silence, checkpoints, progress per chunk | ⬜ Next |
| 14 | Q&A: chunks → fastembed → pgvector, `/ask` with citations, extractive fallback | ⬜ |
| 15 | Ship: GitHub Actions CI, README, demo video | ⬜ |

Steps 13 and 14 are the stretch goals (Milestone C). If time runs short they can be described in the README instead of built.

## How to run it

```bash
docker compose up -d --build      # api :8000, ui :8501, worker, postgres, redis
```

Open http://localhost:8501 and sign in with a user from `SEED_USERS` in `.env`. API docs: http://localhost:8000/docs.

Local development without Docker for the app processes: `make infra`, then `make api`, `make worker` (or `make worker-gpu`) and `make frontend` in separate terminals.

## What is built

### Scaffold and infrastructure
- Python 3.14, uv lockfile, Ruff, pytest, Make targets for every workflow ([Makefile](Makefile)).
- Multi-stage [Dockerfile](Dockerfile): `backend` image (API + worker, with ffmpeg) and `frontend` image (Streamlit with its theme). Non-root user.
- [docker-compose.yml](docker-compose.yml): `api`, `worker`, `frontend`, `postgres` (pgvector, pg17), `redis`, with health checks and shared `data/` + `models/` volumes.
- [.env.example](.env.example) documents every setting; [scripts/check_ports.sh](scripts/check_ports.sh) checks for port conflicts.

### Cross-cutting foundations
- **Config** ([backend/config.py](backend/config.py)): typed pydantic-settings, secrets as `SecretStr`, invalid values fail at startup. With `APP_ENV=prod` the app refuses to start on the default `API_KEY` or `AUTH_SECRET`.
- **Logging** ([backend/observability.py](backend/observability.py)): structlog JSON logs with `request_id` on API lines and `job_id` on worker lines.
- **Errors** ([backend/main.py](backend/main.py), [backend/errors.py](backend/errors.py)): one envelope `{"error": {"code", "message"}}`, no stack traces in responses; `TransientError` (retry) vs `PermanentError` (fail fast).
- **CORS**: off by default, enabled by `CORS_ORIGINS`.

### Users and authentication
- Users are listed as JSON in `SEED_USERS` and inserted on API startup if missing; existing users are never modified, so a future user-management screen will not be overwritten ([backend/db/setup.py](backend/db/setup.py)).
- Passwords are stored as salted scrypt hashes; login checks run in constant time and do not reveal which usernames exist ([backend/security.py](backend/security.py)).
- `POST /v1/auth/login` returns a signed JWT (HS256, `AUTH_SECRET`, `AUTH_TOKEN_TTL_MIN`). `GET /v1/auth/me` returns the profile.
- One `get_principal()` dependency accepts either a Bearer token (users) or `X-API-Key` (service clients).
- Roles: `user` sees only their own recordings; `admin` and service clients see all.
- `GET /v1/admin/overview` (admin and service clients only) returns totals, a 14-day upload trend, detected languages and per-user usage ([backend/api/admin.py](backend/api/admin.py)). Job summaries carry the uploader's username and full name.

### Database
- SQLAlchemy 2 models ([backend/db/models.py](backend/db/models.py)): `users`, `jobs` (status, stage, progress, per-stage timings, attempts, error, duration, language, engine) and `segments`.
- Postgres is the source of truth for job state; Celery only carries the job ID.
- Tables are created on startup with `create_all`. Alembic is the planned next step before any schema change on real data.

### Audio pre-processing
- [backend/pipeline/audio.py](backend/pipeline/audio.py): `probe()` reads duration and codec with ffprobe; `normalize()` converts any input to 16 kHz mono 16-bit WAV with ffmpeg. Argument lists only, always a timeout, atomic writes.
- Unreadable files, files without an audio stream and empty audio raise `PermanentError`; ffmpeg timeouts raise `TransientError`.

### Transcription API and worker
- `POST /v1/transcriptions`: multipart upload, extension allow-list (415), size limit while streaming to disk (413), ffprobe check and duration limit (422), then `202` + `job_id`. If the queue is down the job is marked failed and the API returns 503.
- `GET /v1/transcriptions/{id}/audio-link` returns a one-hour signed URL under `/v1/media/{id}/audio` that browsers can stream and seek (Range requests) without auth headers.
- `GET /v1/transcriptions`, `GET /v1/transcriptions/{id}`, `GET /v1/transcriptions/{id}/result?format=json|srt`, `GET /v1/transcriptions/{id}/audio`. Other users' jobs return 404.
- Celery task ([backend/worker/tasks.py](backend/worker/tasks.py)): late acks, one job per worker process, exponential backoff (10 s → 5 min) for `TransientError` up to `JOB_MAX_RETRIES`, immediate failure for `PermanentError`, crash-safe failure marking.
- Pipeline runner ([backend/pipeline/runner.py](backend/pipeline/runner.py)): stages `normalize → load_model → transcribe → save`, each timed and reflected in the job's progress. Re-running a job replaces its segments, so retries are idempotent. New stages (pre-processing, chunking, indexing) slot in here.
- SRT export ([backend/pipeline/subtitles.py](backend/pipeline/subtitles.py)).

### Speech-to-text engines
- `Transcriber` protocol, batched faster-whisper with fine-grained timestamps, audio read directly from the normalized WAV (ffmpeg for other inputs; faster-whisper's PyAV decoder breaks on PyAV 15+), `STT_DEVICE=auto` GPU→CPU fallback, error mapping to the retry policy, deterministic fake engine, cached lazy factory, CLI (`make stt FILE=...`).

### Streamlit UI
- Quiet light theme: neutral surfaces, one teal accent and the system font. Lucide icons. Theme in [.streamlit/config.toml](.streamlit/config.toml), shared CSS in [frontend/styles.py](frontend/styles.py).
- Sign-in: split screen with a product panel and the form; the sidebar is hidden until signed in. Administrators land on the dashboard, everyone else on the upload page.
- Sidebar: a full-height column with "New transcription" (opens an upload dialog), navigation, a recordings list that filters while you type, and the account card (avatar, name, sign-out) pinned to the bottom. It collapses to an icon rail; hovering the logo in the rail expands it again.
- Overview: a central drop zone with language choice, a live "Processing now" queue and recent recordings as hoverable rows with an Open button. Administrators see recent uploads from all users, with the uploader and status.
- Dashboard (administrators only): headline metrics, uploads per day, languages, per-user usage and a filterable table of every recording with its uploader and status ([frontend/views/dashboard.py](frontend/views/dashboard.py)).
- Recording page: header with status and file chips; while processing, a five-step live stepper (uploaded → preparing audio → loading model → transcribing → saving) with timings; when done, the interactive transcript.
- Transcript player ([frontend/transcript_player.py](frontend/transcript_player.py)): custom audio bar with seek track and speed control, click any line to play it from its exact start, the current line highlights and the list follows playback, instant search with highlighted matches, keyboard shortcuts, and amber markers on lines Whisper was unsure about. Audio streams from a signed API link with Range support, so seeking works on long files.
- Right panel (collapsible sections): summary (lines, words, pace, lines to review), exports (SRT, TXT, JSON), per-stage processing time for administrators and job details (model, device, attempts).
- The UI only talks to the API ([frontend/api_client.py](frontend/api_client.py)). `PUBLIC_API_URL` is the address the browser uses for audio links.

### Tests
| File | Covers |
|---|---|
| `tests/unit/test_smoke.py`, `test_api_basics.py` | Health, error envelope, request IDs, CORS |
| `tests/unit/test_security.py`, `test_auth.py` | API key, Bearer tokens, password hashing, login, seeding |
| `tests/unit/test_config.py`, `test_schemas.py` | Settings parsing and validation |
| `tests/unit/test_engines.py` | Fake engine, segment mapping, factory, GPU fallback, error mapping |
| `tests/unit/test_audio.py` | ffprobe/ffmpeg on real generated audio, corrupt and video-only files |
| `tests/unit/test_transcriptions_api.py` | Upload → process → result/SRT/audio, ownership, 409/413/415/422/503 |
| `tests/unit/test_admin_api.py` | Admin-only access, per-user usage, trend and uploader names |
| `tests/unit/test_pipeline.py` | Stages, idempotent re-runs, task failure and retry policy, SRT format |
| `tests/integration/test_whisper_real.py` | Real `tiny.en` model on `samples/jfk.flac` (`make test-slow`) |

Tests that need ffmpeg are skipped automatically when it is not installed.

## What is left

### Step 13: long audio
- [ ] Split normalized audio into ~10-minute chunks at silence (`JOB_CHUNK_S`).
- [ ] Transcribe chunk by chunk and checkpoint each one, so a retry resumes instead of restarting.
- [ ] Offset timestamps so they keep increasing across chunks.
- [ ] Report progress per chunk.

### Step 14: Q&A over transcripts
- [ ] Build ~45–60 s timestamped chunks from segments (post-processing stage).
- [ ] Embed with fastembed `bge-small-en-v1.5` (384-dim), store in pgvector.
- [ ] `POST /v1/transcriptions/{id}/ask` → answer with `[mm:ss]` citations.
- [ ] Extractive mode when no LLM key is set.
- [ ] UI: ask box on the detail page; clicking a citation plays the audio there.

### Step 15: ship
- [ ] GitHub Actions CI: lint + unit tests (install ffmpeg in the runner).
- [ ] README: setup, architecture, API usage, design decisions, out-of-scope list.
- [ ] Demo video.

## Open issues and decisions

- GPU: `make gpu-check` finds the GTX 1650 (`int8_float16` supported). Next: `make stt-gpu FILE=assets/sample.mp3`, then run `make worker-gpu` instead of the Docker worker to transcribe uploads on the GPU.
- The first job on a fresh machine downloads the Whisper model (`small` ≈ 480 MB), so it takes noticeably longer; the UI shows a "Loading the speech model" stage meanwhile. Docker and local runs share the cache in `models/`.
- Add a "retry" action for failed jobs (the job record and audio are kept, so it only needs to re-queue).
- Uploads pass through Streamlit's memory before reaching the API. Fine for the 500 MB limit; a browser-direct upload would remove this.
- Streamlit keeps the sign-in in the browser session, so a page refresh signs the user out. Tokens are stateless and cannot be revoked before expiry.
- Schema changes need Alembic migrations once there is data worth keeping.
- `STT_ENGINE=openai_compatible` is accepted by config but raises `NotImplementedError`. Build it in step 13 if time allows, otherwise remove the option.

## Out of scope (documented, not built)

User-management screens and self-service sign-up, OIDC/SSO, S3 storage, Kubernetes/Terraform, speaker diarization, PII redaction, webhooks, real-time streaming, model evaluation script, React frontend.
