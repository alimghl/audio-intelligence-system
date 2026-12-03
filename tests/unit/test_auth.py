from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.config import get_settings
from backend.security import hash_password, issue_token, principal_from_token, verify_password


def test_password_hash_round_trip() -> None:
    stored = hash_password("correct horse")
    assert stored.startswith("scrypt$")
    assert verify_password("correct horse", stored)
    assert not verify_password("wrong horse", stored)


def test_same_password_gets_a_different_salt() -> None:
    assert hash_password("same") != hash_password("same")


@pytest.mark.parametrize("stored", ["", "plain", "bcrypt$1$2$3$4$5", "scrypt$x$8$1$AA==$AA=="])
def test_malformed_hashes_never_verify(stored: str) -> None:
    assert not verify_password("anything", stored)


@pytest.mark.usefixtures("test_env")
def test_token_round_trip() -> None:
    user_id = uuid4()
    token, expires_in = issue_token(user_id, "alice", "admin")

    principal = principal_from_token(token)
    assert principal.user_id == user_id
    assert principal.subject == "alice"
    assert principal.role == "admin"
    assert principal.sees_all_jobs
    assert expires_in == get_settings().auth_token_ttl_min * 60


@pytest.mark.usefixtures("test_env")
def test_expired_and_forged_tokens_are_rejected() -> None:
    claims = {"sub": str(uuid4()), "role": "user", "iss": "audio-intelligence-system"}
    secret = get_settings().auth_secret.get_secret_value()
    expired = jwt.encode({**claims, "exp": datetime.now(UTC) - timedelta(minutes=1)}, secret)
    forged = jwt.encode({**claims, "exp": datetime.now(UTC) + timedelta(hours=1)}, "x" * 40)

    for token in (expired, forged, "not-a-token"):
        with pytest.raises(HTTPException) as caught:
            principal_from_token(token)
        assert caught.value.status_code == 401


def test_login_returns_token_and_profile(api: TestClient) -> None:
    r = api.post("/v1/auth/login", json={"username": "alice", "password": "alice-password"})

    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["username"] == "alice"
    assert body["user"]["full_name"] == "Alice"
    assert body["user"]["role"] == "user"


@pytest.mark.parametrize(
    ("username", "password"), [("alice", "wrong-password"), ("nobody", "alice-password")]
)
def test_login_rejects_bad_credentials_with_one_message(
    api: TestClient, username: str, password: str
) -> None:
    r = api.post("/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 401
    assert r.json()["error"]["message"] == "Invalid username or password"


def test_me_and_whoami_accept_bearer_tokens(
    api: TestClient, login: Callable[[str], dict[str, str]]
) -> None:
    headers = login("root")

    assert api.get("/v1/auth/me", headers=headers).json()["role"] == "admin"
    assert api.get("/v1/whoami", headers=headers).json() == {"subject": "root", "role": "admin"}


def test_me_has_no_profile_for_service_clients(api: TestClient, auth: dict[str, str]) -> None:
    assert api.get("/v1/auth/me", headers=auth).status_code == 404


def test_seeding_is_idempotent(make_client: Callable[..., TestClient]) -> None:
    with make_client() as first:
        first.post("/v1/auth/login", json={"username": "bob", "password": "bob-password"})
    with make_client() as second:  # second startup against the same database
        r = second.post("/v1/auth/login", json={"username": "bob", "password": "bob-password"})
    assert r.status_code == 200
