"""OpenAPI metadata shared by all routes: overview text, tags and documented error responses.

FastAPI builds /openapi.json from the routes, the Pydantic schemas and what is declared here.
Swagger UI (/docs), ReDoc (/redoc), Postman and SDK generators all read that file, so every
route declares a summary, a description, its error responses and who may call it.
"""

from typing import Any

from fastapi.routing import APIRoute

from backend.schemas import ErrorResponse

API_SUMMARY = "Upload call recordings and get timestamped transcripts back."

API_DESCRIPTION = """
Speech-to-text as a service. Upload an audio file, poll the job, then download the
transcript as JSON (segments with timestamps and quality flags) or as SRT subtitles.

## Authentication

Every endpoint except `GET /health`, `POST /v1/auth/login` and signed media links needs
credentials. Send **one** of:

| Scheme | Header | Who uses it |
|---|---|---|
| Bearer token | `Authorization: Bearer <token>` | People. Get a token from `POST /v1/auth/login`. |
| API key | `X-API-Key: <key>` | Trusted services and scripts. The key is set by `API_KEY`. |

If both are sent, the Bearer token wins. Missing or invalid credentials return `401`.

## Roles

| Role | How you get it | What it can see |
|---|---|---|
| `user` | Bearer token of a regular account | Only the recordings this user uploaded |
| `admin` | Bearer token of an administrator account | All recordings, `/v1/admin/*` |
| `service` | `X-API-Key` | All recordings, `/v1/admin/*` |

A recording that belongs to someone else returns `404`, exactly like one that does not
exist, so ids cannot be probed. Calling an admin endpoint without an admin role returns
`403`.

## Errors

Every error has the same JSON body, whatever the status code:

```json
{"error": {"code": "not_found", "message": "Transcription not found"}}
```

`code` is stable and safe to branch on; `message` is readable and safe to show to users.

## Request ids

Each response carries an `X-Request-ID` header. Send your own (letters, digits and `-`,
up to 64 characters) to trace a request through the API and worker logs.
""".strip()

TAGS: list[dict[str, Any]] = [
    {"name": "auth", "description": "Sign in and inspect the current account."},
    {
        "name": "transcriptions",
        "description": "Upload audio, follow the background job and fetch the transcript.",
    },
    {
        "name": "capabilities",
        "description": "Formats, languages and limits of the configured speech model.",
    },
    {
        "name": "admin",
        "description": "Usage, performance and log reporting. Roles: `admin`, `service`.",
    },
    {"name": "ops", "description": "Liveness and credential checks."},
]

_ERROR_TEXT = {
    401: "Missing, invalid or expired credentials.",
    403: "The caller is authenticated but not allowed to do this.",
    404: "Not found, or it belongs to another user.",
    409: "The resource is not in the right state yet.",
    413: "The upload is larger than the configured limit.",
    415: "The file type is not accepted by the speech model.",
    422: "The request is invalid; `message` says which field and why.",
    503: "A required backend service (the job queue) is unavailable.",
}


def errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    """Documented error responses, all using the shared ErrorResponse body."""
    return {code: {"model": ErrorResponse, "description": _ERROR_TEXT[code]} for code in codes}


def operation_id(route: APIRoute) -> str:
    """Use the Python function name as operationId, so generated SDKs get readable names."""
    return route.name
