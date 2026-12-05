"""Split long audio into pieces that end in silence, and stitch the transcripts back together.

Why: one multi-hour file is a lot of memory for the model, and a failure late in the file would
otherwise throw away everything done before it. Pieces are transcribed one by one and each
result is saved as a checkpoint, so a retry continues where the last attempt stopped.

How the cuts are chosen (dynamic, not fixed-length):
1. The number of pieces is ceil(duration / JOB_CHUNK_S), and the ideal cut points divide the
   audio evenly, so there is never a tiny last piece.
2. Around each ideal cut the loudness curve is searched (+- JOB_CHUNK_SEARCH_S) for the quietest
   stretch, preferring silences closer to the ideal point. Cutting in a pause means no word is
   split between two pieces.

Everything here works on the normalized 16 kHz mono 16-bit WAV.
"""

import json
import math
import wave
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from backend.engines.base import Transcription
from backend.schemas import EngineInfo, Segment

FRAME_S = 0.1  # loudness is measured per 100 ms
SMOOTH_FRAMES = 5  # average over 0.5 s, so a pause beats a single quiet sample
SILENCE_FLOOR_DB = -100.0
DISTANCE_PENALTY_DB = 6.0  # a silence at the edge of the search window must be this much quieter
_READ_BLOCK_FRAMES = 600  # read 60 s of audio at a time; memory stays flat for any length


@dataclass(frozen=True, slots=True)
class ChunkSpan:
    """One piece of the audio, in seconds from the start of the full recording."""

    index: int
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def wav_duration(wav_path: Path) -> float:
    """Duration of a WAV file in seconds from its header, without reading samples."""
    with wave.open(str(wav_path), "rb") as wav:
        return wav.getnframes() / wav.getframerate()


def frame_energies(wav_path: Path, frame_s: float = FRAME_S) -> tuple[np.ndarray, float]:
    """Loudness (dBFS) of every frame and the total duration, reading the file in blocks."""
    with wave.open(str(wav_path), "rb") as wav:
        rate = wav.getframerate()
        frame_len = max(1, round(rate * frame_s))
        duration = wav.getnframes() / rate
        levels: list[np.ndarray] = []
        while pcm := wav.readframes(frame_len * _READ_BLOCK_FRAMES):
            samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
            usable = len(samples) // frame_len * frame_len
            if usable:
                frames = samples[:usable].reshape(-1, frame_len)
                levels.append(np.sqrt(np.mean(frames**2, axis=1)))
            if usable < len(samples):  # trailing partial frame
                levels.append(np.array([np.sqrt(np.mean(samples[usable:] ** 2))]))
    rms = np.concatenate(levels) if levels else np.zeros(0, dtype=np.float32)
    db = 20 * np.log10(np.maximum(rms, 10 ** (SILENCE_FLOOR_DB / 20)))
    return db.astype(np.float32), duration


def plan_chunks(
    energies_db: np.ndarray,
    duration_s: float,
    *,
    target_s: float,
    search_s: float,
    frame_s: float = FRAME_S,
) -> list[ChunkSpan]:
    """Choose where to cut. Audio up to target_s + search_s stays in one piece."""
    if duration_s <= target_s + search_s or len(energies_db) == 0:
        return [ChunkSpan(0, 0.0, round(duration_s, 3))]

    count = math.ceil(duration_s / target_s)
    piece_s = duration_s / count
    search_s = min(search_s, piece_s / 4)  # windows of neighbouring cuts never overlap
    smoothed = _moving_average(energies_db, SMOOTH_FRAMES)

    cuts: list[float] = []
    for k in range(1, count):
        ideal = k * piece_s
        cuts.append(_quietest_point(smoothed, ideal, search_s, frame_s))

    edges = [0.0, *cuts, round(duration_s, 3)]
    return [ChunkSpan(i, edges[i], edges[i + 1]) for i in range(len(edges) - 1)]


def _moving_average(values: np.ndarray, width: int) -> np.ndarray:
    if width <= 1 or len(values) < width:
        return values
    kernel = np.ones(width, dtype=np.float32) / width
    return np.convolve(values, kernel, mode="same")


def _quietest_point(smoothed: np.ndarray, ideal_s: float, search_s: float, frame_s: float) -> float:
    """Middle of the quietest frame near ideal_s; closer frames win when equally quiet."""
    centre = round(ideal_s / frame_s)
    radius = round(search_s / frame_s)
    lo, hi = max(1, centre - radius), min(len(smoothed) - 1, centre + radius)
    if hi <= lo:
        return round(ideal_s, 1)
    window = smoothed[lo : hi + 1]
    distance = np.abs(np.arange(lo, hi + 1) - centre) / max(radius, 1)
    best = lo + int(np.argmin(window + distance * DISTANCE_PENALTY_DB))
    return round(best * frame_s, 1)


def write_chunk(wav_path: Path, span: ChunkSpan, destination: Path) -> Path:
    """Copy one piece of the WAV to its own file (atomic, so a retry never reads half a file)."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(f".{destination.name}.partial")
    with wave.open(str(wav_path), "rb") as source:
        rate = source.getframerate()
        first, last = round(span.start * rate), min(round(span.end * rate), source.getnframes())
        source.setpos(first)
        pcm = source.readframes(max(0, last - first))
        with wave.open(str(partial), "wb") as out:
            out.setnchannels(source.getnchannels())
            out.setsampwidth(source.getsampwidth())
            out.setframerate(rate)
            out.writeframes(pcm)
    partial.replace(destination)
    return destination


# ---------- checkpoints ----------


def save_checkpoint(path: Path, span: ChunkSpan, result: Transcription) -> None:
    """Store a finished piece so a retry can skip it."""
    payload = {
        "start": span.start,
        "end": span.end,
        "segments": [segment.model_dump() for segment in result.segments],
        "language": result.language,
        "duration": result.duration,
        "engine": result.engine.model_dump(),
        "detected_language": result.detected_language,
        "language_probability": result.language_probability,
        "speech_s": result.speech_s,
    }
    partial = path.with_name(f".{path.name}.partial")
    partial.write_text(json.dumps(payload), encoding="utf-8")
    partial.replace(path)


def load_checkpoint(path: Path, span: ChunkSpan) -> Transcription | None:
    """The saved result for this exact piece, or None if missing, unreadable or for other cuts."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (data["start"], data["end"]) != (span.start, span.end):
            return None
        return Transcription(
            segments=[Segment(**segment) for segment in data["segments"]],
            language=data["language"],
            duration=data["duration"],
            engine=EngineInfo(**data["engine"]),
            detected_language=data["detected_language"],
            language_probability=data["language_probability"],
            speech_s=data["speech_s"],
        )
    except OSError, ValueError, KeyError, TypeError:
        return None


# ---------- stitching ----------


def merge(pieces: list[tuple[ChunkSpan, Transcription]]) -> Transcription:
    """One transcript for the whole recording: timestamps shifted by each piece's start."""
    if not pieces:
        raise ValueError("nothing to merge")
    if len(pieces) == 1 and pieces[0][0].start == 0:
        return pieces[0][1]

    segments: list[Segment] = []
    for span, result in pieces:
        for segment in result.segments:
            segments.append(
                segment.model_copy(
                    update={
                        "id": len(segments),
                        "start": round(segment.start + span.start, 3),
                        "end": round(segment.end + span.start, 3),
                    }
                )
            )

    results = [result for _, result in pieces]
    detected, probability = _vote_language(results)
    speech = [r.speech_s for r in results]
    return Transcription(
        segments=segments,
        language=next((r.language for r in results if r.language), None),
        duration=round(sum(r.duration for r in results), 3),
        engine=results[-1].engine,
        detected_language=detected,
        language_probability=probability,
        speech_s=round(sum(s for s in speech if s is not None), 3)
        if all(s is not None for s in speech)
        else None,
    )


def _vote_language(results: list[Transcription]) -> tuple[str | None, float | None]:
    """The language heard for the most audio, with its duration-weighted confidence."""
    weight: dict[str, float] = defaultdict(float)
    confidence: dict[str, float] = defaultdict(float)
    for r in results:
        if r.detected_language and r.language_probability is not None:
            seconds = max(r.duration, 0.001)
            weight[r.detected_language] += seconds
            confidence[r.detected_language] += seconds * r.language_probability
    if not weight:
        return None, None
    winner = max(weight, key=lambda code: weight[code])
    return winner, round(confidence[winner] / weight[winner], 4)
