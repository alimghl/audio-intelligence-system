"""Authentication: password hashing, signed access tokens and the request Principal.

Routes depend on CurrentPrincipal and never read auth headers themselves. Two kinds of
callers are supported: service clients with X-API-Key, and users with a Bearer token
issued by POST /v1/auth/login.
"""

import base64
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from backend.config import get_settings

Role = Literal["service", "user", "admin"]

# auto_error=False: we raise our own 401 so the error body matches the API contract.
# scheme_name and description are what Swagger UI and generated clients show.
_api_key_header = APIKeyHeader(
    name="X-API-Key",
    scheme_name="ApiKey",
    description="Service key (role `service`). Configured with the API_KEY setting.",
    auto_error=False,
)
_bearer = HTTPBearer(
    scheme_name="BearerToken",
    bearerFormat="JWT",
    description="Access token from POST /v1/auth/login (role `user` or `admin`).",
    auto_error=False,
)

_JWT_ALGORITHM = "HS256"
_JWT_ISSUER = "audio-intelligence-system"

# scrypt cost parameters (~50 ms per hash): slow enough for passwords, fast enough for login.
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1


@dataclass(frozen=True)
class Principal:
    """Who is calling: a service client (API key) or a signed-in user (token)."""

    subject: str
    role: Role
    user_id: UUID | None = None

    @property
    def sees_all_jobs(self) -> bool:
        return self.role in ("service", "admin")


# ---------- Passwords ----------


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def hash_password(password: str) -> str:
    """Return a salted scrypt hash in the form scrypt$n$r$p$salt$digest."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32
    )
    parts = ("scrypt", str(_SCRYPT_N), str(_SCRYPT_R), str(_SCRYPT_P), _b64(salt), _b64(digest))
    return "$".join(parts)


def verify_password(password: str, stored_hash: str) -> bool:
    """Check a password against a stored hash in constant time."""
    try:
        scheme, n, r, p, salt, digest = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(
            password.encode(),
            salt=base64.b64decode(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except ValueError:
        return False
    return hmac.compare_digest(actual, expected)


# Verifying against this when the username is unknown keeps login timing uniform.
DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(16))


# ---------- Tokens ----------


def issue_token(user_id: UUID, username: str, role: Role) -> tuple[str, int]:
    """Create a signed access token. Returns the token and its lifetime in seconds."""
    settings = get_settings()
    lifetime = timedelta(minutes=settings.auth_token_ttl_min)
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "name": username,
        "role": role,
        "iss": _JWT_ISSUER,
        "iat": now,
        "exp": now + lifetime,
    }
    token = jwt.encode(claims, settings.auth_secret.get_secret_value(), _JWT_ALGORITHM)
    return token, int(lifetime.total_seconds())


def principal_from_token(token: str) -> Principal:
    """Validate a token and turn its claims into a Principal. Raises 401 if invalid."""
    try:
        claims = jwt.decode(
            token,
            get_settings().auth_secret.get_secret_value(),
            algorithms=[_JWT_ALGORITHM],
            issuer=_JWT_ISSUER,
            options={"require": ["sub", "exp", "role"]},
        )
        user_id = UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as exc:
        raise _unauthorized("Invalid or expired token") from exc
    if claims["role"] not in ("user", "admin"):
        raise _unauthorized("Invalid or expired token")
    return Principal(subject=claims.get("name", str(user_id)), role=claims["role"], user_id=user_id)


# ---------- Signed media links ----------


def sign_media(resource: str, expires_at: int) -> str:
    """Signature for a time-limited link, so a browser <audio> tag can fetch without headers."""
    key = get_settings().auth_secret.get_secret_value().encode()
    return hmac.new(key, f"media:{resource}:{expires_at}".encode(), hashlib.sha256).hexdigest()


def media_signature_valid(resource: str, expires_at: int, signature: str) -> bool:
    if expires_at < int(time.time()):
        return False
    return hmac.compare_digest(sign_media(resource, expires_at), signature)


# ---------- Request dependency ----------


def get_principal(
    api_key: Annotated[str | None, Security(_api_key_header)],
    bearer: Annotated[HTTPAuthorizationCredentials | None, Security(_bearer)],
) -> Principal:
    """Resolve the caller from the request: Bearer token first, then X-API-Key."""
    if bearer is not None:
        return principal_from_token(bearer.credentials)
    expected = get_settings().api_key.get_secret_value()
    if api_key and secrets.compare_digest(api_key.encode(), expected.encode()):
        return Principal(subject="service-client", role="service")
    raise _unauthorized("Missing or invalid credentials")


def _unauthorized(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=message,
        headers={"WWW-Authenticate": "Bearer"},
    )


# Use in routes: def endpoint(principal: CurrentPrincipal): ...
CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
