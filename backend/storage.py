"""Where job files live on disk. A shared volume locally; object storage in production.

Layout: DATA_DIR/jobs/<job_id>/original<.ext>  (the upload, kept for playback)
        DATA_DIR/jobs/<job_id>/audio.wav       (16 kHz mono, input to speech-to-text)
        DATA_DIR/jobs/<job_id>/chunks/         (pieces of long audio and their checkpoints)
"""

import argparse
import os
import shutil
import sys
import tempfile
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


def ensure_writable_dir(path: Path) -> None:
    """Create path if missing and verify actual write/delete access (no silent errors)."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path, prefix=".write-check-", delete=True):
            pass
    except OSError as exc:
        uid = os.getuid() if hasattr(os, "getuid") else "current user"
        raise PermissionError(
            f"Storage directory '{path}' is not writable by uid {uid}: {exc}. "
            "Ensure DATA_DIR and HF_HOME exist with write access (for Docker, run "
            "`sudo chown -R 1000:1000 ./data ./models` and avoid read-only or /mnt/c mounts)."
        ) from exc


def check_storage_dirs(*, include_hf_home: bool = False) -> None:
    """Verify configured storage directories are writable before serving traffic."""
    settings = get_settings()
    ensure_writable_dir(settings.data_dir)
    jobs_dir = settings.data_dir / "jobs"
    if jobs_dir.exists():
        ensure_writable_dir(jobs_dir)
    if include_hf_home and settings.hf_home is not None:
        ensure_writable_dir(settings.hf_home)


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


def _init_and_verify(as_user: str | None) -> int:
    """Prepare storage dirs, drop privileges if requested, and verify write access."""
    import pwd

    settings = get_settings()
    targets = [settings.data_dir, settings.data_dir / "jobs"]
    if settings.hf_home is not None:
        targets.append(settings.hf_home)

    pw = pwd.getpwnam(as_user) if as_user else None
    for path in targets:
        try:
            path.mkdir(parents=True, exist_ok=True)
            if pw is not None and os.geteuid() == 0:
                os.chown(path, pw.pw_uid, pw.pw_gid)
        except OSError as exc:
            print(f"WARN: could not prepare {path}: {exc}", file=sys.stderr)

    if pw is not None and os.geteuid() == 0:
        os.setgroups([])
        os.setgid(pw.pw_gid)
        os.setuid(pw.pw_uid)

    try:
        check_storage_dirs(include_hf_home=True)
    except PermissionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialize and verify storage directories.")
    parser.add_argument("--as-user", default=None, help="Drop privileges to this user to verify.")
    args = parser.parse_args()
    raise SystemExit(_init_and_verify(args.as_user))
