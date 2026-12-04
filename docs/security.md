# Security

How callers are authenticated and authorized, how input is handled, and which gaps are known. Read [Known limitations](#known-limitations) before deploying beyond a trusted network.

## Contents

- [Who can call what](#who-can-call-what)
- [Authentication](#authentication)
- [Authorization](#authorization)
- [Signed audio links](#signed-audio-links)
- [Input handling](#input-handling)
- [Errors and logging](#errors-and-logging)
- [Containers](#containers)
- [Account administration](#account-administration)
- [Known limitations](#known-limitations)

---

## Who can call what

Every route is protected except the ones below.

| Route | Why it is open |
|---|---|
| `GET /health` | Liveness probes need it. It returns only `{"status": "ok"}`. |
| `POST /v1/auth/login` | It is how a token is obtained. |
| `GET /v1/media/{id}/audio` | Browsers cannot send headers from an `<audio>` tag. A signature in the URL is the credential (see [signed audio links](#signed-audio-links)). |
| `/docs`, `/redoc`, `/openapi.json` | Generated API documentation. See [known limitations](#known-limitations). |

All other routes return `401` without valid credentials. New routes should take the `CurrentPrincipal` dependency so they are protected by default.

---

## Authentication

Two credential types are accepted by the same dependency (`get_principal` in `backend/security.py`); no route reads authentication headers itself.

**Bearer tokens (people).** `POST /v1/auth/login` checks the username and password and returns a signed JSON Web Token.

- Algorithm HS256, signed with `AUTH_SECRET`; issuer `audio-intelligence-system`.
- Claims: subject (user ID), username, role, issued-at and expiry. The expiry is `AUTH_TOKEN_TTL_MIN` minutes after issue.
- Validation requires a correct signature, the right issuer and the `sub`, `exp` and `role` claims. Tokens with other algorithms (including `none`) are rejected, as are tokens whose role is not `user` or `admin`.

**API key (services).** The `X-API-Key` header is compared with `API_KEY` in constant time. A matching key gives the `service` role. If a request carries both a Bearer token and an API key, only the token is considered.

**Passwords** are stored as salted scrypt hashes (`scrypt$n$r$p$salt$digest`, cost parameters 2^14, 8 and 1) and checked with a constant-time comparison. Login behaves the same for an unknown user, a wrong password and a disabled account: it returns the same `401` message, and a dummy hash is verified for unknown users so response time does not reveal which usernames exist.

**Secrets** (`API_KEY`, `AUTH_SECRET`, `STT_API_KEY` and seed-user passwords) are typed as secret values, which are not printed when settings are displayed. `DATABASE_URL`, including its password, is a plain string. With `APP_ENV=prod` the application refuses to start while `API_KEY` or `AUTH_SECRET` still have their built-in development values.

---

## Authorization

| Role | Recordings | Admin endpoints |
|---|---|---|
| `user` | Own only | `403 Forbidden` |
| `admin` | All | Allowed |
| `service` (API key) | All | Allowed |

- Ownership is checked on every authenticated route that takes a job ID (status, result, audio, audio link). Another user's recording returns `404`, identical to a missing one, so IDs cannot be probed.
- Lists are filtered in the database query for regular users, not after the fact.
- Uploads made with an API key have no owner and are visible only to administrators and service clients.
- The admin endpoints (`/v1/admin/overview`, `/v1/admin/logs`) are limited to administrators and service clients; the **Dashboard** and **Logs** pages to administrators.

---

## Signed audio links

`GET /v1/transcriptions/{id}/audio-link` (which requires credentials and ownership) returns a URL such as:

```
/v1/media/<job_id>/audio?expires=<unix time>&signature=<hex>
```

The signature is an HMAC-SHA256 over the job ID and expiry, keyed with `AUTH_SECRET`, and is compared in constant time. A wrong or expired signature returns `403`. A link is valid for one hour and allows only reading that one file.

Anyone who has the URL can fetch the audio until it expires, so do not paste it into tickets or logs.

---

## Input handling

| Concern | Measure |
|---|---|
| File name | Only the base name of the upload is kept for display. On disk the file is always `original<.ext>` inside a folder named after the job's random UUID, so a crafted name cannot write elsewhere. |
| File type | The extension must be on the accepted list (415), and then `ffprobe` must find an audio stream and a duration (422). A renamed non-audio file is rejected. |
| File size | Enforced while the upload streams to disk, so an oversized upload is stopped early and removed. |
| Duration | Longer than `MAX_DURATION_S` is rejected before any work is queued. |
| Subprocesses | `ffmpeg` and `ffprobe` are always started with an argument list (never through a shell) and with a timeout. |
| Language | Must match `^[a-z]{2,3}$`. |
| Request IDs | A client-supplied `X-Request-ID` must match `^[A-Za-z0-9-]{1,64}$`; anything else is replaced, which prevents forged log lines. |
| Database | All queries go through SQLAlchemy with bound parameters. |
| CORS | Disabled unless `CORS_ORIGINS` is set; then only `GET` and `POST` and a fixed list of headers are allowed. |

---

## Errors and logging

- Responses use one error format and never contain stack traces. Unexpected exceptions return `500` with a generic message; the traceback is logged with the request ID.
- Passwords and tokens are not logged. Login logs record only success or failure (and the user ID on success).
- Every response carries `X-Request-ID`, so a user's report can be matched to the log lines of that request.
- Log lines stored in the database for the admin log viewer are the same structured lines written to stdout, so they contain no passwords, tokens or transcript text. Query strings are not logged, so signed audio URLs never reach them.

---

## Containers

The `backend` and `frontend` images run as an unprivileged user (`appuser`), not as root. The `.dockerignore` keeps `.env`, `data`, `models`, tests and the Git history out of the build context.

---

## Account administration

There is no user-management screen yet. Accounts are created from `SEED_USERS` at start-up, and seeding never changes an existing account.

### Changing a password

Generate a hash with the application's own function, then store it. With the Compose stack running (replace `demo` and the new password; the database name and user are the `POSTGRES_*` values, `transcripts` and `app` by default):

```bash
HASH=$(docker compose exec -T api python -c \
  "from backend.security import hash_password; print(hash_password('a-new-long-password'))" | tail -n 1)

echo "UPDATE users SET password_hash = :'hash' WHERE username = 'demo';" \
  | docker compose exec -T postgres psql -U app -d transcripts -v hash="$HASH"
```

The command prints `UPDATE 1` when it worked. The new password applies to the next sign-in. Tokens issued earlier stay valid until they expire (see below).

### Disabling an account

```bash
echo "UPDATE users SET is_active = false WHERE username = 'demo';" \
  | docker compose exec -T postgres psql -U app -d transcripts
```

A disabled account cannot sign in. Its existing tokens keep working until they expire.

---

## Known limitations

These are accepted for the current version. Each has a suggested mitigation.

| Limitation | Effect | Mitigation |
|---|---|---|
| **Tokens are not revoked.** A token's role is read from the token itself and the account is not checked again. | Disabling or demoting a user does not take effect until their token expires (12 hours by default). | Lower `AUTH_TOKEN_TTL_MIN`; rotate `AUTH_SECRET` to sign everyone out at once. A future version should check the account on each request. |
| **No rate limit on login.** | Passwords can be guessed repeatedly. | Rate-limit `/v1/auth/login` at the reverse proxy; use long passwords. |
| **API documentation is public.** | The route list and schemas are visible without signing in. They contain no data. | Block `/docs`, `/redoc` and `/openapi.json` at the reverse proxy if the API itself is not public. |
| **One shared API key with full access.** | Anyone with the key can read every recording and the admin overview. | Keep it to trusted services, store it as a secret and rotate it by changing `API_KEY`. |
| **Signed audio links cannot be revoked.** | A leaked link works for up to an hour. | Rotating `AUTH_SECRET` invalidates all links. |
| **No TLS.** The services speak plain HTTP. | Credentials and audio cross the network unencrypted. | Terminate HTTPS at a reverse proxy in front of the API and web app. |
| **PostgreSQL and Redis ports are published by Compose.** Redis has no password. | Reachable from other machines on the host's network. | Remove the `ports:` entries for `postgres` and `redis` in `docker-compose.yml`, or firewall them, outside local development. |
| **Seed passwords live in `.env`** as plain text. | Anyone who can read the file knows the initial passwords. | Restrict file permissions; change passwords through the database after first start. |
| **The web app signs you out on refresh.** | Convenience only. | None needed; the token lives in the browser session. |
| **An API engine sends audio to that service.** With `STT_ENGINE=openai_compatible` and a hosted service, each piece of a recording is uploaded to it. | Recordings leave your infrastructure and are subject to the service's data terms. | Use `STT_ENGINE=faster_whisper`, or a self-hosted OpenAI-compatible server, for recordings that must stay on your servers; keep `STT_API_KEY` in `.env` only. |
| **Uploads are not scanned.** | Validation is by extension and `ffprobe`. | Add malware scanning if untrusted users can upload. |

To report a vulnerability, contact the repository owner privately rather than opening a public issue.
