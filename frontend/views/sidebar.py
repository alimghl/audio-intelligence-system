"""Left navigation: brand, new upload, the recordings list and the signed-in user."""

from html import escape

import streamlit as st
from api_client import ApiError
from common import (
    ACTIVE,
    STATUS,
    clock,
    current_user,
    go_home,
    list_jobs,
    open_recording,
    relative,
    sign_out,
)
from icons import icon

from views.upload import upload_dialog

_POLL_SECONDS = 3


def render() -> None:
    with st.sidebar:
        st.html(
            '<div class="brand"><div class="brand__mark">'
            f"{icon('waves', 19, color='#FFFFFF')}</div><div>"
            '<div class="brand__name">Audio Intelligence</div>'
            '<div class="brand__tag">Transcripts you can listen to</div></div></div>'
        )
        if st.button("New transcription", key="new_upload", icon=":material/add:", width="stretch"):
            upload_dialog()
        st.button(
            "Overview",
            key="home_link",
            icon=":material/space_dashboard:",
            type="tertiary",
            on_click=go_home,
            width="stretch",
        )

        try:
            jobs = list_jobs(st.session_state.token)
        except ApiError as exc:
            st.error(exc.message)
            jobs = []
        polling = any(job["status"] in ACTIVE for job in jobs)
        st.fragment(_recordings, run_every=_POLL_SECONDS if polling else None)(polling)
        _user_card()


def _recordings(polling: bool) -> None:
    try:
        jobs = list_jobs(st.session_state.token)
    except ApiError:
        return

    query = st.text_input(
        "Search recordings",
        key="nav_search",
        placeholder="Search recordings",
        label_visibility="collapsed",
        icon=":material/search:",
    )
    if query:
        jobs = [job for job in jobs if query.lower() in job["filename"].lower()]

    st.html(f'<div class="nav-label">Recordings · {len(jobs)}</div>')
    if not jobs:
        st.html('<div class="empty-nav">Nothing here yet. Upload a recording to begin.</div>')

    current = st.session_state.get("view")
    for job in jobs:
        selected = job["job_id"] == current
        _, _, material_icon, _ = STATUS[job["status"]]
        key = f"{'navon' if selected else 'nav'}-{job['job_id']}"
        if st.button(
            job["filename"], key=key, icon=material_icon, type="tertiary", width="stretch"
        ):
            open_recording(job["job_id"])
            st.rerun(scope="app")
        detail = f"{clock(job['duration_s'])} · {relative(job['created_at'])}"
        if job["status"] in ACTIVE:
            detail = f"{int(job['progress'] * 100)}% · {detail}"
        st.html(f'<div class="nav-meta">{escape(detail)}</div>')

    if polling and not any(job["status"] in ACTIVE for job in jobs):
        st.rerun(scope="app")  # everything finished: refresh the page once, then stop polling


def _user_card() -> None:
    user = current_user()
    name = user["full_name"] or user["username"]
    initials = "".join(part[0] for part in name.split()[:2]).upper()
    st.html(
        f'<div class="user-card"><div class="avatar">{escape(initials)}</div><div>'
        f'<div class="user-card__name">{escape(name)}</div>'
        f'<div class="user-card__role">{escape(user["role"])} · @{escape(user["username"])}</div>'
        "</div></div>"
    )
    st.button(
        "Sign out", key="sign_out", icon=":material/logout:", type="tertiary", on_click=sign_out
    )
