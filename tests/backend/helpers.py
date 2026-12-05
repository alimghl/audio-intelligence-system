"""Helpers shared by backend tests: test audio files and the ffmpeg skip marker."""

import math
import shutil
import struct
import wave
from pathlib import Path

import pytest

requires_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed",
)


def write_wav(path: Path, seconds: float, rate: int = 16_000, tone_hz: float = 440.0) -> Path:
    """Write a mono 16-bit WAV with a quiet sine tone."""
    frames = int(seconds * rate)
    samples = (int(3000 * math.sin(2 * math.pi * tone_hz * i / rate)) for i in range(frames))
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"".join(struct.pack("<h", s) for s in samples))
    return path
