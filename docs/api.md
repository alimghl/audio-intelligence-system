# API reference

The REST API is served by FastAPI. This page is the human-readable guide; the machine-readable contract is generated from the code and always matches the running version:

| Format | URL |
|---|---|
| Swagger UI (try requests in the browser) | `http://localhost:8000/docs` |
| ReDoc | `http://localhost:8000/redoc` |
| OpenAPI 3.1 JSON | `http://localhost:8000/openapi.json` |
| OpenAPI file in the repository | [openapi.json](openapi.json), refreshed with `make openapi` |

Every operation in the contract has a summary, a description that ends with the roles allowed to call it, its documented error responses (all with the [error body](#errors)), and examples for the main request and response bodies. Operation IDs are the Python function names (for example `create_transcription`), so generated clients get readable method names. Import the file into Postman, or feed it to an SDK generator such as `openapi-generator`.

## Contents

- [Conventions](#conventions)
- [Authentication](#authentication)
- [Roles and visibility](#roles-and-visibility)
- [Errors](#errors)
- [Job lifecycle](#job-lifecycle)
- [Endpoints](#endpoints)
  - [Health and identity](#health-and-identity)
  - [Auth](#auth)
  - [Transcriptions](#transcriptions)
  - [Capabilities](#capabilities)
  - [Admin](#admin)
- [Complete example](#complete-example)

---

## Conventions

- **Base URL:** `http://localhost:8000` when running with the default Compose setup. All versioned routes start with `/v1`.
- **Format:** requests and responses are JSON (`application/json`), except the file upload (`multipart/form-data`), the SRT download and audio files.
- **Identifiers:** job IDs are UUIDs, for example `56e27db9-19fc-4915-9e93-f2426debfa4a`.
- **Times:** timestamps such as `created_at` are ISO 8601 in UTC. Positions inside a recording (`start`, `end`, `duration`) are seconds as decimal numbers.
- **Request IDs:** every response has an `X-Request-ID` header. You may send your own (letters, digits and `-`, up to 64 characters) and it is echoed back; otherwise one is generated. The same ID appears in the server logs, which makes it the quickest way to trace a problem. See [operations](operations.md#logs).

---

## Authentication

Every endpoint needs credentials except `GET /health`, `POST /v1/auth/login` and signed audio links (`/v1/media/...`, where the signature is the credential). Send one of the following.

| Scheme | Header | For |
|---|---|---|
| Bearer token | `Authorization: Bearer <token>` | People. Obtain a token from [`POST /v1/auth/login`](#post-v1authlogin). |
| API key | `X-API-Key: <key>` | Trusted services and scripts. The key is the `API_KEY` setting. |

If both headers are present, the Bearer token is used. Missing, malformed or expired credentials return `401` with a `WWW-Authenticate: Bearer` header.

Tokens expire after `AUTH_TOKEN_TTL_MIN` minutes (720 by default). There is no refresh endpoint; sign in again.

---

## Roles and visibility

| Caller | How they authenticate | Recordings they can see | Admin endpoints |
|---|---|---|---|
| `user` | Bearer token from a regular account | Only their own | No (`403`) |
| `admin` | Bearer token from an administrator account | All | Yes |
| `service` | `X-API-Key` | All | Yes |

Asking for another user's recording returns `404 Not Found`, the same response as for an ID that does not exist, so IDs cannot be probed.

Recordings uploaded with an API key have no owner (`owner` is `null`) and are visible to administrators and service clients only.

---

## Errors

All errors, whatever the cause, use one JSON shape:

```json
{
  "error": {
    "code": "not_found",
    "message": "Transcription not found"
  }
}
```

`code` is stable and safe to branch on in code. `message` is written for people and can be shown in a user interface.

| Status | `code` | Typical cause |
|---|---|---|
| `401` | `unauthorized` | No credentials, wrong API key, invalid or expired token, wrong password |
| `403` | `forbidden` | Admin endpoint called by a regular user; invalid or expired signed audio link |
| `404` | `not_found` | Unknown route or ID, or a recording that belongs to someone else |
| `409` | `conflict` | The transcript was requested before the job finished |
| `413` | `payload_too_large` | The upload exceeds `MAX_UPLOAD_MB` |
| `415` | `unsupported_media_type` | File extension is not accepted by the configured speech model |
| `422` | `validation_error` | Invalid input, unreadable audio, audio longer than the limit, a language the model does not support |
| `503` | `service_unavailable` | The job queue could not be reached |
| `500` | `error` | Unexpected server error. Details are in the logs, never in the response. |

For `422` caused by a malformed request, `message` names the field, for example `body.username: Field required`.

---

## Job lifecycle

A transcription is an asynchronous job. The upload call returns immediately; the work happens in a worker.

```mermaid
stateDiagram-v2
    [*] --> QUEUED: upload accepted
    QUEUED --> PROCESSING: worker picks it up
    PROCESSING --> DONE: transcript saved
    PROCESSING --> QUEUED: temporary failure, retry scheduled
    PROCESSING --> FAILED: permanent failure or retries used up
    DONE --> [*]
    FAILED --> [*]
```

| Status | Meaning |
|---|---|
| `QUEUED` | Waiting for a worker. While waiting for a retry, `stage` is `waiting to retry` and `error` explains why. |
| `PROCESSING` | A worker is running the job. `stage` and `progress` show where. |
| `DONE` | The transcript is ready. |
| `FAILED` | The job will not complete. `error` says why. |

While a job is processing, `stage` moves through these values and `progress` (0 to 1) advances when each stage finishes:

| `stage` | Work | `progress` after it completes |
|---|---|---|
| `normalize` | Clean up the audio and convert it to 16 kHz mono WAV | 0.08 |
| `split` | Divide long audio into pieces of about `JOB_CHUNK_S` seconds, cut in pauses | 0.10 |
| `load_model` | Load the speech model (the first run on a machine downloads it) | 0.15 |
| `transcribe` | Run speech-to-text, piece by piece | 0.92 |
| `postprocess` | Join the pieces and tidy the transcript | 0.95 |
| `save` | Store the segments | 1.00 |

For a recording split into several pieces, `stage` names the piece being transcribed, for example `transcribe:3/12`, and `progress` advances as each piece finishes. Short recordings stay in one piece and report plain `transcribe`.

`stage_timings` holds the seconds each finished stage took.

**Polling:** check `GET /v1/transcriptions/{id}` every one to three seconds until `status` is `DONE` or `FAILED`. Speed depends on the model and hardware: in testing, an 88-second recording finished in about 18 seconds with the `small` model on a CPU. A retry after a temporary failure can delay a job by several minutes.

---

## Endpoints

### Health and identity

#### `GET /health`

Liveness check. No authentication.

```json
{ "status": "ok" }
```

#### `GET /v1/whoami`

Returns who the API thinks you are. Handy for testing a token or an API key.

```bash
curl -s http://localhost:8000/v1/whoami -H "X-API-Key: $API_KEY"
```

```json
{ "subject": "service-client", "role": "service" }
```

For a signed-in user, `subject` is the username and `role` is `user` or `admin`.

---

### Auth

#### `POST /v1/auth/login`

Exchange a username and password for a Bearer token. No authentication.

**Request body**

| Field | Type | Rules |
|---|---|---|
| `username` | string | 1 to 64 characters |
| `password` | string | 1 to 256 characters |

```bash
curl -s -X POST http://localhost:8000/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username": "demo", "password": "change-me-demo"}'
```

**Response `200`**

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "expires_in": 43200,
  "user": {
    "id": "0f6f7d56-83a4-4c1a-9a10-2a5b9a3f0e11",
    "username": "demo",
    "full_name": "Demo User",
    "role": "user"
  }
}
```

`expires_in` is the lifetime in seconds.

**Errors:** `401` for a wrong username, a wrong password or a disabled account. The three cases are deliberately indistinguishable. `422` if a field is missing.

#### `GET /v1/auth/me`

The account behind the Bearer token.

**Response `200`**: the same `user` object as above.

**Errors:** `401` without valid credentials. `404` if the credentials are an API key, which has no user profile, or if the account has been disabled.

---

### Transcriptions

#### `POST /v1/transcriptions`

Upload an audio file and start a transcription job.

**Request:** `multipart/form-data`

| Field | Required | Description |
|---|---|---|
| `file` | yes | The audio file. |
| `language` | no | Two or three lowercase letters, for example `en`, from the languages in [`GET /v1/capabilities`](#get-v1capabilities). Leave it out, or empty, to detect the language automatically. English-only models (`*.en`) cannot detect the language and require `en`. |

**Accepted extensions:** the `formats` listed by [`GET /v1/capabilities`](#get-v1capabilities). With the Whisper models these are `.aac`, `.flac`, `.m4a`, `.mp3`, `.oga`, `.ogg`, `.opus`, `.wav`, `.webm` and `.wma`. Video files such as `.mp4` are refused: uploading a whole video only to discard the picture wastes bandwidth. Extract the audio first, for example `ffmpeg -i talk.mp4 -vn talk.m4a`.

**Checks, in order:** the extension, the `language` format and whether the model supports it, the declared size, then, while the file streams to disk, the size limit; then the file is inspected with `ffprobe` to confirm it contains audio and to measure its duration. A file that fails any check is discarded.

```bash
curl -s -X POST http://localhost:8000/v1/transcriptions \
  -H "Authorization: Bearer $TOKEN" \
  -F file=@call-recording.mp3 \
  -F language=en
```

**Response `202 Accepted`**

```json
{ "job_id": "56e27db9-19fc-4915-9e93-f2426debfa4a", "status": "QUEUED" }
```

**Errors**

| Status | When |
|---|---|
| `401` | Missing or invalid credentials |
| `413` | File larger than `MAX_UPLOAD_MB` (500 MB by default) |
| `415` | Extension not accepted by the speech model. The message lists the accepted ones. |
| `422` | `language` is not an ISO code or not supported by the model (the message names the model); no `language` with a model that cannot detect it; the file is not readable audio, has no audio stream or is empty; the audio is longer than `MAX_DURATION_S` (3 hours by default) |
| `503` | The queue is unavailable. The job is recorded as `FAILED` and the upload can be retried. |

#### `GET /v1/transcriptions`

Recent jobs, newest first.

| Query parameter | Default | Description |
|---|---|---|
| `limit` | `50` | 1 to 200 |

Users see their own jobs; administrators and service clients see all.

```json
{
  "items": [
    {
      "job_id": "56e27db9-19fc-4915-9e93-f2426debfa4a",
      "filename": "call-recording.mp3",
      "status": "DONE",
      "progress": 1.0,
      "duration_s": 88.4,
      "owner": "demo",
      "owner_name": "Demo User",
      "needs_review": false,
      "created_at": "2026-12-03T09:41:07.512Z"
    }
  ]
}
```

`needs_review` is `true` when the finished transcript has [quality flags](#quality-flags).

#### `GET /v1/transcriptions/{job_id}`

Everything known about one job.

```json
{
  "job_id": "56e27db9-19fc-4915-9e93-f2426debfa4a",
  "filename": "call-recording.mp3",
  "status": "DONE",
  "progress": 1.0,
  "duration_s": 88.4,
  "owner": "demo",
  "owner_name": "Demo User",
  "created_at": "2026-12-03T09:41:07.512Z",
  "stage": null,
  "stage_timings": { "normalize": 1.41, "split": 0.01, "load_model": 0.0, "transcribe": 16.9, "postprocess": 0.01, "save": 0.05 },
  "size_bytes": 1412099,
  "language": "en",
  "attempts": 1,
  "error": null,
  "finished_at": "2026-12-03T09:41:25.088Z",
  "quality": {
    "flags": [],
    "metrics": {
      "words": 212,
      "words_per_min": 144.1,
      "speech_ratio": 0.93,
      "mean_logprob": -0.24,
      "low_confidence_share": 0.03,
      "detected_language": "en",
      "language_probability": 0.99
    }
  }
}
```

| Field | Notes |
|---|---|
| `language` | `null` until the language is known (detected or chosen) |
| `attempts` | How many times a worker has started the job; more than 1 means a retry happened |
| `error` | Reason for a failure or a pending retry; `null` otherwise |
| `owner`, `owner_name` | The uploader. `null` for uploads made with an API key. |
| `quality` | The automatic checks on the finished transcript (see [Quality flags](#quality-flags)); `null` until the job is `DONE` |

**Errors:** `401`, `404` (unknown ID or someone else's job), `422` (ID is not a UUID).

#### `GET /v1/transcriptions/{job_id}/result`

The finished transcript.

| Query parameter | Default | Description |
|---|---|---|
| `format` | `json` | `json` for structured segments, `srt` for a subtitle file |

**`format=json` response `200`**

```json
{
  "job_id": "56e27db9-19fc-4915-9e93-f2426debfa4a",
  "language": "en",
  "duration": 88.4,
  "engine": {
    "name": "faster_whisper",
    "model": "small",
    "device": "cpu",
    "compute_type": "int8"
  },
  "segments": [
    { "id": 0, "start": 0.0, "end": 4.2, "text": "Thanks for calling, how can I help?", "avg_logprob": -0.21 },
    { "id": 1, "start": 4.2, "end": 7.9, "text": "Hi, I'd like to change my booking.", "avg_logprob": -0.17 }
  ],
  "chunks": [],
  "quality": { "flags": [], "metrics": { "words": 212, "words_per_min": 144.1 } }
}
```

| Field | Notes |
|---|---|
| `segments[].start`, `end` | Seconds from the beginning of the original audio |
| `segments[].avg_logprob` | The model's confidence for the segment. Closer to 0 is more confident; strongly negative values deserve a second look. |
| `engine` | The model and device that produced the transcript. `device` is `cpu` or `cuda` for the local engine; for an OpenAI-compatible API it is `api` and `compute_type` is the API's host name. |
| `chunks` | Reserved for the planned question-answering feature. Always empty today. |
| `quality` | The same report as on the job (shortened above) |

##### Quality flags

A job can finish successfully and still produce a transcript that is not useful, for example when the wrong language was chosen. Each finished transcript is checked, and anything suspicious is reported in `quality.flags`. A flag never fails the job.

| `code` | `severity` | Raised when |
|---|---|---|
| `empty_transcript` | `error` | Nothing was recognised |
| `mostly_silence` | `warning` | Almost none of the audio contains speech |
| `too_few_words` | `warning` | Very few words for the length of the audio |
| `low_confidence` | `warning` | Many lines the model was unsure of |
| `repetitive_output` | `warning` | The same line repeated over and over |
| `language_mismatch` | `warning` | A language was chosen, but the model is confident the audio is in another one |
| `language_uncertain` | `warning` | Automatic language detection was not confident |

Each flag also has a `message` written for people, for example "You selected Hindi, but the audio sounds like English (93% sure)". `quality.metrics` holds the numbers the flags are derived from.

**`format=srt` response `200`** (`Content-Type: application/x-subrip`, sent as an attachment named after the upload, e.g. `call-recording.srt`)

```
1
00:00:00,000 --> 00:00:04,200
Thanks for calling, how can I help?

2
00:00:04,200 --> 00:00:07,900
Hi, I'd like to change my booking.
```

**Errors:** `401`, `404`, `409` if the job is not `DONE` yet (the message includes the current status), `422` for an invalid `format`.

#### `GET /v1/transcriptions/{job_id}/audio`

Downloads the original upload as an attachment (`Content-Disposition: attachment`). Requires credentials, so it suits scripts rather than browser `<audio>` tags; use the signed link below for those.

**Errors:** `401`, `404` (including when the file has been removed from storage).

#### `GET /v1/transcriptions/{job_id}/audio-link`

Returns a short-lived signed URL to the audio, for players that cannot send an `Authorization` header, such as a browser `<audio>` element.

```json
{
  "url": "/v1/media/56e27db9-19fc-4915-9e93-f2426debfa4a/audio?expires=1796290867&signature=9c1f...",
  "expires_at": "2026-12-03T10:41:07Z"
}
```

`url` is a path on the API: prepend the base URL. The link is valid for one hour.

#### `GET /v1/media/{job_id}/audio?expires=...&signature=...`

Streams the audio for a signed link. **No other credentials are needed; the signature is the credential**, so treat the URL like a password until it expires. The response is served inline and supports HTTP `Range` requests, so players can seek in long recordings.

**Errors:** `403` if the signature is wrong or the link has expired, `404` if the job or file no longer exists.

---

### Capabilities

#### `GET /v1/capabilities`

What the configured speech model accepts. Any authenticated caller. Clients should build their file and language pickers from this response; the upload endpoint enforces exactly the same lists, and the service's own limits are combined with the model's, taking the stricter of the two.

```json
{
  "engine": "faster_whisper",
  "model": "small",
  "formats": [".aac", ".flac", ".m4a", ".mp3", ".oga", ".ogg", ".opus", ".wav", ".webm", ".wma"],
  "languages": [{ "code": "en", "name": "English" }, { "code": "es", "name": "Spanish" }],
  "auto_detect": true,
  "max_upload_mb": 500,
  "max_duration_s": 10800
}
```

The `languages` list is shortened here. English-only models (`STT_MODEL=small.en` and the like) return only English and `"auto_detect": false`. The answer comes from settings, so no model needs to be loaded.

---

### Admin

#### `GET /v1/admin/overview`

Usage across all users. Administrators and service clients only; regular users receive `403`.

```json
{
  "users": 3,
  "jobs": 42,
  "done": 39,
  "failed": 1,
  "active": 2,
  "audio_s": 18342.5,
  "storage_bytes": 612384122,
  "avg_processing_s": 21.7,
  "daily": [
    { "date": "2026-11-21", "jobs": 0, "audio_min": 0.0 },
    { "date": "2026-12-03", "jobs": 7, "audio_min": 64.2 }
  ],
  "languages": { "en": 35, "es": 4 },
  "per_user": [
    {
      "username": "demo",
      "full_name": "Demo User",
      "role": "user",
      "jobs": 30,
      "done": 29,
      "failed": 1,
      "audio_s": 12000.0,
      "storage_bytes": 400000000,
      "last_upload_at": "2026-12-03T09:41:07.512Z"
    }
  ],
  "flagged": 3,
  "flag_counts": { "low_confidence": 2, "language_mismatch": 1 },
  "retried": 1,
  "realtime_factor": 7.4,
  "speed_device": "cpu",
  "p95_processing_s": 48.2,
  "log_errors_24h": 0
}
```

| Field | Notes |
|---|---|
| `active` | Jobs that are `QUEUED` or `PROCESSING` right now |
| `audio_s` | Total seconds of audio transcribed successfully |
| `avg_processing_s` | Mean time from start to finish of completed jobs; `null` if there are none |
| `daily` | The last 14 days (UTC), oldest first, including days with no uploads |
| `languages` | The six most common languages and their job counts |
| `per_user` | One row per account, busiest first |
| `flagged`, `flag_counts` | Finished jobs with [quality flags](#quality-flags), and how often each flag was raised |
| `retried` | Jobs that needed more than one attempt |
| `realtime_factor` | Seconds of audio transcribed per second of processing, counting only jobs that ran on `speed_device`; `null` before any job has finished |
| `speed_device` | The device (`cpu`, `cuda` or `api`) of the most recent finished job. CPU and GPU speeds differ by an order of magnitude, so they are never averaged together. |
| `p95_processing_s` | 95th-percentile processing time |
| `log_errors_24h` | Error-level log lines in the last 24 hours |

#### `GET /v1/admin/logs`

Recent log lines from the API and the worker, newest first. Administrators and service clients only. Lines are stored only while `LOG_TO_DB` is on, and lines older than `LOG_RETENTION_DAYS` are deleted when the API or a worker starts.

| Query parameter | Default | Description |
|---|---|---|
| `level` | `info` | Minimum level: `debug`, `info`, `warning`, `error` or `critical` |
| `service` | all | `api` or `worker` |
| `job_id` | all | Only lines about this job |
| `q` | none | Text in the event name, or an exact request ID |
| `limit` | `100` | 1 to 500 |
| `before_id` | none | Only lines older than this ID, for paging |

```json
{
  "items": [
    {
      "id": 812,
      "ts": "2026-12-03T09:41:25.081Z",
      "level": "info",
      "service": "worker",
      "logger": "backend.pipeline.runner",
      "event": "job_done",
      "request_id": null,
      "job_id": "56e27db9-19fc-4915-9e93-f2426debfa4a",
      "data": { "segments": 32, "audio_s": 88.4, "took_s": 17.4 }
    }
  ],
  "next_before_id": 812
}
```

To load older lines, pass `next_before_id` as `before_id`. It is `null` when there is nothing older.

---

## Complete example

A script that uploads a file, waits for the result and saves the subtitles:

```bash
#!/usr/bin/env bash
set -euo pipefail
API=http://localhost:8000

TOKEN=$(curl -sf -X POST "$API/v1/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{"username": "demo", "password": "change-me-demo"}' | jq -r .access_token)
AUTH="Authorization: Bearer $TOKEN"

JOB=$(curl -sf -X POST "$API/v1/transcriptions" -H "$AUTH" -F file=@call-recording.mp3 | jq -r .job_id)
echo "job $JOB queued"

while :; do
  STATUS=$(curl -sf "$API/v1/transcriptions/$JOB" -H "$AUTH" | jq -r .status)
  case "$STATUS" in
    DONE) break ;;
    FAILED) curl -s "$API/v1/transcriptions/$JOB" -H "$AUTH" | jq -r .error; exit 1 ;;
  esac
  sleep 2
done

curl -sf "$API/v1/transcriptions/$JOB/result?format=srt" -H "$AUTH" -o call-recording.srt
echo "saved call-recording.srt"
```
