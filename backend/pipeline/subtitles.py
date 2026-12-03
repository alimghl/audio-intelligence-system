"""Subtitle export."""

from collections.abc import Iterable

from backend.schemas import Segment


def srt_timestamp(seconds: float) -> str:
    """Format seconds as an SRT timestamp: HH:MM:SS,mmm."""
    total_ms = round(max(seconds, 0.0) * 1000)
    hours, rest = divmod(total_ms, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, ms = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def to_srt(segments: Iterable[Segment]) -> str:
    """Render segments as an SRT document. Cue numbers start at 1."""
    cues = [
        f"{number}\n{srt_timestamp(seg.start)} --> {srt_timestamp(seg.end)}\n{seg.text}\n"
        for number, seg in enumerate(segments, start=1)
    ]
    return "\n".join(cues)
