"""The web app's HTTP client, against a fake API: URLs, auth header, uploads and error handling.

No backend runs here. Requests are answered by an httpx MockTransport, so these tests describe
exactly what the web app expects from the API contract.
"""

import json
from collections.abc import Callable

import httpx
import pytest
from api_client import ApiClient, ApiError

BASE = "http://api.test"
Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture
def fake_api(monkeypatch: pytest.MonkeyPatch) -> Callable[[Handler], list[httpx.Request]]:
    """Route the client's requests to `handler` and record them."""

    def _install(handler: Handler) -> list[httpx.Request]:
        seen: list[httpx.Request] = []

        def transport(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return handler(request)

        mock = httpx.Client(transport=httpx.MockTransport(transport))
        monkeypatch.setattr(httpx, "request", mock.request)
        return seen

    return _install


def test_login_posts_credentials_without_a_token(fake_api) -> None:
    seen = fake_api(lambda _: httpx.Response(200, json={"access_token": "t", "user": {}}))

    body = ApiClient(BASE).login("alice", "secret")

    assert body["access_token"] == "t"
    request = seen[0]
    assert (request.method, str(request.url)) == ("POST", f"{BASE}/v1/auth/login")
    assert json.loads(request.content) == {"username": "alice", "password": "secret"}
    assert "authorization" not in request.headers


def test_calls_send_the_bearer_token(fake_api) -> None:
    seen = fake_api(lambda _: httpx.Response(200, json={"items": [{"job_id": "1"}]}))

    jobs = ApiClient(BASE, token="abc").list_jobs()

    assert jobs == [{"job_id": "1"}]
    assert seen[0].headers["authorization"] == "Bearer abc"
    assert seen[0].url.path == "/v1/transcriptions"


def test_api_error_message_is_shown_as_is(fake_api) -> None:
    error = {"error": {"code": "unsupported_media_type", "message": "Unsupported file type."}}
    fake_api(lambda _: httpx.Response(415, json=error))

    with pytest.raises(ApiError) as caught:
        ApiClient(BASE, token="abc").get_job("1")

    assert (caught.value.status_code, caught.value.message) == (415, "Unsupported file type.")


def test_errors_without_the_contract_body_get_a_generic_message(fake_api) -> None:
    fake_api(lambda _: httpx.Response(502, text="<html>Bad gateway</html>"))

    with pytest.raises(ApiError) as caught:
        ApiClient(BASE).capabilities()

    assert caught.value.message == "Request failed with status 502"


def test_unreachable_api_is_reported_and_health_is_false(fake_api) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    fake_api(refuse)

    with pytest.raises(ApiError) as caught:
        ApiClient(BASE).list_jobs()
    assert caught.value.status_code == 0
    assert ApiClient(BASE).is_healthy() is False


def test_upload_sends_multipart_with_a_long_timeout(fake_api) -> None:
    seen = fake_api(lambda _: httpx.Response(202, json={"job_id": "j1", "status": "QUEUED"}))

    created = ApiClient(BASE, token="abc").upload("call.mp3", b"ID3data", "audio/mpeg", None)

    assert created["job_id"] == "j1"
    request = seen[0]
    assert request.headers["content-type"].startswith("multipart/form-data")
    body = request.read()
    assert b'name="file"; filename="call.mp3"' in body
    assert b'name="language"\r\n\r\n\r\n' in body  # empty = let the model detect it
    assert request.extensions["timeout"]["read"] == 600.0


def test_srt_and_audio_link_use_the_documented_routes(fake_api) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/audio-link"):
            return httpx.Response(200, json={"url": "/v1/media/j1/audio?expires=1&signature=s"})
        return httpx.Response(200, text="1\n00:00:00,000 --> 00:00:01,000\nHi\n")

    seen = fake_api(answer)
    client = ApiClient(BASE, token="abc")

    assert client.get_srt("j1").startswith("1\n")
    assert client.get_audio_link("j1").startswith("/v1/media/j1/audio?")
    assert seen[0].url.params["format"] == "srt"
    assert seen[1].url.path == "/v1/transcriptions/j1/audio-link"


def test_log_filters_drop_empty_values(fake_api) -> None:
    seen = fake_api(lambda _: httpx.Response(200, json={"items": [], "next_before_id": None}))

    ApiClient(BASE, token="abc").admin_logs(level="error", service="", job_id=None, limit=50)

    assert dict(seen[0].url.params) == {"level": "error", "limit": "50"}
