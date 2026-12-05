"""Audio pre-processing with ffprobe / ffmpeg: inspect an upload, clean it up and normalize it."""

import json
import subprocess  # noqa: S404 - fixed argument lists, never a shell
from dataclasses import dataclass
from pathlib import Path

from backend.errors import PermanentError, TransientError

SAMPLE_RATE = 16_000

# Audio formats ffmpeg can decode for us. Video containers are deliberately not accepted:
# uploading a video just to throw away its picture wastes bandwidth. ffprobe still has the
# final say on whether a file is really audio.
SUPPORTED_EXTENSIONS = frozenset(
    {".aac", ".flac", ".m4a", ".mp3", ".oga", ".ogg", ".opus", ".wav", ".webm", ".wma"}
)

_PROBE_TIMEOUT_S = 30

# Light clean-up that helps speech recognition without changing timing:
# - highpass removes rumble below the voice range (AC hum, handling noise, traffic);
# - loudnorm brings quiet and loud recordings to the same speech level (EBU R128).
# Nothing here trims or stretches audio, so timestamps still match the original file.
PREPROCESS_FILTERS = "highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11"


@dataclass(frozen=True, slots=True)
class AudioInfo:
    duration_s: float
    codec: str
    sample_rate: int
    channels: int


def probe(path: Path) -> AudioInfo:
    """Read duration and format of the first audio stream. Raises PermanentError if unreadable."""
    command = [
        "ffprobe",
        "-v", "error",
        "-select_streams", "a:0",
        "-show_entries", "stream=codec_name,sample_rate,channels:format=duration",
        "-of", "json",
        str(path),
    ]  # fmt: skip
    completed = _run(command, timeout=_PROBE_TIMEOUT_S)
    if completed.returncode != 0:
        raise PermanentError(f"not a readable audio file ({_last_line(completed.stderr)})")

    data = json.loads(completed.stdout or "{}")
    streams = data.get("streams") or []
    if not streams:
        raise PermanentError("the file has no audio stream")
    stream = streams[0]
    try:
        duration = float(data["format"]["duration"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PermanentError("could not determine the audio duration") from exc
    if duration <= 0:
        raise PermanentError("the audio is empty")

    return AudioInfo(
        duration_s=round(duration, 3),
        codec=stream.get("codec_name", "unknown"),
        sample_rate=int(stream.get("sample_rate") or 0),
        channels=int(stream.get("channels") or 0),
    )


def normalize(
    source: Path, destination: Path, *, timeout_s: float, preprocess: bool = False
) -> Path:
    """Convert any input to 16 kHz mono 16-bit WAV, the format the STT engines expect.

    With preprocess=True the audio is also cleaned up (see PREPROCESS_FILTERS).
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(f".{destination.name}.partial")
    filters = ["-af", PREPROCESS_FILTERS] if preprocess else []
    command = [
        "ffmpeg",
        "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(source),
        "-vn", *filters, "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le",
        "-f", "wav", str(partial),
    ]  # fmt: skip
    completed = _run(command, timeout=timeout_s)
    if completed.returncode != 0:
        partial.unlink(missing_ok=True)
        raise PermanentError(f"could not decode audio ({_last_line(completed.stderr)})")
    partial.replace(destination)  # atomic: a retry never sees a half-written file
    return destination


def _run(command: list[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(  # noqa: S603
            command, capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"{command[0]} is not installed or not on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise TransientError(f"{command[0]} timed out after {timeout:.0f}s") from exc


def _last_line(stderr: str) -> str:
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    return lines[-1][:200] if lines else "no details"
