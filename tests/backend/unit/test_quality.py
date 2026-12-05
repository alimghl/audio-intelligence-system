"""Quality flags: the checks that catch "successful" transcripts that are actually useless."""

import pytest

from backend.engines.base import Transcription
from backend.pipeline import quality
from backend.schemas import EngineInfo, Segment

ENGINE = EngineInfo(name="test", model="test", device="cpu", compute_type="none")


def _segment(idx: int, text: str, logprob: float = -0.2) -> Segment:
    return Segment(id=idx, start=idx * 5.0, end=idx * 5.0 + 4, text=text, avg_logprob=logprob)


def _result(
    texts: list[str],
    *,
    duration: float = 60.0,
    language: str = "en",
    detected: str | None = "en",
    probability: float | None = 0.97,
    speech_s: float | None = None,
    logprob: float = -0.2,
) -> Transcription:
    return Transcription(
        segments=[_segment(i, text, logprob) for i, text in enumerate(texts)],
        language=language,
        duration=duration,
        engine=ENGINE,
        detected_language=detected,
        language_probability=probability,
        speech_s=speech_s if speech_s is not None else duration * 0.8,
    )


def _codes(report) -> set[str]:
    return {flag.code for flag in report.flags}


SPEECH = [
    "this is a perfectly normal sentence about the quarterly numbers " + str(i) for i in range(12)
]


def test_a_healthy_transcript_has_no_flags() -> None:
    report = quality.assess(_result(SPEECH), language_hint=None)

    assert report.flags == []
    assert not report.needs_review
    assert report.metrics.words == 12 * 11
    assert report.metrics.words_per_min == pytest.approx(132, abs=1)


def test_wrong_language_with_one_word_is_flagged_twice() -> None:
    """Hindi was chosen for English audio, so the model produced a single word."""
    result = _result(
        ["नमस्ते"], language="hi", detected="en", probability=0.93, speech_s=45, duration=60
    )

    report = quality.assess(result, language_hint="hi")

    assert _codes(report) == {"too_few_words", "language_mismatch"}
    mismatch = next(f for f in report.flags if f.code == "language_mismatch")
    assert "Hindi" in mismatch.message
    assert "English" in mismatch.message
    assert "93%" in mismatch.message
    few = next(f for f in report.flags if f.code == "too_few_words")
    assert "1 word " in few.message


def test_short_clips_are_not_judged_on_word_count() -> None:
    report = quality.assess(_result(["Okay."], duration=4), language_hint=None)

    assert report.flags == []


def test_no_segments_is_an_error() -> None:
    report = quality.assess(_result([], speech_s=0), language_hint=None)

    assert _codes(report) == {"empty_transcript"}
    assert report.flags[0].severity == "error"


def test_a_recording_that_is_mostly_silence_says_so_instead_of_too_few_words() -> None:
    report = quality.assess(_result(["hello there"], duration=120, speech_s=4), language_hint=None)

    assert _codes(report) == {"mostly_silence"}


def test_a_matching_language_choice_is_not_flagged() -> None:
    report = quality.assess(_result(SPEECH, detected="en"), language_hint="en")

    assert report.flags == []


def test_an_unsure_language_check_does_not_contradict_the_user() -> None:
    result = _result(SPEECH, language="hi", detected="en", probability=0.40)

    assert quality.assess(result, language_hint="hi").flags == []


def test_failed_language_check_is_ignored() -> None:
    result = _result(SPEECH, detected=None, probability=None)

    assert quality.assess(result, language_hint="hi").flags == []


def test_uncertain_automatic_detection_suggests_choosing_a_language() -> None:
    report = quality.assess(_result(SPEECH, detected="ur", probability=0.45), language_hint=None)

    assert _codes(report) == {"language_uncertain"}
    assert "Urdu" in report.flags[0].message


def test_many_low_confidence_lines_are_flagged() -> None:
    report = quality.assess(_result(SPEECH, logprob=-1.4), language_hint=None)

    assert _codes(report) == {"low_confidence"}
    assert report.metrics.low_confidence_share == 1.0


def test_a_few_unsure_lines_are_not_enough() -> None:
    result = _result(SPEECH)
    result.segments[0].avg_logprob = -1.5

    assert quality.assess(result, language_hint=None).flags == []


def test_looping_output_is_flagged() -> None:
    report = quality.assess(_result(["Thank you."] * 10, duration=100), language_hint=None)

    assert "repetitive_output" in _codes(report)


def test_unspaced_scripts_are_counted_by_characters() -> None:
    text = "今天我们来讨论一下第三季度的销售数据和下一步的计划安排"
    result = _result([text] * 6, language="zh", detected="zh")

    report = quality.assess(result, language_hint="zh")

    assert report.metrics.words > 6 * 5  # whitespace splitting would count only 6
    assert "too_few_words" not in _codes(report)


def test_engines_that_report_nothing_extra_still_work() -> None:
    result = Transcription(
        segments=[_segment(i, t) for i, t in enumerate(SPEECH)],
        language="en",
        duration=60,
        engine=ENGINE,
    )

    report = quality.assess(result, language_hint=None)

    assert report.flags == []
    assert report.metrics.speech_ratio is None
