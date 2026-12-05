"""Where job files live on disk. A shared volume locally; object storage in production.

Layout: DATA_DIR/jobs/<job_id>/original<.ext>  (the upload, kept for playback)
        DATA_DIR/jobs/<job_id>/audio.wav       (16 kHz mono, input to speech-to-text)
        DATA_DIR/jobs/<job_id>/chunks/         (pieces of long audio and their checkpoints)
"""

import shutil
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

from backend.config import get_settings

_COPY_CHUNK = 1024 * 1024


class UploadTooLargeError(Exception):
    """The upload is bigger than MAX_UPLOAD_MB."""


def job_dir(job_id: UUID) -> Path:
    return get_settings().data_dir / "jobs" / str(job_id)


def original_path(job_id: UUID, filename: str) -> Path:
    return job_dir(job_id) / f"original{Path(filename).suffix.lower()}"


def normalized_path(job_id: UUID) -> Path:
    return job_dir(job_id) / "audio.wav"


def chunks_dir(job_id: UUID) -> Path:
    return job_dir(job_id) / "chunks"


def save_upload(source: BinaryIO, destination: Path, max_bytes: int) -> int:
    """Stream an upload to disk, stopping as soon as it exceeds max_bytes. Returns its size."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with destination.open("wb") as out:
        while chunk := source.read(_COPY_CHUNK):
            written += len(chunk)
            if written > max_bytes:
                raise UploadTooLargeError
            out.write(chunk)
    return written


def delete_job_files(job_id: UUID) -> None:
    shutil.rmtree(job_dir(job_id), ignore_errors=True)
