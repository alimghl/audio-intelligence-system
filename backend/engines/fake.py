"""Deterministic engine for tests and CI: no model download, no GPU, instant."""

import wave
from pathlib import Path

from backend.engines.base import Transcription
from backend.errors import PermanentError
from backend.schemas import EngineInfo, Segment


class FakeTranscriber:
    name = "fake"

    def __init__(self, segment_s: float = 5.0, default_duration_s: float = 12.0) -> None:
        self.segment_s = segment_s
        self.default_duration_s = default_duration_s

    def load(self) -> None:
        return None

    def transcribe(self, audio_path: Path, *, language: str | None = None) -> Transcription:
        if not audio_path.is_file():
            raise PermanentError(f"audio file not found: {audio_path.name}")
        duration = self._duration(audio_path)

        segments: list[Segment] = []
        start = 0.0
        while start < duration:
            end = min(start + self.segment_s, duration)
            segments.append(
                Segment(
                    id=len(segments),
                    start=round(start, 3),
                    end=round(end, 3),
                    text=f"Fake segment {len(segments)} from {start:.1f}s to {end:.1f}s.",
                    avg_logprob=-0.1,
                )
            )
            start = end

        return Transcription(
            segments=segments,
            language=language or "en",
            duration=round(duration, 3),
            engine=EngineInfo(name=self.name, model="fake", device="cpu", compute_type="none"),
            detected_language=language or "en",
            language_probability=1.0,
            speech_s=round(duration, 3),
        )

    def _duration(self, path: Path) -> float:
        """Real duration for WAV (the pipeline always sends WAV); a fixed value otherwise."""
        if path.suffix.lower() != ".wav":
            return self.default_duration_s
        try:
            with wave.open(str(path), "rb") as wav:
                return wav.getnframes() / wav.getframerate()
        except (wave.Error, EOFError) as exc:
            raise PermanentError(f"invalid WAV file: {path.name}") from exc
