"""Session access, navigation, formatting and cached API reads shared by the views."""

import os
from datetime import datetime
from html import escape
from typing import Any

import streamlit as st
from api_client import ApiClient
from icons import icon

APP_VERSION = "0.1.0"
ACTIVE = {"QUEUED", "PROCESSING"}

ANY_LANGUAGE = "Detect automatically"

_PILL_COLOR = {"done": "#067647", "processing": "#175CD3", "queued": "#545B73", "failed": "#B42318"}

# label, pill css modifier, material icon for buttons, svg icon for html
STATUS = {
    "QUEUED": ("Queued", "queued", ":material/schedule:", "clock"),
    "PROCESSING": ("Processing", "processing", ":material/progress_activity:", "loader"),
    "DONE": ("Ready", "done", ":material/check_circle:", "check"),
    "FAILED": ("Failed", "failed", ":material/error:", "alert"),
}


# ---------- session ----------


def api_url() -> str:
    return os.environ.get("API_URL", "http://localhost:8000")


def public_api_url() -> str:
    """API address as the browser sees it (differs from API_URL inside Docker)."""
    return os.environ.get("PUBLIC_API_URL", api_url()).rstrip("/")


def client() -> ApiClient:
    return ApiClient(api_url(), st.session_state.get("token"))


def current_user() -> dict[str, Any]:
    return st.session_state["user"]


def open_recording(job_id: str) -> None:
    st.session_state.view = job_id


def is_admin() -> bool:
    return st.session_state.get("user", {}).get("role") == "admin"


def landing_view() -> str:
    """Administrators land on the dashboard, everyone else on the upload page."""
    return "dashboard" if is_admin() else "home"


def go_home() -> None:
    st.session_state.view = "home"


def go_dashboard() -> None:
    st.session_state.view = "dashboard"


def go_logs() -> None:
    st.session_state.view = "logs"


def sign_out() -> None:
    for key in list(st.session_state):
        del st.session_state[key]
    st.cache_data.clear()


# ---------- cached reads (keyed by token, so users never share entries) ----------


@st.cache_data(ttl=3, show_spinner=False)
def list_jobs(token: str) -> list[dict[str, Any]]:
    return client().list_jobs()


@st.cache_data(ttl=5, show_spinner=False)
def admin_overview(token: str) -> dict[str, Any]:
    return client().admin_overview()


@st.cache_data(ttl=300, show_spinner=False)
def capabilities(token: str) -> dict[str, Any]:
    """What the speech model accepts. The upload form is built from this, not hardcoded."""
    return client().capabilities()


@st.cache_data(ttl=3, show_spinner=False)
def admin_logs(token: str, level: str, service: str, job_id: str, q: str, limit: int) -> dict:
    return client().admin_logs(level=level, service=service, job_id=job_id, q=q, limit=limit)


@st.cache_data(ttl=600, max_entries=32, show_spinner=False)
def get_result(job_id: str, token: str) -> dict[str, Any]:
    return client().get_result(job_id)


@st.cache_data(ttl=600, max_entries=32, show_spinner=False)
def get_srt(job_id: str, token: str) -> str:
    return client().get_srt(job_id)


@st.cache_data(ttl=1800, max_entries=32, show_spinner=False)
def get_audio_url(job_id: str, token: str) -> str:
    """Signed links last an hour; cache for half that so a cached link never expires."""
    return public_api_url() + client().get_audio_link(job_id)


@st.cache_data(ttl=15, show_spinner=False)
def api_healthy() -> bool:
    return client().is_healthy()


# ---------- formatting ----------


def clock(seconds: float | None) -> str:
    """87.9 -> '01:27', 3725 -> '1:02:05'."""
    if seconds is None:
        return "–"
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def short_duration(seconds: float | None) -> str:
    """42.4 -> '42 s', 95 -> '1 min 35 s'."""
    if seconds is None:
        return "–"
    minutes, secs = divmod(round(seconds), 60)
    return f"{minutes} min {secs} s" if minutes else f"{secs} s"


def hours_minutes(seconds: float) -> str:
    minutes = round(seconds / 60)
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def when(iso: str | None, fmt: str = "%d %b %Y, %H:%M") -> str:
    return datetime.fromisoformat(iso).astimezone().strftime(fmt) if iso else "–"


def relative(iso: str) -> str:
    delta = datetime.now().astimezone() - datetime.fromisoformat(iso).astimezone()
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    return when(iso, "%d %b")


def file_size(size: int) -> str:
    return f"{size / 1024 / 1024:.1f} MB" if size >= 1024 * 1024 else f"{size / 1024:.0f} KB"


def language_name(code: str | None) -> str:
    """Display name for a language code, taken from the backend's own list."""
    if not code:
        return "–"
    try:
        names = {
            lang["code"]: lang["name"] for lang in capabilities(st.session_state.token)["languages"]
        }
    except Exception:  # a failed lookup must never break a page; fall back to the code
        names = {}
    return names.get(code, code.upper())


def greeting() -> str:
    hour = datetime.now().hour
    return "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"


# ---------- small html pieces ----------


def pill(status: str) -> str:
    label, modifier, _, svg = STATUS.get(status, (status.title(), "queued", "", "clock"))
    spin = "spin" if status == "PROCESSING" else ""
    mark = icon(svg, 13, 2.4, spin, _PILL_COLOR[modifier])
    return f'<span class="pill pill--{modifier}">{mark}{label}</span>'


def stat(label: str, value: str, hint: str = "", chip: str | None = None) -> str:
    """A metric tile. `chip` adds a small tag next to the label, e.g. CPU or GPU."""
    hint_html = f'<div class="stat__hint">{escape(hint)}</div>' if hint else ""
    chip_html = f'<span class="stat__chip">{escape(chip)}</span>' if chip else ""
    return (
        f'<div class="stat"><div class="stat__label">{escape(label)}{chip_html}</div>'
        f'<div class="stat__value">{escape(value)}</div>{hint_html}</div>'
    )


def section_title(title: str, subtitle: str = "") -> None:
    sub = f'<p class="section__sub">{escape(subtitle)}</p>' if subtitle else ""
    st.html(f'<div class="section"><h3 class="section__title">{escape(title)}</h3>{sub}</div>')
