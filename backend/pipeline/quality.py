"""Decide whether a finished transcript deserves a second look, using the model's own signals.

A transcript can be technically "successful" and still useless: the wrong language was chosen
and the model produced one word, the recording is mostly silence, or the model was guessing.
These checks turn that into explicit flags that the API, the web app and the logs all show.

Thresholds are module constants so they are easy to find and tune.
"""

from collections.abc import Sequence

from backend.engines.base import Transcription
from backend.engines.languages import language_name
from backend.schemas import QualityFlag, QualityMetrics, QualityReport, Segment

# Normal speech is 120-160 words/min. Pauses and music lower it, but not below this.
MIN_WORDS_PER_MIN = 10.0
MIN_AUDIO_S_FOR_RATE_CHECK = 10.0  # shorter clips legitimately have few words
MIN_SPEECH_RATIO = 0.10  # below this the file is practically silent
LOW_LOGPROB = -1.0  # segment average log-probability under which the model was guessing
MAX_LOW_CONFIDENCE_SHARE = 0.30
MIN_LANGUAGE_PROBABILITY = 0.60  # to trust the model's language identification
REPETITION_MIN_SEGMENTS = 6
REPETITION_MAX_DISTINCT = 0.40  # share of distinct lines under which output looks looped

# These scripts are written without spaces, so "words" are estimated from characters.
_CHARS_PER_WORD = {"zh": 2.0, "yue": 2.0, "ja": 2.0, "th": 4.0, "lo": 4.0, "km": 4.0, "my": 4.0}


def count_words(segments: Sequence[Segment], language: str | None) -> int:
    per_word = _CHARS_PER_WORD.get(language or "")
    if per_word:
        characters = sum(1 for seg in segments for ch in seg.text if ch.isalnum())
        return round(characters / per_word)
    return sum(len(seg.text.split()) for seg in segments)


def assess(result: Transcription, language_hint: str | None = None) -> QualityReport:
    """Build the quality report for one transcription."""
    segments = result.segments
    minutes = max(result.duration, 0.001) / 60
    words = count_words(segments, result.language)
    low_share = (
        sum(1 for seg in segments if seg.avg_logprob is not None and seg.avg_logprob < LOW_LOGPROB)
        / len(segments)
        if segments
        else 0.0
    )
    logprobs = [seg.avg_logprob for seg in segments if seg.avg_logprob is not None]
    speech_ratio = (
        min(1.0, result.speech_s / result.duration) if result.speech_s is not None else None
    )
    metrics = QualityMetrics(
        words=words,
        words_per_min=round(words / minutes, 1),
        speech_ratio=round(speech_ratio, 3) if speech_ratio is not None else None,
        mean_logprob=round(sum(logprobs) / len(logprobs), 3) if logprobs else None,
        low_confidence_share=round(low_share, 3),
        detected_language=result.detected_language,
        language_probability=result.language_probability,
    )

    flags: list[QualityFlag] = []
    silent = speech_ratio is not None and speech_ratio < MIN_SPEECH_RATIO
    long_enough = result.duration >= MIN_AUDIO_S_FOR_RATE_CHECK

    if not segments:
        flags.append(
            QualityFlag(
                code="empty_transcript",
                severity="error",
                message="No speech was recognised in this recording.",
            )
        )
    elif silent and long_enough:
        flags.append(
            QualityFlag(
                code="mostly_silence",
                severity="warning",
                message=f"Speech was detected in only {speech_ratio:.0%} of the recording.",
            )
        )
    elif long_enough and metrics.words_per_min < MIN_WORDS_PER_MIN:
        flags.append(
            QualityFlag(
                code="too_few_words",
                severity="warning",
                message=(
                    f"Only {words} word{'s' if words != 1 else ''} in "
                    f"{result.duration:.0f} seconds of audio. The selected language may be "
                    "wrong, or the audio may be too quiet or noisy."
                ),
            )
        )

    flags.extend(_language_flags(result, language_hint))

    if segments and low_share > MAX_LOW_CONFIDENCE_SHARE:
        flags.append(
            QualityFlag(
                code="low_confidence",
                severity="warning",
                message=(
                    f"The model was unsure about {low_share:.0%} of the lines. "
                    "Expect errors; poor audio quality is the usual cause."
                ),
            )
        )

    if len(segments) >= REPETITION_MIN_SEGMENTS:
        distinct = len({seg.text.strip().lower() for seg in segments}) / len(segments)
        if distinct < REPETITION_MAX_DISTINCT:
            flags.append(
                QualityFlag(
                    code="repetitive_output",
                    severity="warning",
                    message="The same lines repeat many times, which usually means the model "
                    "got stuck. Treat this transcript with caution.",
                )
            )

    return QualityReport(flags=flags, metrics=metrics)


def _language_flags(result: Transcription, hint: str | None) -> list[QualityFlag]:
    detected, probability = result.detected_language, result.language_probability
    if not detected or probability is None:
        return []
    if hint:
        if detected != hint and probability >= MIN_LANGUAGE_PROBABILITY:
            return [
                QualityFlag(
                    code="language_mismatch",
                    severity="warning",
                    message=(
                        f"You selected {language_name(hint)}, but the audio sounds like "
                        f"{language_name(detected)} ({probability:.0%} sure). "
                        "Re-upload with the right language, or leave it on automatic."
                    ),
                )
            ]
        return []
    if probability < MIN_LANGUAGE_PROBABILITY:
        return [
            QualityFlag(
                code="language_uncertain",
                severity="warning",
                message=(
                    f"The language was detected as {language_name(detected)} with only "
                    f"{probability:.0%} confidence. Choose the language manually for a "
                    "more reliable transcript."
                ),
            )
        ]
    return []
