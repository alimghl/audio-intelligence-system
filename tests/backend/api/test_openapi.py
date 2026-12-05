"""The published API contract: every route documented, every non-public route behind auth."""

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app

# Routes reachable without credentials. Adding one here should be a deliberate decision.
PUBLIC_OPERATIONS = {"health", "login", "get_signed_audio"}


def _operations() -> list[tuple[str, str, dict[str, Any]]]:
    spec = create_app().openapi()
    return [
        (method.upper(), path, op)
        for path, ops in spec["paths"].items()
        for method, op in ops.items()
    ]


OPERATIONS = _operations()


@pytest.mark.parametrize(("method", "path", "op"), OPERATIONS, ids=lambda v: str(v)[:40])
def test_operation_is_documented(method: str, path: str, op: dict[str, Any]) -> None:
    assert op.get("summary"), f"{method} {path} has no summary"
    assert op.get("description"), f"{method} {path} has no description (docstring)"
    assert op.get("tags"), f"{method} {path} has no tag"
    assert "Roles:" in op["description"], f"{method} {path} does not say who may call it"
    for code, response in op["responses"].items():
        if code.startswith(("4", "5")):
            ref = response["content"]["application/json"]["schema"]["$ref"]
            assert ref.endswith("/ErrorResponse"), f"{method} {path} {code} uses {ref}"


def test_operation_ids_are_unique() -> None:
    ids = [op["operationId"] for _, _, op in OPERATIONS]
    assert len(ids) == len(set(ids))


def test_only_the_allowlisted_operations_are_public() -> None:
    public = {op["operationId"] for _, _, op in OPERATIONS if not op.get("security")}
    assert public == PUBLIC_OPERATIONS


@pytest.mark.parametrize(
    ("method", "path"),
    [(m, p) for m, p, op in OPERATIONS if op.get("security")],
)
def test_protected_operations_reject_anonymous_callers(
    api: TestClient, method: str, path: str
) -> None:
    response = api.request(method, path.replace("{job_id}", str(uuid4())))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
