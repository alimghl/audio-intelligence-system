"""The speech-to-text contract. The pipeline depends on this, never on a concrete engine."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from backend.schemas import EngineInfo, Segment


@dataclass(frozen=True, slots=True)
class Transcription:
    """What every engine returns. Timestamps are seconds from the start of the given file."""

    segments: list[Segment]
    language: str | None
    duration: float
    engine: EngineInfo


@runtime_checkable
class Transcriber(Protocol):
    name: str

    def load(self) -> None:
        """Load and warm up the model. Safe to call many times; only the first call works."""
        ...

    def transcribe(self, audio_path: Path, *, language: str | None = None) -> Transcription:
        """Transcribe one file."""
        ...
