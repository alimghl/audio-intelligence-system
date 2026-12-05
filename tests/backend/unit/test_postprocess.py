from backend.pipeline.postprocess import clean_segments, clean_text
from backend.schemas import Segment


def _segs(*items: tuple[float, float, str]) -> list[Segment]:
    return [Segment(id=i, start=s, end=e, text=t) for i, (s, e, t) in enumerate(items)]


def _view(segments: list[Segment]) -> list[tuple[int, float, float, str]]:
    return [(s.id, s.start, s.end, s.text) for s in segments]


def test_whitespace_and_punctuation_spacing_are_tidied() -> None:
    assert clean_text("  Hello  ,   world !\n ") == "Hello, world!"


def test_a_clean_transcript_is_left_alone() -> None:
    segments = _segs((0, 2, "Hello there."), (2.5, 4, "How are you?"))

    cleaned, stats = clean_segments(segments)

    assert cleaned == segments
    assert not stats.changed


def test_empty_and_symbol_only_lines_are_dropped() -> None:
    cleaned, stats = clean_segments(
        _segs((0, 1, "Hi."), (1, 2, "..."), (2, 3, "♪ ♪"), (3, 4, "Bye."))
    )

    assert _view(cleaned) == [(0, 0, 1, "Hi."), (1, 3, 4, "Bye.")]
    assert stats.dropped_empty == 2


def test_known_hallucinations_are_dropped_but_only_as_whole_lines() -> None:
    cleaned, stats = clean_segments(
        _segs(
            (0, 2, "I said thanks for watching the kids."),
            (50, 55, "Thanks for watching!"),
            (55, 58, "Subtitles by the Amara.org community"),
        )
    )

    assert [s.text for s in cleaned] == ["I said thanks for watching the kids."]
    assert stats.dropped_hallucinations == 2


def test_back_to_back_repeats_collapse_into_one_line() -> None:
    cleaned, stats = clean_segments(
        _segs((0, 2, "Okay."), (2, 4, "okay"), (4.5, 6, "Okay."), (6, 8, "Next point."))
    )

    assert _view(cleaned) == [(0, 0, 6, "Okay."), (1, 6, 8, "Next point.")]
    assert stats.merged_repeats == 2


def test_repeats_far_apart_are_kept() -> None:
    cleaned, _ = clean_segments(_segs((0, 1, "Yes."), (30, 31, "Yes.")))
    assert len(cleaned) == 2


def test_overlapping_lines_are_trimmed_so_time_only_moves_forward() -> None:
    cleaned, stats = clean_segments(
        _segs((0, 5, "First."), (4, 7, "Second."), (3, 8, "Out of order."))
    )

    assert _view(cleaned) == [
        (0, 0, 4, "First."),
        (1, 4, 4, "Second."),
        (2, 4, 8, "Out of order."),
    ]
    assert stats.fixed_timestamps == 3
    assert all(a.start <= b.start for a, b in zip(cleaned, cleaned[1:], strict=False))
