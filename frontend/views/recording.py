"""One recording: live processing view, then the interactive transcript and its details."""

import json
from html import escape

import streamlit as st
import transcript_player
from api_client import ApiError
from common import (
    ACTIVE,
    capabilities,
    client,
    clock,
    file_size,
    get_audio_url,
    get_result,
    get_srt,
    go_home,
    language_name,
    pill,
    relative,
    section_title,
    stat,
    when,
)
from icons import icon

from views.upload import upload_dialog

_POLL_SECONDS = 2
_CHIP = "#6B7185"
_DEFAULT_CHUNK_THRESHOLD_S = 660

# key, title, what happens
_STAGES = [
    ("upload", "Uploaded", "Audio file received and validated"),
    ("normalize", "Preparing audio", "Cleaning up audio levels and format"),
    ("split", "Splitting long audio", "Splitting into pieces at pauses if the recording is long"),
    ("transcribe", "Transcribing", "Turning speech into timestamped lines"),
    ("postprocess", "Cleaning transcript", "Tidying formatting and fixing timing overlaps"),
    ("save", "Saving transcript", "Storing every line with its start and end time"),
]
STAGE_LABELS = {key: title for key, title, _ in _STAGES}


def render(job_id: str) -> None:
    try:
        job = client().get_job(job_id)
    except ApiError as exc:
        st.error(exc.message)
        st.button("Back to overview", on_click=go_home)
        return

    _header(job)
    main, side = st.columns([2.4, 1], gap="large")
    with main:
        if job["status"] in ACTIVE:
            with st.container(key="card_processing"):
                st.fragment(_processing, run_every=_POLL_SECONDS)(job_id)
        elif job["status"] == "FAILED":
            _failed(job)
        else:
            _transcript(job)
    with side:
        _details(job)


def _header(job: dict) -> None:
    chips = [
        (icon("clock", 13, color=_CHIP), clock(job["duration_s"])),
        (icon("globe", 13, color=_CHIP), language_name(job["language"])),
        (icon("file", 13, color=_CHIP), file_size(job["size_bytes"])),
        (icon("upload", 13, color=_CHIP), f"Uploaded {relative(job['created_at'])}"),
    ]
    owner = job.get("owner")
    st.html(
        f'<div class="crumbs">Recordings / {escape(job["filename"])}</div>'
        '<div style="display:flex;align-items:center;gap:.8rem;flex-wrap:wrap">'
        f'<div class="page-title" style="margin:0">{escape(job["filename"])}</div>'
        f"{pill(job['status'])}</div>"
        '<div class="meta-row">'
        + "".join(f'<span class="chip">{svg}{escape(text)}</span>' for svg, text in chips)
        + (f'<span class="chip">@{escape(owner)}</span>' if owner else "")
        + "</div>"
    )
    st.write("")


# ---------- processing ----------


def _processing(job_id: str) -> None:
    try:
        job = client().get_job(job_id)
    except ApiError as exc:
        st.error(exc.message)
        return
    if job["status"] not in ACTIVE:
        st.cache_data.clear()
        st.rerun(scope="app")

    section_title(
        "Processing your recording",
        "You can leave this page; the work continues in the background.",
    )
    st.html(
        f'<div class="progress-track"><span style="width:{max(job["progress"], 0.04) * 100:.0f}%">'
        f"</span></div>{_stepper(job)}"
    )
    if job["stage"] == "waiting to retry" and job["error"]:
        st.warning(f"Hit a temporary problem and will retry shortly: {job['error']}")


def _chunk_threshold_s() -> int:
    token = st.session_state.get("token")
    if not token:
        return _DEFAULT_CHUNK_THRESHOLD_S
    try:
        return int(capabilities(token).get("chunk_threshold_s", _DEFAULT_CHUNK_THRESHOLD_S))
    except ApiError:
        return _DEFAULT_CHUNK_THRESHOLD_S


def _stepper(job: dict) -> str:
    timings = job["stage_timings"] or {}
    # Long audio reports its piece as "transcribe:3/12".
    current, _, part = (job["stage"] or "").partition(":")
    show_split = (
        current == "split"
        or "split" in timings
        or (job.get("duration_s") or 0) > _chunk_threshold_s()
    )
    items = []
    for key, title, description in _STAGES:
        if key == "split" and not show_split:
            continue
        if key == "upload" or key in timings:
            state, mark = "done", icon("check", 15, 3, color="#FFFFFF")
        elif key == current:
            if part:
                done, _, total = part.partition("/")
                description = f"Piece {done} of {total}. {description}"
            failed = job["status"] == "FAILED"
            state, mark = (
                ("failed", icon("alert", 15, color="#F04438"))
                if failed
                else ("active", icon("loader", 15, 2.4, "spin"))
            )
        else:
            state, mark = "pending", ""
        if key == "normalize" and job["status"] == "QUEUED" and not job["stage"]:
            state, mark, description = "active", icon("clock", 15), "Waiting for a free worker"
        took = f"{timings[key]:.1f} s" if key in timings else ""
        items.append(
            f'<li class="step step--{state}"><div class="step__dot">{mark}</div>'
            f'<div><div class="step__title">{title}</div>'
            f'<div class="step__desc">{description}</div></div>'
            f'<div class="step__time">{took}</div></li>'
        )
    return f'<ol class="stepper">{"".join(items)}</ol>'


def _failed(job: dict) -> None:
    with st.container(key="card_failed"):
        section_title("This recording could not be transcribed")
        st.html(_stepper(job))
        st.error(job["error"] or "Unknown error", icon=":material/error:")
        st.caption(
            "Files that cannot be decoded fail straight away. Temporary problems are retried "
            "automatically before a job is marked as failed."
        )
        if st.button("Upload a new file", icon=":material/upload:", type="primary"):
            upload_dialog()


# ---------- transcript ----------


def _transcript(job: dict) -> None:
    token = st.session_state.token
    try:
        result = get_result(job["job_id"], token)
        audio_url = get_audio_url(job["job_id"], token)
    except ApiError as exc:
        st.error(exc.message)
        return
    _quality_notice(result.get("quality"))
    transcript_player.render(result["segments"], audio_url, result["duration"], height=660)


def _quality_notice(quality: dict | None) -> None:
    """Explain why a finished transcript should be double-checked, in plain words."""
    flags = (quality or {}).get("flags") or []
    if not flags:
        return
    worst = "error" if any(flag["severity"] == "error" for flag in flags) else "warning"
    items = "".join(f"<li>{escape(flag['message'])}</li>" for flag in flags)
    st.html(
        f'<div class="notice notice--{worst}"><div class="notice__title">'
        f"{icon('alert', 15, color='currentColor')}This transcript needs a closer look</div>"
        f"<ul>{items}</ul></div>"
    )


# ---------- right panel ----------


def _details(job: dict) -> None:
    token = st.session_state.token
    result = get_result(job["job_id"], token) if job["status"] == "DONE" else None

    if result:
        segments = result["segments"]
        words = sum(len(seg["text"].split()) for seg in segments)
        minutes = max(result["duration"] / 60, 1 / 60)
        flagged = sum(
            1
            for seg in segments
            if (c := transcript_player.confidence(seg.get("avg_logprob"))) is not None
            and c < transcript_player.LOW_CONFIDENCE
        )
        with st.expander("Transcript overview", expanded=True):
            section_title("Summary")
            st.html(
                '<div class="stats">'
                + stat("Lines", str(len(segments)))
                + stat("Words", f"{words:,}")
                + stat("Pace", f"{words / minutes:.0f}", "words / min")
                + stat("To review", str(flagged), "low-confidence lines")
                + "</div>"
            )

        with st.expander("Export", expanded=False):
            section_title("Export")
            stem = job["filename"].rsplit(".", 1)[0]
            st.download_button(
                "Subtitles (.srt)",
                data=get_srt(job["job_id"], token),
                file_name=f"{stem}.srt",
                mime="application/x-subrip",
                icon=":material/subtitles:",
                width="stretch",
            )
            st.download_button(
                "Plain text (.txt)",
                data="\n".join(f"[{clock(seg['start'])}] {seg['text']}" for seg in segments),
                file_name=f"{stem}.txt",
                mime="text/plain",
                icon=":material/description:",
                width="stretch",
            )
            st.download_button(
                "Full data (.json)",
                data=json.dumps(result, indent=2, ensure_ascii=False),
                file_name=f"{stem}.json",
                mime="application/json",
                icon=":material/data_object:",
                width="stretch",
            )

    timings = job["stage_timings"] or {}
    if timings and st.session_state["user"].get("role") == "admin":
        with st.expander("System diagnostics", expanded=False):
            total = sum(timings.values())
            section_title("Processing time", f"{total:.1f} s total")
            longest = max(timings.values()) or 1
            st.html(
                '<div class="timing">'
                + "".join(
                    f'<div class="timing__row"><span>{STAGE_LABELS.get(key, key)}</span>'
                    '<div class="timing__bar">'
                    f'<span style="width:{max(secs / longest, 0.02) * 100:.0f}%"></span></div>'
                    f'<span class="timing__val">{secs:.1f} s</span></div>'
                    for key, secs in timings.items()
                )
                + "</div>"
            )

    engine = (result or {}).get("engine") or {}
    rows = [
        ("Status", pill(job["status"])),
        ("Uploaded", escape(when(job["created_at"]))),
        ("Finished", escape(when(job["finished_at"]))),
        ("Attempts", str(job["attempts"])),
    ]
    if engine:
        rows.append(("Model", f"Whisper {escape(engine['model'])}"))
        rows.append(
            ("Runs on", f"{escape(engine['device']).upper()} · {escape(engine['compute_type'])}")
        )
    rows.append(("Job ID", f'<span class="mono">{escape(job["job_id"][:8])}…</span>'))
    with st.expander("File details", expanded=False):
        section_title("Details")
        st.html('<dl class="kv">' + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows) + "</dl>")
