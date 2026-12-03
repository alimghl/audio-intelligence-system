"""Authentication behind one dependency. Routes depend on Principal, never on headers."""

import secrets
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader

from backend.config import get_settings

# auto_error=False: we raise our own 401 so the error body matches the API contract.
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


@dataclass(frozen=True)
class Principal:
    """Who is calling. Today only service clients; JWT users can be added in get_principal."""

    subject: str
    role: Literal["service", "user", "admin"]


def get_principal(api_key: Annotated[str | None, Security(_api_key_header)]) -> Principal:
    """Resolve the caller from the request. Add 'Authorization: Bearer <jwt>' support here later."""
    expected = get_settings().api_key.get_secret_value()
    if api_key and secrets.compare_digest(api_key.encode(), expected.encode()):
        return Principal(subject="service-client", role="service")
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid API key",
        headers={"WWW-Authenticate": "ApiKey"},
    )


# Use in routes: def endpoint(principal: CurrentPrincipal): ...
CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
