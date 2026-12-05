import subprocess
import wave
from pathlib import Path

import pytest

from backend.errors import PermanentError
from backend.pipeline import audio
from tests.backend.helpers import requires_ffmpeg, write_wav

pytestmark = requires_ffmpeg


def test_probe_reads_duration_and_format(tmp_path: Path) -> None:
    info = audio.probe(write_wav(tmp_path / "a.wav", 2.5, rate=44_100))

    assert info.duration_s == pytest.approx(2.5, abs=0.01)
    assert info.sample_rate == 44_100
    assert info.channels == 1
    assert info.codec == "pcm_s16le"


def test_normalize_converts_any_input_to_16k_mono_wav(tmp_path: Path) -> None:
    source = tmp_path / "stereo.mp3"
    subprocess.run(  # noqa: S603
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2",  # noqa: S607
         "-ac", "2", "-ar", "44100", str(source)],
        check=True,
    )  # fmt: skip

    output = audio.normalize(source, tmp_path / "out" / "audio.wav", timeout_s=60)

    with wave.open(str(output), "rb") as wav:
        assert wav.getframerate() == audio.SAMPLE_RATE
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getnframes() / wav.getframerate() == pytest.approx(2, abs=0.1)
    assert not list(output.parent.glob(".*partial"))


@pytest.mark.parametrize("content", [b"", b"\x00" * 4096, b"ID3 definitely not mp3 data"])
def test_unreadable_files_are_permanent_errors(tmp_path: Path, content: bytes) -> None:
    bad = tmp_path / "bad.mp3"
    bad.write_bytes(content)

    with pytest.raises(PermanentError):
        audio.probe(bad)
    with pytest.raises(PermanentError):
        audio.normalize(bad, tmp_path / "out.wav", timeout_s=30)
    assert not (tmp_path / "out.wav").exists()


def test_video_without_audio_is_rejected(tmp_path: Path) -> None:
    silent_video = tmp_path / "clip.mp4"
    subprocess.run(  # noqa: S603
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=1",  # noqa: S607
         str(silent_video)],
        check=True,
    )  # fmt: skip

    with pytest.raises(PermanentError, match="no audio stream"):
        audio.probe(silent_video)


@requires_ffmpeg
def test_preprocessing_cleans_up_without_changing_the_length(tmp_path: Path) -> None:
    source = write_wav(tmp_path / "in.wav", 5, rate=44_100)

    plain = audio.normalize(source, tmp_path / "plain.wav", timeout_s=60)
    cleaned = audio.normalize(source, tmp_path / "clean.wav", timeout_s=60, preprocess=True)

    plain_info, cleaned_info = audio.probe(plain), audio.probe(cleaned)
    assert cleaned_info.duration_s == pytest.approx(plain_info.duration_s, abs=0.01)
    assert (cleaned_info.sample_rate, cleaned_info.channels) == (16_000, 1)
    assert cleaned.read_bytes() != plain.read_bytes()  # the filters did run
