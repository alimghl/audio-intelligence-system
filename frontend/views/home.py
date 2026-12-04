"""Overview: upload, active work, and concise recently transcribed recordings."""

from html import escape

import streamlit as st
from api_client import ApiError
from common import (
    ACTIVE,
    clock,
    current_user,
    greeting,
    is_admin,
    list_jobs,
    open_recording,
    pill,
    relative,
    section_title,
)
from icons import icon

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

    admin = is_admin()
    recent = jobs[:6] if admin else [job for job in jobs if job["status"] == "DONE"][:4]
    if recent:
        with st.container(key="card_recent"):
            if admin:
                section_title("Recent uploads", "The latest recordings from all users.")
            else:
                section_title(
                    "Recently transcribed", "Select a recording in the left panel to open it."
                )
            for job in recent:
                _recent_row(job, admin)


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


def _recent_row(job: dict, admin: bool = False) -> None:
    """One hoverable row: name on the left, duration/age chips and an Open action on the right."""
    with st.container(key=f"recent-{job['job_id']}"):
        name, meta, action = st.columns([4, 3.4, 1], vertical_alignment="center", gap="small")
        name.button(
            job["filename"],
            key=f"recent_open_{job['job_id']}",
            icon=":material/description:",
            type="tertiary",
            width="stretch",
            on_click=open_recording,
            args=(job["job_id"],),
        )
        who = f'<span class="chip">@{escape(job["owner"] or "deleted")}</span>' if admin else ""
        state = pill(job["status"]) if admin else ""
        meta.html(
            f'<div class="recent-meta">{who}{state}'
            f'<span class="chip">{clock(job["duration_s"])}</span>'
            f'<span class="chip">{relative(job["created_at"])}</span></div>'
        )
        action.button(
            "Open",
            key=f"recent_go_{job['job_id']}",
            type="secondary",
            width="stretch",
            on_click=open_recording,
            args=(job["job_id"],),
        )
