"""Small HTTP client for the backend API. The UI never talks to the database or models."""

from dataclasses import dataclass
from typing import Any

import httpx

# Uploads of a few hundred MB need far longer than ordinary calls.
_TIMEOUT = httpx.Timeout(30.0, connect=5.0)
_UPLOAD_TIMEOUT = httpx.Timeout(600.0, connect=5.0)
_HEALTH_TIMEOUT = httpx.Timeout(2.0)


class ApiError(Exception):
    """An error response from the API, carrying its readable message."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


@dataclass
class ApiClient:
    base_url: str
    token: str | None = None

    def login(self, username: str, password: str) -> dict[str, Any]:
        return self._request(
            "POST", "/v1/auth/login", json={"username": username, "password": password}
        )

    def list_jobs(self) -> list[dict[str, Any]]:
        return self._request("GET", "/v1/transcriptions")["items"]

    def admin_overview(self) -> dict[str, Any]:
        return self._request("GET", "/v1/admin/overview")

    def capabilities(self) -> dict[str, Any]:
        return self._request("GET", "/v1/capabilities")

    def admin_logs(self, **filters: Any) -> dict[str, Any]:
        params = {key: value for key, value in filters.items() if value not in (None, "")}
        return self._request("GET", "/v1/admin/logs", params=params)

    def get_job(self, job_id: str) -> dict[str, Any]:
        return self._request("GET", f"/v1/transcriptions/{job_id}")

    def get_result(self, job_id: str) -> dict[str, Any]:
        return self._request("GET", f"/v1/transcriptions/{job_id}/result")

    def get_srt(self, job_id: str) -> str:
        return self._send(
            "GET", f"/v1/transcriptions/{job_id}/result", params={"format": "srt"}
        ).text

    def get_audio_link(self, job_id: str) -> str:
        """Path of a signed, short-lived audio URL the browser can stream and seek."""
        return self._request("GET", f"/v1/transcriptions/{job_id}/audio-link")["url"]

    def is_healthy(self) -> bool:
        try:
            return self._send("GET", "/health", timeout=_HEALTH_TIMEOUT).is_success
        except ApiError:
            return False

    def upload(
        self, filename: str, data: bytes, mime: str | None, language: str | None
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/v1/transcriptions",
            files={"file": (filename, data, mime or "application/octet-stream")},
            data={"language": language or ""},
            timeout=_UPLOAD_TIMEOUT,
        )

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        return self._send(method, path, **kwargs).json()

    def _send(
        self, method: str, path: str, *, timeout: httpx.Timeout = _TIMEOUT, **kwargs: Any
    ) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            response = httpx.request(
                method, f"{self.base_url}{path}", headers=headers, timeout=timeout, **kwargs
            )
        except httpx.HTTPError as exc:
            raise ApiError(0, "Cannot reach the API. Is the backend running?") from exc
        if response.is_error:
            raise ApiError(response.status_code, _error_message(response))
        return response


def _error_message(response: httpx.Response) -> str:
    try:
        return response.json()["error"]["message"]
    except ValueError, KeyError, TypeError:
        return f"Request failed with status {response.status_code}"
