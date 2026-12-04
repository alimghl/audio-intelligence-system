"""Clean up a raw transcript before it is saved: the same lines, minus Whisper's known quirks.

Each rule is conservative. It only removes what is clearly noise, and never rewrites words:
- tidy whitespace and spaces before punctuation;
- drop lines with no letters or digits ("...", "♪♪");
- drop whole lines that are well-known Whisper hallucinations from its subtitle training data
  ("Thanks for watching!", "Subtitles by the Amara.org community"), which it invents in silence;
- collapse the same line repeated back to back into one longer line (the model got stuck);
- fix overlapping or out-of-order timestamps, which can appear where two pieces of long audio
  meet, so playback highlighting moves forward cleanly.
"""

import re
import unicodedata
from dataclasses import dataclass

from backend.schemas import Segment

# Compared after lowercasing and removing everything but letters and digits.
HALLUCINATIONS = frozenset(
    {
        "thanksforwatching",
        "thankyouforwatching",
        "thankyousomuchforwatching",
        "pleasesubscribe",
        "pleasesubscribetomychannel",
        "likeandsubscribe",
        "subtitlesbytheamaraorgcommunity",
        "subtitlesbyamaraorg",
        "ご視聴ありがとうございました",
        "请不吝点赞订阅转发打赏支持明镜与点点栏目",
        "字幕由amaraorg社区提供",
    }
)
REPEAT_MAX_GAP_S = 2.0  # identical lines further apart than this are left alone

_SPACES = re.compile(r"\s+")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.!?;:%)\]])")


@dataclass(frozen=True, slots=True)
class CleanupStats:
    kept: int
    dropped_empty: int
    dropped_hallucinations: int
    merged_repeats: int
    fixed_timestamps: int

    @property
    def changed(self) -> bool:
        return any(
            (
                self.dropped_empty,
                self.dropped_hallucinations,
                self.merged_repeats,
                self.fixed_timestamps,
            )
        )


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = _SPACES.sub(" ", text).strip()
    return _SPACE_BEFORE_PUNCT.sub(r"\1", text)


def _key(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def clean_segments(segments: list[Segment]) -> tuple[list[Segment], CleanupStats]:
    """Return the cleaned segments (ids renumbered 0..n-1) and what was changed."""
    kept: list[Segment] = []
    empty = hallucinated = repeats = fixed = 0

    for segment in segments:
        text = clean_text(segment.text)
        key = _key(text)
        if not key:
            empty += 1
            continue
        if key in HALLUCINATIONS:
            hallucinated += 1
            continue

        start, end = segment.start, segment.end
        if kept:
            previous = kept[-1]
            if key == _key(previous.text) and start - previous.end <= REPEAT_MAX_GAP_S:
                kept[-1] = previous.model_copy(update={"end": max(previous.end, end)})
                repeats += 1
                continue
            if start < previous.start:  # out of order: never move backwards in time
                start, end, fixed = previous.start, max(end, previous.start), fixed + 1
            if start < previous.end:  # overlap: the earlier line ends where this one begins
                kept[-1] = previous.model_copy(update={"end": start})
                fixed += 1

        kept.append(segment.model_copy(update={"text": text, "start": start, "end": end}))

    renumbered = [seg.model_copy(update={"id": i}) for i, seg in enumerate(kept)]
    return renumbered, CleanupStats(len(renumbered), empty, hallucinated, repeats, fixed)
