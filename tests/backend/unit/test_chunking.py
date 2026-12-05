import wave
from pathlib import Path

import numpy as np
import pytest

from backend.engines.base import Transcription
from backend.pipeline import chunking
from backend.pipeline.chunking import ChunkSpan
from backend.schemas import EngineInfo, Segment

ENGINE = EngineInfo(name="fake", model="fake", device="cpu", compute_type="none")


def _speech(seconds: float, frame_s: float = chunking.FRAME_S) -> np.ndarray:
    """A loudness curve of continuous speech (-20 dBFS)."""
    return np.full(round(seconds / frame_s), -20.0, dtype=np.float32)


def _silence(curve: np.ndarray, at_s: float, length_s: float = 1.0) -> np.ndarray:
    start = round(at_s / chunking.FRAME_S)
    curve[start : start + round(length_s / chunking.FRAME_S)] = chunking.SILENCE_FLOOR_DB
    return curve


def _result(segments: list[tuple[float, float]], duration: float, **kw: object) -> Transcription:
    return Transcription(
        segments=[
            Segment(id=i, start=s, end=e, text=f"line {i}", avg_logprob=-0.2)
            for i, (s, e) in enumerate(segments)
        ],
        language=kw.get("language", "en"),  # type: ignore[arg-type]
        duration=duration,
        engine=ENGINE,
        detected_language=kw.get("detected", "en"),  # type: ignore[arg-type]
        language_probability=kw.get("probability", 0.9),  # type: ignore[arg-type]
        speech_s=kw.get("speech_s", duration),  # type: ignore[arg-type]
    )


def _write_wav(path: Path, samples: np.ndarray, rate: int = 16_000) -> Path:
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes((samples * 32767).astype("<i2").tobytes())
    return path


# ---------- planning ----------


def test_short_audio_stays_in_one_piece() -> None:
    spans = chunking.plan_chunks(_speech(650), 650.0, target_s=600, search_s=60)
    assert spans == [ChunkSpan(0, 0.0, 650.0)]


def test_long_audio_is_split_evenly_without_a_tiny_last_piece() -> None:
    spans = chunking.plan_chunks(_speech(1500), 1500.0, target_s=600, search_s=60)

    assert len(spans) == 3  # ceil(1500 / 600)
    assert [s.start for s in spans] == [0.0, 500.0, 1000.0]  # no silence: the ideal points
    assert spans[-1].end == 1500.0
    assert all(a.end == b.start for a, b in zip(spans, spans[1:], strict=False))


def test_cuts_move_to_the_nearby_silence() -> None:
    curve = _silence(_silence(_speech(1500), at_s=530), at_s=962)

    spans = chunking.plan_chunks(curve, 1500.0, target_s=600, search_s=60)

    assert 530.0 <= spans[1].start <= 531.0  # inside the 1 s pause
    assert 962.0 <= spans[2].start <= 963.0


def test_silence_outside_the_search_window_is_ignored() -> None:
    curve = _silence(_speech(1500), at_s=400)  # 100 s from the ideal cut at 500 s

    spans = chunking.plan_chunks(curve, 1500.0, target_s=600, search_s=60)

    assert spans[1].start == 500.0


def test_the_closer_of_two_equal_silences_wins() -> None:
    curve = _silence(_silence(_speech(1500), at_s=455), at_s=510)

    spans = chunking.plan_chunks(curve, 1500.0, target_s=600, search_s=60)

    assert 510.0 <= spans[1].start <= 511.0


# ---------- audio files ----------


def test_frame_energies_find_the_quiet_part_of_a_real_file(tmp_path: Path) -> None:
    rate = 16_000
    t = np.arange(rate * 3) / rate
    tone = 0.3 * np.sin(2 * np.pi * 440 * t)
    tone[rate : rate * 2] = 0  # second 1-2 is silent
    wav = _write_wav(tmp_path / "a.wav", tone)

    energies, duration = chunking.frame_energies(wav)

    assert duration == pytest.approx(3.0)
    assert len(energies) == 30
    assert energies[15] == chunking.SILENCE_FLOOR_DB
    assert energies[5] > -15


def test_write_chunk_copies_exactly_the_span(tmp_path: Path) -> None:
    wav = _write_wav(tmp_path / "a.wav", np.zeros(16_000 * 10))

    piece = chunking.write_chunk(wav, ChunkSpan(1, 2.5, 7.0), tmp_path / "chunks" / "0001.wav")

    with wave.open(str(piece), "rb") as out:
        assert out.getnframes() == 16_000 * 4.5
        assert out.getframerate() == 16_000


# ---------- checkpoints ----------


def test_checkpoint_round_trip(tmp_path: Path) -> None:
    span, result = ChunkSpan(2, 100.0, 200.0), _result([(0, 2), (3, 5)], 100.0)
    path = tmp_path / "0002.json"

    chunking.save_checkpoint(path, span, result)

    assert chunking.load_checkpoint(path, span) == result


def test_checkpoint_for_different_cuts_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "0001.json"
    chunking.save_checkpoint(path, ChunkSpan(1, 100.0, 200.0), _result([(0, 1)], 100.0))

    assert chunking.load_checkpoint(path, ChunkSpan(1, 101.0, 200.0)) is None


@pytest.mark.parametrize("content", [None, "", "{not json", '{"start": 0}'])
def test_missing_or_broken_checkpoints_are_ignored(tmp_path: Path, content: str | None) -> None:
    path = tmp_path / "0000.json"
    if content is not None:
        path.write_text(content)

    assert chunking.load_checkpoint(path, ChunkSpan(0, 0.0, 10.0)) is None


# ---------- stitching ----------


def test_merge_offsets_timestamps_and_renumbers() -> None:
    merged = chunking.merge(
        [
            (ChunkSpan(0, 0.0, 500.0), _result([(1, 3), (490, 499)], 500.0, speech_s=400)),
            (ChunkSpan(1, 500.0, 1000.0), _result([(0.5, 2)], 500.0, speech_s=300)),
        ]
    )

    assert [(s.id, s.start, s.end) for s in merged.segments] == [
        (0, 1, 3),
        (1, 490, 499),
        (2, 500.5, 502),
    ]
    assert merged.duration == 1000.0
    assert merged.speech_s == 700.0


def test_merge_takes_the_language_heard_for_most_audio() -> None:
    merged = chunking.merge(
        [
            (ChunkSpan(0, 0, 100), _result([], 100, detected="de", probability=0.5)),
            (ChunkSpan(1, 100, 400), _result([], 300, detected="en", probability=0.9)),
            (ChunkSpan(2, 400, 600), _result([], 200, detected="en", probability=0.6)),
        ]
    )

    assert merged.detected_language == "en"
    assert merged.language_probability == pytest.approx(0.78)  # (300*0.9 + 200*0.6) / 500


def test_merge_of_one_piece_is_unchanged() -> None:
    result = _result([(0, 1)], 10)
    assert chunking.merge([(ChunkSpan(0, 0, 10), result)]) is result
