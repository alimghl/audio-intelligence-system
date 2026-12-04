from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from backend.api.openapi import errors
from backend.db.models import User
from backend.db.session import DbSession
from backend.observability import get_logger
from backend.schemas import LoginRequest, TokenResponse, UserOut
from backend.security import (
    DUMMY_PASSWORD_HASH,
    CurrentPrincipal,
    issue_token,
    verify_password,
)

log = get_logger(__name__)

router = APIRouter(prefix="/v1/auth", tags=["auth"])


@router.post("/login", summary="Sign in", responses=errors(401, 422))
def login(body: LoginRequest, session: DbSession) -> TokenResponse:
    """Exchange a username and password for a Bearer token.

    Send the returned `access_token` as `Authorization: Bearer <token>` on later calls. The
    token expires after `expires_in` seconds; sign in again to get a new one. Wrong username,
    wrong password and disabled accounts all return the same `401`.

    Roles: no authentication.
    """
    user = session.scalar(select(User).where(User.username == body.username))
    # Always run the hash check so response time does not reveal which usernames exist.
    password_ok = verify_password(
        body.password, user.password_hash if user else DUMMY_PASSWORD_HASH
    )
    if user is None or not password_ok or not user.is_active:
        log.info("login_failed")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")

    token, expires_in = issue_token(user.id, user.username, user.role)
    log.info("login_ok", user_id=str(user.id))
    return TokenResponse(
        access_token=token, expires_in=expires_in, user=UserOut.model_validate(user)
    )


@router.get("/me", summary="Current user", responses=errors(401, 404))
def me(principal: CurrentPrincipal, session: DbSession) -> UserOut:
    """The account behind the Bearer token.

    Service clients (API key) have no user profile and get `404`.

    Roles: `user`, `admin`.
    """
    user = session.get(User, principal.user_id) if principal.user_id else None
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No user profile for these credentials")
    return UserOut.model_validate(user)
