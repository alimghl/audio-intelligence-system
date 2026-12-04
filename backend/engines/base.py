"""The speech-to-text contract. The pipeline depends on this, never on a concrete engine."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from backend.schemas import EngineInfo, Segment


@dataclass(frozen=True, slots=True)
class Transcription:
    """What every engine returns. Timestamps are seconds from the start of the given file.

    The optional fields are the model's own view of the audio. They feed quality checks and
    may stay None for engines that do not report them.
    """

    segments: list[Segment]
    language: str | None  # the language the text was decoded in (the user's choice, or detected)
    duration: float
    engine: EngineInfo
    detected_language: str | None = None  # what the model itself believes was spoken
    language_probability: float | None = None  # confidence in detected_language, 0..1
    speech_s: float | None = None  # seconds of actual speech after silence removal


@runtime_checkable
class Transcriber(Protocol):
    name: str

    def load(self) -> None:
        """Load and warm up the model. Safe to call many times; only the first call works."""
        ...

    def transcribe(self, audio_path: Path, *, language: str | None = None) -> Transcription:
        """Transcribe one file."""
        ...
