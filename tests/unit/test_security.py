from fastapi.testclient import TestClient


def test_missing_credentials_return_401_in_contract_format(client: TestClient) -> None:
    r = client.get("/v1/whoami")
    assert r.status_code == 401
    assert r.json() == {
        "error": {"code": "unauthorized", "message": "Missing or invalid credentials"}
    }
    assert r.headers["WWW-Authenticate"] == "Bearer"


def test_wrong_key_returns_401(client: TestClient) -> None:
    assert client.get("/v1/whoami", headers={"X-API-Key": "wrong"}).status_code == 401


def test_invalid_bearer_token_returns_401(client: TestClient) -> None:
    r = client.get("/v1/whoami", headers={"Authorization": "Bearer nonsense"})
    assert r.status_code == 401
    assert r.json()["error"]["message"] == "Invalid or expired token"


def test_valid_key_returns_principal(client: TestClient, auth: dict[str, str]) -> None:
    r = client.get("/v1/whoami", headers=auth)
    assert r.status_code == 200
    assert r.json() == {"subject": "service-client", "role": "service"}


def test_health_needs_no_key(client: TestClient) -> None:
    assert client.get("/health").status_code == 200
