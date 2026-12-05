# Configuration

All configuration comes from environment variables. For local and Docker use, put them in a `.env` file in the repository root; copy [`.env.example`](../.env.example) to start. Real environment variables take precedence over `.env`.

Settings are validated when the application starts. An invalid value (for example `STT_DEVICE=gpu` or malformed `SEED_USERS`) stops the process with a message that names the setting, rather than failing later.

## Contents

- [Application](#application)
- [Authentication and users](#authentication-and-users)
- [Infrastructure](#infrastructure)
- [Speech-to-text](#speech-to-text)
- [Audio processing](#audio-processing)
- [Limits and job handling](#limits-and-job-handling)
- [Docker Compose host ports](#docker-compose-host-ports)
- [Web app](#web-app)
- [Reserved settings](#reserved-settings)
- [Production checklist](#production-checklist)

---

## Application

| Variable | Default | Description |
|---|---|---|
| `APP_ENV` | `local` | `local`, `test` or `prod`. In `prod` the application refuses to start while `API_KEY` is still `change-me` or `AUTH_SECRET` is unset (the built-in development value). The `AUTH_SECRET` placeholder in `.env.example` is not detected, so always replace it. In `local` with a terminal attached, logs are printed in a readable format instead of JSON. |
| `LOG_LEVEL` | `INFO` | Standard Python level: `DEBUG`, `INFO`, `WARNING`, `ERROR`. |
| `LOG_TO_DB` | `true` | Also store INFO-and-above log lines in the database, for the administrator log viewer and `GET /v1/admin/logs`. |
| `LOG_RETENTION_DAYS` | `14` | How long stored log lines are kept. Minimum 1. |
| `API_KEY` | `change-me` | Secret for service clients, sent as `X-API-Key`. |
| `DATA_DIR` | `./data` | Where uploads and converted audio are stored. Containers use `/data`, mapped to `./data`. The API and the worker must share it. |
| `CORS_ORIGINS` | empty | Comma-separated list of origins allowed to call the API from a browser, for example `http://localhost:3000`. Leave empty unless a browser app on another origin calls the API directly. The bundled web app does not need it. |

## Authentication and users

| Variable | Default | Description |
|---|---|---|
| `AUTH_SECRET` | development placeholder | Key that signs login tokens and audio links. Use a long random value, for example `openssl rand -hex 32`. Changing it signs everyone out and invalidates outstanding audio links. |
| `AUTH_TOKEN_TTL_MIN` | `720` | Token lifetime in minutes (12 hours). Minimum 5. |
| `SEED_USERS` | empty | JSON list of accounts created on start-up if they do not exist. See below. |

### `SEED_USERS`

```
SEED_USERS='[{"username": "admin", "password": "a-long-password", "role": "admin", "full_name": "Administrator"},
             {"username": "demo", "password": "another-password", "role": "user", "full_name": "Demo User"}]'
```

| Field | Required | Rules |
|---|---|---|
| `username` | yes | 3 to 64 characters from `a-z A-Z 0-9 _ . @ -` |
| `password` | yes | At least 8 characters. Stored only as a salted hash. |
| `role` | no | `user` (default) or `admin` |
| `full_name` | no | Up to 128 characters, shown in the web app |

**Important:** seeding only creates users that do not exist yet. **Editing a password or role in `SEED_USERS` later has no effect on an account that already exists.** To change an existing password, see [Changing a password](security.md#changing-a-password).

## Infrastructure

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://app:app@localhost:5432/transcripts` | SQLAlchemy URL of the database. Compose overrides it to point at the `postgres` container. |
| `REDIS_URL` | `redis://localhost:6379/0` | Celery broker. Compose overrides it to point at the `redis` container. |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | `app`, `app`, `transcripts` (from `.env.example`) | Credentials and database name used to create the Compose database. Compose builds the container's `DATABASE_URL` from them. |

Compose replaces `DATABASE_URL`, `REDIS_URL`, `DATA_DIR`, `HF_HOME` and `STT_DEVICE` inside the API and worker containers, so the localhost values in `.env` are used only when you run the processes directly on your machine.

## Speech-to-text

| Variable | Default | Description |
|---|---|---|
| `STT_ENGINE` | `faster_whisper` | `faster_whisper` runs Whisper on this machine; `openai_compatible` sends the audio to any OpenAI-compatible transcription API (see [below](#speech-to-text-over-an-openai-compatible-api)); `fake` returns a fixed transcript without a model and is intended for tests. |
| `STT_MODEL` | `small` | Whisper model name, for example `tiny`, `base`, `small`, `medium`, `large-v3`, `turbo`. Larger models are more accurate and slower. `small` (~480 MB) is preloaded during `docker compose build`; other models download on first use. English-only variants (`small.en` and so on) accept only English and cannot detect the language; the web app and the upload endpoint follow automatically (see [`GET /v1/capabilities`](api.md#get-v1capabilities)). |
| `STT_DEVICE` | `auto` | `auto` uses a GPU when available and falls back to the CPU, `cpu` forces the CPU, `cuda` requires a GPU and fails if it cannot be used. Containers always run on the CPU. |
| `STT_COMPUTE_TYPE` | `auto` | Numeric precision. `auto` selects `int8` on CPU and `int8_float16` on GPU. An unsupported choice falls back to that default with a warning. |
| `STT_BATCH_SIZE` | `4` | Audio segments processed together. Higher values use more memory and can be faster. If a GPU runs out of memory, the job is retried; lower this value to avoid it. |
| `HF_HOME` | unset | Model cache. Models are stored under `<HF_HOME>/hub`. Compose and `.env.example` use `./models` so containers and local runs share downloads. |

### Speech-to-text over an OpenAI-compatible API

With `STT_ENGINE=openai_compatible` the worker sends each piece of audio to `POST {STT_API_BASE_URL}/audio/transcriptions`, the endpoint the OpenAI API defines and many services implement. The worker needs no GPU and no model download. `STT_MODEL`, `STT_DEVICE`, `STT_COMPUTE_TYPE` and `STT_BATCH_SIZE` are then ignored. Nothing about a particular provider is built in: the address and model are **required**, and the application refuses to start without them.

| Variable | Default | Description |
|---|---|---|
| `STT_API_BASE_URL` | none, **required** | The API root, ending before `/audio/transcriptions`. |
| `STT_API_MODEL` | none, **required** | A model ID the service offers. It must support `response_format=verbose_json` with segment timestamps, which every Whisper model does. |
| `STT_API_KEY` | unset | Sent as `Authorization: Bearer <key>` when set. Hosted services need one; self-hosted servers often do not. Keep it in `.env`, never in version control. |
| `STT_API_TIMEOUT_S` | `300` | Seconds to wait for one piece. A timeout is retried like any temporary failure. |
| `STT_API_MAX_UPLOAD_MB` | `25` | The service's file size limit. A piece over it fails with advice instead of being sent. |
| `STT_API_UPLOAD_FORMAT` | `flac` | `flac`, `wav` or `mp3`: how each piece is encoded for upload. FLAC is lossless and about half the size of WAV. |
| `STT_API_LANGUAGES` | empty | Comma-separated ISO codes the model supports. Empty means every Whisper language. With a single code, automatic detection is turned off and that language is required, as for the `.en` models. |
| `STT_API_NO_SPEECH_PROB` | `0.6` | Segments the model marks as probably silent (no-speech probability above this, and low confidence) are dropped, Whisper's own rule. `1` keeps every segment. |

Examples:

| Service | `STT_API_BASE_URL` | `STT_API_MODEL` (example) | `STT_API_KEY` |
|---|---|---|---|
| Groq | `https://api.groq.com/openai/v1` | `whisper-large-v3-turbo` | Required |
| OpenAI | `https://api.openai.com/v1` | `whisper-1` | Required |
| A self-hosted Whisper server that speaks the OpenAI API | for example `http://localhost:8000/v1` (from Docker: `http://host.docker.internal:8000/v1`) | whatever the server loads | Usually none |

Model IDs change over time; list what your key can use with `GET {STT_API_BASE_URL}/models`. Pieces are at most about `JOB_CHUNK_S + 2 × JOB_CHUNK_SEARCH_S` seconds long, so with the defaults each FLAC upload is around 10 to 12 MB. Rate-limit answers (`429`) are retried with the usual backoff.

## Audio processing

| Variable | Default | Description |
|---|---|---|
| `AUDIO_PREPROCESS` | `true` | Remove rumble below 80 Hz and even out loudness (EBU R128) while converting the audio. Nothing is trimmed, so timestamps match the original. Set to `false` to only convert. |
| `JOB_CHUNK_S` | `600` | Target length of one piece of long audio, in seconds. Minimum 60. Each piece is transcribed and checkpointed on its own. |
| `JOB_CHUNK_SEARCH_S` | `60` | How far, in seconds, a cut may move from its ideal position to land in a pause. Recordings up to `JOB_CHUNK_S + JOB_CHUNK_SEARCH_S` stay in one piece. |

## Limits and job handling

| Variable | Default | Description |
|---|---|---|
| `MAX_UPLOAD_MB` | `500` | Largest accepted upload. Enforced while the file streams in. The web app has its own matching limit (`maxUploadSize` in `.streamlit/config.toml`); raise both together. |
| `MAX_DURATION_S` | `10800` | Longest accepted recording in seconds (3 hours). |
| `JOB_MAX_RETRIES` | `3` | Retries after a temporary failure, so up to four attempts in total. Delays are 10 s, 20 s, 40 s and so on, up to 5 minutes. |

## Docker Compose host ports

These only change which port is published on your machine; services still talk to each other on the fixed internal ports.

| Variable | Default | Service |
|---|---|---|
| `API_PORT` | `8000` | API and Swagger UI |
| `UI_PORT` | `8501` | Web app |
| `PG_PORT` | `5432` | PostgreSQL |
| `REDIS_PORT` | `6379` | Redis |

## Web app

Set on the `frontend` service in `docker-compose.yml`; override them when running the web app yourself.

| Variable | Default | Description |
|---|---|---|
| `API_URL` | `http://localhost:8000` | Address the web app server uses to call the API. In Compose: `http://api:8000`. |
| `PUBLIC_API_URL` | same as `API_URL` | Address the **browser** uses to fetch audio from signed links. It must be reachable from the user's machine, so in Compose it is `http://localhost:${API_PORT}`. Set it to the public API address when deploying elsewhere. |

## Reserved settings

These are defined for features that are planned but not built yet. Setting them has no effect today.

| Variable | Default | Planned use |
|---|---|---|
| `EMBED_MODEL` | `BAAI/bge-small-en-v1.5` | Embedding model for question answering |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | unset | Any OpenAI-compatible language model for answers to questions about a transcript, planned for v3 |
| `FASTEMBED_CACHE_PATH`, `ORT_DISABLE_TELEMETRY` | `./models/fastembed`, `1` | Embedding model cache and telemetry switch |

## Production checklist

Before exposing the system to anyone else:

- [ ] Set `APP_ENV=prod`. The application then refuses to run with the built-in development secrets.
- [ ] Set `API_KEY` and `AUTH_SECRET` to long random values (`openssl rand -hex 32`). Keep them out of version control; `.env` is already git-ignored.
- [ ] Replace the example passwords in `SEED_USERS` before the first start. Later changes do not apply to existing accounts.
- [ ] Change the database credentials (`POSTGRES_PASSWORD`) and do not publish `PG_PORT` and `REDIS_PORT` on a public interface.
- [ ] Put the API and web app behind a reverse proxy that terminates HTTPS, and set `PUBLIC_API_URL` to the public API address.
- [ ] Decide whether `/docs`, `/redoc` and `/openapi.json` should be public; they currently are. See [security](security.md#known-limitations).
- [ ] Back up the `pgdata` volume and `./data`. See [operations](operations.md#backups).
- [ ] Set `CORS_ORIGINS` only if a browser app on another origin calls the API.
