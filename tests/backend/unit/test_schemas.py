import pytest
from pydantic import ValidationError

from backend.schemas import Segment


def test_segment_rejects_end_before_start() -> None:
    with pytest.raises(ValidationError):
        Segment(id=0, start=5.0, end=4.0, text="x")


def test_segment_rejects_negative_time() -> None:
    with pytest.raises(ValidationError):
        Segment(id=0, start=-1.0, end=1.0, text="x")
