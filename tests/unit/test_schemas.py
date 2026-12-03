import pytest
from pydantic import ValidationError

from backend.schemas import AskRequest, Segment


def test_segment_rejects_end_before_start() -> None:
    with pytest.raises(ValidationError):
        Segment(id=0, start=5.0, end=4.0, text="x")


def test_segment_rejects_negative_time() -> None:
    with pytest.raises(ValidationError):
        Segment(id=0, start=-1.0, end=1.0, text="x")


def test_ask_request_limits() -> None:
    assert AskRequest(question="What was said?").top_k == 5
    with pytest.raises(ValidationError):
        AskRequest(question="hi")  # too short
    with pytest.raises(ValidationError):
        AskRequest(question="valid question", top_k=50)  # too many
