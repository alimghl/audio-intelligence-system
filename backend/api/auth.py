from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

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


@router.post("/login")
def login(body: LoginRequest, session: DbSession) -> TokenResponse:
    """Exchange a username and password for a Bearer token."""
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


@router.get("/me")
def me(principal: CurrentPrincipal, session: DbSession) -> UserOut:
    """The signed-in user. Service clients (API key) have no user profile."""
    user = session.get(User, principal.user_id) if principal.user_id else None
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No user profile for these credentials")
    return UserOut.model_validate(user)
