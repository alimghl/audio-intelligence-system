"""Left navigation: brand, new upload, the recordings list and the signed-in user."""

from html import escape

import streamlit as st
from api_client import ApiError
from common import (
    ACTIVE,
    STATUS,
    clock,
    current_user,
    go_dashboard,
    go_home,
    go_logs,
    is_admin,
    landing_view,
    list_jobs,
    open_recording,
    relative,
    sign_out,
)
from icons import icon
from styles import COLLAPSED_CSS

from views.upload import upload_dialog

_POLL_SECONDS = 3

# Streamlit only sends a text box's value on Enter or blur; filter the list while typing instead.
_LIVE_SEARCH = """<script>(() => {
  const doc = window.parent.document;
  const input = doc.querySelector('.st-key-nav_search input');
  if (!input) return;
  const apply = () => {
    const q = input.value.trim().toLowerCase();
    doc.querySelectorAll('.st-key-sidebar_recordings [class*="st-key-nav-"],'
      + ' .st-key-sidebar_recordings [class*="st-key-navon-"]').forEach((el) => {
      el.style.display = !q || el.innerText.toLowerCase().includes(q) ? '' : 'none';
    });
  };
  if (!input.dataset.liveSearch) {
    input.dataset.liveSearch = '1';
    input.addEventListener('input', apply);
  }
  apply();
})();</script>"""


def _run_script(html: str) -> None:
    """Run a snippet against the page. The iframe is same-origin, so it can reach the app DOM."""
    st.iframe(html, height=1)


def _nav_link(label: str, view: str, material_icon: str, current: str, callback) -> None:
    st.button(
        label,
        key=f"{'navon' if current == view else 'nav'}-link-{view}",
        icon=material_icon,
        type="tertiary",
        on_click=callback,
        width="stretch",
        help=label,
    )


def _toggle_nav() -> None:
    st.session_state.nav_collapsed = not st.session_state.get("nav_collapsed", False)


def render() -> None:
    collapsed = st.session_state.get("nav_collapsed", False)
    if collapsed:
        st.html(COLLAPSED_CSS)
    with st.sidebar:
        with st.container(key="sidebar_header"):
            brand = (
                '<div class="brand"><div class="brand__mark">'
                f"{icon('waves', 19, color='#FFFFFF')}</div>"
            )
            toggle_icon = f":material/left_panel_{'open' if collapsed else 'close'}:"
            toggle_help = "Expand sidebar" if collapsed else "Collapse sidebar"
            if collapsed:
                st.html(brand + "</div>")
                st.button(
                    "Expand sidebar",
                    key="nav_toggle",
                    icon=toggle_icon,
                    type="tertiary",
                    help=toggle_help,
                    on_click=_toggle_nav,
                    width="stretch",
                )
            else:
                title, toggle = st.columns([6, 1], vertical_alignment="center", gap="small")
                title.html(
                    brand + '<div><div class="brand__name">Audio Intelligence</div>'
                    '<div class="brand__tag">Transcripts you can listen to</div></div></div>'
                )
                toggle.button(
                    "Collapse sidebar",
                    key="nav_toggle",
                    icon=toggle_icon,
                    type="tertiary",
                    help=toggle_help,
                    on_click=_toggle_nav,
                )
            if st.button(
                "New transcription",
                key="new_upload",
                icon=":material/add:",
                width="stretch",
                help="New transcription",
            ):
                upload_dialog()
            current = st.session_state.get("view") or landing_view()
            if is_admin():
                _nav_link("Dashboard", "dashboard", ":material/monitoring:", current, go_dashboard)
                _nav_link("Logs", "logs", ":material/receipt_long:", current, go_logs)
            _nav_link("Overview", "home", ":material/space_dashboard:", current, go_home)

        with st.container(key="sidebar_recordings"):
            try:
                jobs = list_jobs(st.session_state.token)
            except ApiError as exc:
                st.error(exc.message)
                jobs = []
            polling = any(job["status"] in ACTIVE for job in jobs)
            st.fragment(_recordings, run_every=_POLL_SECONDS if polling else None)(
                polling, collapsed
            )
        with st.container(key="sidebar_account"):
            _user_card(collapsed)
    _reveal_selected()


def _recordings(polling: bool, collapsed: bool) -> None:
    try:
        jobs = list_jobs(st.session_state.token)
    except ApiError:
        return

    if not collapsed:
        query = st.text_input(
            "Search recordings",
            key="nav_search",
            placeholder="Search recordings",
            label_visibility="collapsed",
            icon=":material/search:",
        )
        if query:
            jobs = [
                job
                for job in jobs
                if query.lower() in f"{job['filename']} {job['owner'] or ''}".lower()
            ]
        st.html(f'<div class="nav-label">Recordings · {len(jobs)}</div>')
        _run_script(_LIVE_SEARCH)
        if not jobs:
            st.html('<div class="empty-nav">Nothing here yet. Upload a recording to begin.</div>')

    current = st.session_state.get("view")
    for job in jobs:
        selected = job["job_id"] == current
        _, _, material_icon, _ = STATUS[job["status"]]
        key = f"{'navon' if selected else 'nav'}-{job['job_id']}"
        label = job["filename"]
        if is_admin() and job["owner"]:
            label = f"{label} · @{job['owner']}"
        if job["status"] in ACTIVE:
            label = f"{label} · {int(job['progress'] * 100)}%"
        if st.button(
            label,
            key=key,
            icon=material_icon,
            type="tertiary",
            width="stretch",
            help=f"{job['filename']} · {clock(job['duration_s'])} · {relative(job['created_at'])}",
        ):
            open_recording(job["job_id"])
            st.rerun(scope="app")

    if polling and not any(job["status"] in ACTIVE for job in jobs):
        st.rerun(scope="app")  # everything finished: refresh the page once, then stop polling


def _reveal_selected() -> None:
    """Scroll the selected recording into view in the sidebar list (once per selection)."""
    view = st.session_state.get("view", "home")
    if view in ("home", "dashboard", "logs") or st.session_state.get("_revealed") == view:
        return
    st.session_state["_revealed"] = view
    _run_script(
        "<script>setTimeout(()=>{const el=window.parent.document.querySelector("
        "'[class*=\"st-key-navon-\"]');if(el)el.scrollIntoView({block:'nearest'});},250);"
        "</script>"
    )


def _user_card(collapsed: bool) -> None:
    """Avatar, name and sign-out in one card."""
    user = current_user()
    name = user["full_name"] or user["username"]
    initials = "".join(part[0] for part in name.split()[:2]).upper()
    avatar = f'<div class="avatar">{escape(initials)}</div>'
    sign_out_button = {
        "label": "Sign out",
        "key": "sign_out",
        "icon": ":material/logout:",
        "type": "tertiary",
        "on_click": sign_out,
        "help": "Sign out",
    }
    with st.container(key="user_card"):
        if collapsed:
            st.html(avatar)
            st.button(**sign_out_button, width="stretch")
            return
        who, action = st.columns([5, 1], vertical_alignment="center", gap="small")
        who.html(
            f'<div class="user-card">{avatar}<div>'
            f'<div class="user-card__name">{escape(name)}</div>'
            f'<div class="user-card__role">{escape(user["role"])} · '
            f"@{escape(user['username'])}</div>"
            "</div></div>"
        )
        action.button(**sign_out_button)
