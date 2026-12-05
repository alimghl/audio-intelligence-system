from collections.abc import Callable

from fastapi.testclient import TestClient


def test_unknown_route_uses_error_format(client: TestClient) -> None:
    r = client.get("/nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_request_id_is_generated(client: TestClient) -> None:
    r = client.get("/health")
    assert len(r.headers["X-Request-ID"]) == 32


def test_valid_request_id_is_echoed(client: TestClient) -> None:
    r = client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert r.headers["X-Request-ID"] == "abc-123"


def test_unsafe_request_id_is_replaced(client: TestClient) -> None:
    r = client.get("/health", headers={"X-Request-ID": "bad id\nforged-log-line"})
    assert r.headers["X-Request-ID"] != "bad id\nforged-log-line"


def test_cors_disabled_by_default(client: TestClient) -> None:
    r = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert "access-control-allow-origin" not in r.headers


def test_cors_allows_configured_origin(make_client: Callable[..., TestClient]) -> None:
    client = make_client(CORS_ORIGINS="http://localhost:3000, http://example.com")
    r = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
