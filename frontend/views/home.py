"""Overview: a central drop zone, the processing queue and recent results; stats on the right."""

from html import escape

import streamlit as st
from api_client import ApiError
from common import (
    ACTIVE,
    clock,
    current_user,
    greeting,
    hours_minutes,
    list_jobs,
    open_recording,
    pill,
    relative,
    section_title,
    stat,
)
from icons import icon

from views.recording import STAGE_LABELS
from views.upload import upload_form

_POLL_SECONDS = 2


def render() -> None:
    try:
        jobs = list_jobs(st.session_state.token)
    except ApiError as exc:
        st.error(exc.message)
        return

    first_name = (current_user()["full_name"] or current_user()["username"]).split()[0]
    st.html(
        '<div class="page-head"><div class="eyebrow">Overview</div>'
        f'<div class="page-title">{greeting()}, {escape(first_name)}</div>'
        '<p class="page-sub">Drop a recording to get a transcript you can search and play '
        "line by line.</p></div>"
    )

    main, side = st.columns([2.25, 1], gap="large")
    with main:
        with st.container(key="card_upload"):
            st.html(
                '<div class="hero-upload">'
                f'<div class="hero-upload__icon">{icon("upload", 26)}</div>'
                "<h2>Upload a recording</h2>"
                "<p>Drag a file here or browse. We will prepare the audio, transcribe it and "
                "line up every sentence with its timestamp.</p></div>"
            )
            upload_form("home")
            st.html(
                '<div class="formats">MP3 · WAV · M4A · FLAC · OGG · OPUS · WEBM · AAC · WMA'
                " — up to 500 MB / 3 hours</div>"
            )

        active = [job for job in jobs if job["status"] in ACTIVE]
        if active:
            with st.container(key="card_queue"):
                st.fragment(_queue, run_every=_POLL_SECONDS)()

        finished = [job for job in jobs if job["status"] == "DONE"][:4]
        if finished:
            with st.container(key="card_recent"):
                section_title("Recently transcribed", "Open one to read and play it back.")
                for job in finished:
                    _recent_row(job)

    with side:
        _stats(jobs)
        _how_it_works()


def _queue() -> None:
    try:
        jobs = [job for job in list_jobs(st.session_state.token) if job["status"] in ACTIVE]
    except ApiError:
        return
    if not jobs:
        st.rerun(scope="app")
    section_title("Processing now", "This list updates by itself.")
    items = "".join(
        '<div class="queue-item">'
        f'<div class="queue-item__name">{escape(job["filename"])}</div>{pill(job["status"])}'
        f'<div class="queue-item__stage">{clock(job["duration_s"])} of audio · '
        f"{int(job['progress'] * 100)}% · started {relative(job['created_at'])}</div><div></div>"
        f'<div class="progress-track"><span style="width:{max(job["progress"], 0.04) * 100:.0f}%">'
        "</span></div></div>"
        for job in jobs
    )
    st.html(items)
    for job in jobs:
        st.button(
            f"Follow {job['filename']}",
            key=f"follow_{job['job_id']}",
            icon=":material/visibility:",
            type="tertiary",
            on_click=open_recording,
            args=(job["job_id"],),
        )


def _recent_row(job: dict) -> None:
    name, meta, action = st.columns([3, 2, 1], vertical_alignment="center")
    name.html(
        f'<div style="display:flex;gap:.6rem;align-items:center">{icon("file", 17)}'
        f'<b style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'
        f"{escape(job['filename'])}</b></div>"
    )
    meta.html(
        f'<span class="chip">{icon("clock", 13, color="#6B7185")}{clock(job["duration_s"])}</span> '
        f'<span class="chip">{relative(job["created_at"])}</span>'
    )
    action.button(
        "Open",
        key=f"recent_{job['job_id']}",
        on_click=open_recording,
        args=(job["job_id"],),
        width="stretch",
    )


def _stats(jobs: list[dict]) -> None:
    done = [job for job in jobs if job["status"] == "DONE"]
    failed = sum(job["status"] == "FAILED" for job in jobs)
    audio_s = sum(job["duration_s"] or 0 for job in done)
    with st.container(key="card_stats"):
        section_title("Your workspace")
        st.html(
            '<div class="stats">'
            + stat("Recordings", str(len(jobs)))
            + stat("Transcribed", hours_minutes(audio_s), "of audio")
            + stat("Ready", str(len(done)))
            + stat("Failed", str(failed))
            + "</div>"
        )


def _how_it_works() -> None:
    steps = [
        ("upload", "Upload any common audio or video file."),
        ("cpu", f"{STAGE_LABELS['normalize']}, then Whisper transcribes it in the background."),
        ("captions", "Read the transcript; click a line to hear exactly that moment."),
        ("search", "Search the text and export SRT subtitles or plain text."),
    ]
    with st.container(key="card_how"):
        section_title("How it works")
        st.html(
            "".join(
                f'<div class="tip">{icon(name, 16)}<span>{text}</span></div>'
                for name, text in steps
            )
        )
