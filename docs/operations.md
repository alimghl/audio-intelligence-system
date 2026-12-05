# Operations guide

Running the system, finding out what it is doing, and fixing common problems. The commands assume the Docker Compose stack, run from the repository root.

## Contents

- [Starting, stopping and updating](#starting-stopping-and-updating)
- [Checking health](#checking-health)
- [Logs](#logs)
- [Storage](#storage)
- [Backups](#backups)
- [Scaling](#scaling)
- [Troubleshooting](#troubleshooting)

---

## Starting, stopping and updating

| Task | Command |
|---|---|
| Start in the background (build if needed) | `docker compose up -d --build` |
| Show service status | `docker compose ps` |
| Stop, keep all data | `docker compose down` |
| Stop and delete the database | `docker compose down -v` |
| Restart one service | `docker compose restart worker` |
| Update to a new version | `git pull`, then `docker compose up -d --build` |

Start-up order is handled for you: the API and worker wait until PostgreSQL and Redis pass their health checks, and the API creates missing database tables and seeds `SEED_USERS` when it starts.

`docker compose down -v` removes the `pgdata` volume, which contains every user, job and transcript. The uploaded files in `./data` are **not** removed, so they would be left without database records. Delete them too if you want a clean start.

When updating, read the release notes for schema changes. Missing tables and new nullable columns are added at start-up; any other schema change needs a manual migration (see [architecture](architecture.md#data--storage)).

---

## Checking health

```bash
curl -s http://localhost:8000/health        # {"status": "ok"} while the API is serving
docker compose ps                            # all services should be running or healthy
```

`/health` confirms that the API process answers; it does not test the database, Redis or the worker. To check that processing works end to end, upload a short file and watch it reach `DONE` (see [API reference](api.md#complete-example)).

---

## Logs

```bash
docker compose logs -f api worker           # follow both
docker compose logs --since 30m worker      # recent worker output
```

Containers write JSON, one object per line. When you run the API or worker in a terminal with `APP_ENV=local`, the output is formatted for reading instead.

```json
{"method": "POST", "path": "/v1/transcriptions", "status": 202, "duration_ms": 412.6, "event": "request", "request_id": "3f0c9e5a7b2d4c1e8a6f9d0b1c2e3f4a", "level": "info", "logger": "backend.main", "timestamp": "2026-12-03T09:41:07.903Z"}
```

Every line has `event`, `level`, `logger` and `timestamp`. API lines add `request_id`; worker lines add `job_id` and `attempt`. Query strings are not logged, so signed audio URLs do not end up in the logs.

**Following one request.** Every response carries an `X-Request-ID` header, and the same value is on every log line for that request:

```bash
docker compose logs api | grep 3f0c9e5a7b2d4c1e8a6f9d0b1c2e3f4a
```

**Following one job.** The `job_id` is returned by the upload call and appears on API and worker lines about that job:

```bash
docker compose logs api worker | grep 56e27db9-19fc-4915-9e93-f2426debfa4a
```

Events worth knowing:

| Event | Level | Meaning |
|---|---|---|
| `db_ready` | info | The API started; includes how many users were seeded |
| `job_created` | info | An upload was accepted; has size, duration and codec |
| `stage_done` | info | A pipeline stage finished; has its duration |
| `audio_split` | info | How many pieces a recording was split into, and their lengths |
| `transcription_resumed` | info | A retry reused checkpoints; has how many pieces were reused |
| `transcript_cleaned` | info | Post-processing removed or fixed lines; has the counts per rule |
| `stt_model_ready` | info | The model loaded; shows device, precision and load time |
| `stt_transcribed` | info | Transcription finished; has audio length, language and time taken |
| `job_done` | info | A job completed |
| `job_retry_scheduled` | warning | A temporary failure; includes the reason and the delay |
| `stt_gpu_unavailable_using_cpu` | warning | The GPU could not be used and the CPU took over |
| `job_failed` | warning | A permanent failure, such as unreadable audio |
| `job_failed_after_retries` | error | Retries were used up |
| `job_crashed`, `enqueue_failed`, `unhandled_error` | error | Unexpected problems, logged with a traceback |
| `login_failed` | info | A sign-in was rejected |
| `quality_flagged` | warning | A finished transcript has [quality flags](api.md#quality-flags) and needs a second look |

Set `LOG_LEVEL=DEBUG` for more detail.

### In the web app

Administrators can read the same lines without server access: open **Logs** in the web app, or call [`GET /v1/admin/logs`](api.md#get-v1adminlogs). Filter by level, service (`api` or `worker`), job ID or text; a job ID shows the whole story of one recording, with each stage and its timing, retries, quality flags and errors. Pasting a request ID into the text filter finds that request.

Lines are stored while `LOG_TO_DB=true` (the default); lines older than `LOG_RETENTION_DAYS` are deleted each time the API or a worker starts. Successful status polls and health checks are not stored. The dashboard's **Errors, 24 h** card counts error-level lines, so it is the first place to look when something seems wrong.

---

## Storage

| Location | Contents | Grows with |
|---|---|---|
| `./data/jobs/<job_id>/` | The upload (`original.<ext>`), the 16 kHz mono WAV (`audio.wav`) and, while a long recording is transcribed, its pieces and checkpoints (`chunks/`, removed when the job is saved) | Every upload; the WAV is about 115 MB per hour of audio |
| `pgdata` volume | Users, jobs, transcripts, stored log lines | Slowly; transcripts are small and old log lines are pruned when the API or a worker starts |
| `./models/` | Downloaded speech models | Per model: about 480 MB for `small` |

Nothing is deleted automatically: uploads, converted audio and records stay until you remove them. Monitor free space on the volume holding `./data`, and plan a retention policy if the system will be in long-term use. The `storage_bytes` figures in the admin overview show how much each user has uploaded.

---

## Backups

Back up two things together, taken at about the same time: the database and `./data`.

```bash
# Database
docker compose exec -T postgres pg_dump -U app transcripts > backup-$(date +%F).sql

# Files
tar -czf data-$(date +%F).tar.gz data
```

(Use your `POSTGRES_USER` and `POSTGRES_DB` if you changed them.)

To restore a database dump into an empty database:

```bash
docker compose exec -T postgres psql -U app -d transcripts < backup-2026-12-03.sql
```

The models folder needs no backup; models are downloaded again when needed.

---

## Scaling

- **More throughput:** each worker handles one job at a time. Run more workers with `docker compose up -d --scale worker=2`. Every worker process loads its own copy of the model, so memory use grows with the count.
- **Faster jobs:** use a smaller `STT_MODEL` or a GPU (see [development](development.md#using-a-local-nvidia-gpu)). Containers run on the CPU; a GPU worker runs outside Docker. The dashboard's **Speed** card shows how many seconds of audio are transcribed per second and whether that figure comes from CPU or GPU jobs.
- **More than one host:** the API and workers share `./data` as a local folder. Spreading them across machines needs shared storage such as a network volume or object storage.

---

## Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| `docker compose up` fails with "port is already allocated" | Another program uses 8000, 8501, 5432 or 6379 | Find the program using the port (for example `ss -ltnp | grep 8000`), then set `API_PORT`, `UI_PORT`, `PG_PORT` or `REDIS_PORT` in `.env`. |
| API container exits immediately and logs `API_KEY must be changed when APP_ENV=prod` | `APP_ENV=prod` with placeholder secrets | Set real `API_KEY` and `AUTH_SECRET` values. |
| Compose stops with "env file ... `.env` not found" | No `.env` file | `cp .env.example .env`, then set your secrets. |
| Cannot sign in | Wrong user or password, or the user was never seeded | Check `SEED_USERS` is valid JSON and look for `db_ready` in the API logs with `seeded_users`. Changing a password in `.env` does not change an existing account; see [Changing a password](security.md#changing-a-password). |
| A job stays `QUEUED` | The worker is not running or cannot reach Redis | `docker compose ps`, then `docker compose logs worker`. Restart it with `docker compose restart worker`. |
| A job stays `QUEUED` with stage `waiting to retry` | A temporary error occurred and a retry is scheduled | Read the job's `error` field. The next attempt starts after the backoff delay (up to 5 minutes). |
| A long recording sits at "Transcribing" for a while | It is processed piece by piece | The recording page shows "Piece 3 of 12"; the job's `stage` reads `transcribe:3/12`. On the CPU, an hour of audio takes roughly 10 minutes with `small`. |
| The first job takes minutes at "Loading speech model" | A non-default model is being downloaded | Wait; it is cached in `./models` afterwards (`small` is preloaded in the Docker image). Check the connection if it never finishes. |
| Upload returns `503` "The job queue is unavailable" | Redis is down or unreachable | `docker compose ps`; restart Redis. Upload again, the failed job cannot be resumed. |
| Upload returns `415` | The file extension is not supported, or it is a video | Convert to one of the accepted formats, or extract the audio from a video with `ffmpeg -i talk.mp4 -vn talk.m4a` (see [API reference](api.md#post-v1transcriptions)). |
| Upload returns `422` "does not support language" or "cannot detect the language" | The configured model is English only (`*.en`), or the language is not one Whisper knows | Choose a language from `GET /v1/capabilities`, or switch to a multilingual `STT_MODEL`. |
| Upload returns `422` "not a readable audio file" | The file is damaged, or is not audio | Open it in a media player; re-export it. |
| Upload returns `413` | The file exceeds `MAX_UPLOAD_MB` | Raise `MAX_UPLOAD_MB` and the web app's `maxUploadSize` together, or compress the audio. |
| Job `FAILED` with "... rejected the credentials" | `STT_API_KEY` is wrong, revoked or missing for a service that needs one | Set a valid key in `.env` and restart the worker. |
| Jobs wait with "... rate limit reached" | The API service's per-minute or per-day limit was hit | Nothing to do: the job retries with backoff. For steady heavy use, raise the plan's limits or switch to `STT_ENGINE=faster_whisper`. |
| Job `FAILED` with "over the ... MB upload limit" | A piece is larger than `STT_API_MAX_UPLOAD_MB` | Lower `JOB_CHUNK_S`, keep `STT_API_UPLOAD_FORMAT=flac`, or raise `STT_API_MAX_UPLOAD_MB` if the service allows larger files. |
| Job `FAILED` with "returned no segment timestamps" | The model does not support `response_format=verbose_json` | Choose a Whisper model in `STT_API_MODEL`. |
| API and worker refuse to start: "STT_API_BASE_URL ... must be set" | `STT_ENGINE=openai_compatible` without an address or model | Set `STT_API_BASE_URL` and `STT_API_MODEL` in `.env`. |
| Job `FAILED` with "Gave up after repeated temporary errors" | GPU out of memory or repeated timeouts | Use a smaller `STT_MODEL`, lower `STT_BATCH_SIZE`, or run on the CPU with `STT_DEVICE=cpu`. |
| Transcript text is poor, or marked "Needs review" | The model is too small, the audio is noisy, or the wrong language was chosen or detected | Read the explanation above the transcript. Try `STT_MODEL=medium` or larger, or pass the right `language` when uploading. Lines the model was unsure of are marked in the web app. |
| Audio does not play in the web app | The browser cannot reach the API address in `PUBLIC_API_URL` | Set `PUBLIC_API_URL` to an address that works from the user's browser. |
| The web app signs you out on refresh | Expected: the session lives in the browser tab | Sign in again. |
| `401` with a valid-looking token | Token expired, or `AUTH_SECRET` changed since it was issued | Sign in again. |
| Slow file access when the repository is under `/mnt/c` in WSL | Windows file system overhead | Keep the repository inside the WSL file system (for example `~/projects`). |

If a problem persists, collect the `X-Request-ID` of a failing request or the `job_id` of a failing job and the matching log lines (see [Logs](#logs)).
