"""The transcript player: untrusted transcript text and URLs must never become markup."""

import json
import re

import pytest

pytest.importorskip("streamlit", reason="UI dependencies are in the 'ui' group")

from transcript_player import LOW_CONFIDENCE, build_html, confidence  # noqa: E402


def _segments(html: str) -> list[dict]:
    raw = re.search(r"const SEGMENTS = (.*);\n", html).group(1)
    return json.loads(raw.replace("<\\/", "</"))


def test_transcript_text_cannot_break_out_of_the_script() -> None:
    hostile = "</script><img src=x onerror=alert(1)>"
    html = build_html([{"start": 0, "end": 1, "text": hostile}], "http://api/a.mp3", 1.0)

    assert hostile not in html
    assert _segments(html)[0]["text"] == hostile


def test_audio_url_is_attribute_escaped() -> None:
    html = build_html([], 'http://api/a.mp3?x=1&y="2"', 0.0)
    assert 'src="http://api/a.mp3?x=1&amp;y=&quot;2&quot;"' in html


def test_low_confidence_lines_are_flagged() -> None:
    segments = [
        {"start": 0, "end": 1, "text": "clear", "avg_logprob": -0.1},
        {"start": 1, "end": 2, "text": "mumbled", "avg_logprob": -1.5},
        {"start": 2, "end": 3, "text": "unknown"},
    ]
    flags = [row["low"] for row in _segments(build_html(segments, "u", 3.0))]

    assert flags == [False, True, False]
    assert confidence(-1.5) < LOW_CONFIDENCE < confidence(-0.1)
