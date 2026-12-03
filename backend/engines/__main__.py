"""Manual check: uv run python -m backend.engines samples/jfk.flac [language]"""

import sys
from pathlib import Path

from backend.engines.factory import get_transcriber
from backend.observability import configure_logging


def _mmss(seconds: float) -> str:
    minutes, secs = divmod(seconds, 60)
    return f"{int(minutes):02d}:{secs:05.2f}"


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("usage: python -m backend.engines <audio-file> [language]")
    configure_logging()
    language = sys.argv[2] if len(sys.argv) > 2 else None
    result = get_transcriber().transcribe(Path(sys.argv[1]), language=language)
    print(f"\n{result.engine.model_dump()} language={result.language} duration={result.duration}s")
    for segment in result.segments:
        print(f"[{_mmss(segment.start)} -> {_mmss(segment.end)}] {segment.text}")


if __name__ == "__main__":
    main()
