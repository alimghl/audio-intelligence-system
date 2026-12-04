"""Administrator log viewer: application logs from the API and the worker, with filters."""

from html import escape

import streamlit as st
from api_client import ApiError
from common import admin_logs, when

_LEVELS = ["info", "warning", "error"]
_SERVICES = {"All services": "", "API": "api", "Worker": "worker"}
_LIMITS = [100, 250, 500]

# Fields worth showing inline next to the event name, in this order.
_INLINE = ("path", "status", "reason", "flags", "stage", "took_s", "audio_s", "error")


def render() -> None:
    head, refresh = st.columns([6, 1], vertical_alignment="bottom")
    head.html(
        '<div class="page-head"><div class="eyebrow">Administration</div>'
        '<div class="page-title">Logs</div>'
        '<p class="page-sub">What the API and the worker have been doing. '
        "Routine status polling is left out.</p></div>"
    )
    if refresh.button("Refresh", icon=":material/refresh:", key="logs_refresh", width="stretch"):
        admin_logs.clear()
        st.rerun()

    with st.container(key="card_logs"):
        level_col, service_col, limit_col, search_col = st.columns([1, 1, 1, 2], gap="small")
        level = level_col.selectbox(
            "Minimum level", _LEVELS, key="log_level", help="Show this level and anything worse"
        )
        service = service_col.selectbox("Service", list(_SERVICES), key="log_service")
        limit = limit_col.selectbox("Show", _LIMITS, key="log_limit")
        search = search_col.text_input(
            "Search",
            key="log_search",
            placeholder="Event name, request ID or job ID",
            help="Paste a job ID (36 characters) to follow one recording; otherwise text is "
            "matched against the event name.",
        ).strip()

        job_id = search if len(search) == 36 and search.count("-") == 4 else ""
        text = "" if job_id else search
        try:
            page = admin_logs(
                st.session_state.token, level, _SERVICES[service], job_id, text, limit
            )
        except ApiError as exc:
            st.error(exc.message)
            return

        items = page["items"]
        if not items:
            st.html('<div class="empty-nav">No log lines match these filters.</div>')
            return
        st.html("".join(_row(item) for item in items))
        if page["next_before_id"]:
            st.caption(f"Showing the latest {len(items)} lines. Narrow the filters to see more.")


def _row(item: dict) -> str:
    inline = " ".join(
        f"{key}={escape(str(item['data'][key]))}" for key in _INLINE if key in item["data"]
    )
    refs = []
    if item.get("job_id"):
        refs.append(f"job={escape(item['job_id'][:8])}")
    if item.get("request_id"):
        refs.append(f"req={escape(item['request_id'][:8])}")
    detail = " ".join([*refs, inline]).strip()
    level = escape(item["level"])
    return (
        '<div class="logrow">'
        f'<span class="ts">{escape(when(item["ts"], "%d %b %H:%M:%S"))}</span>'
        f'<span class="lvl lvl--{level}">{level}</span>'
        f'<span class="svc">{escape(item["service"])}</span>'
        f'<span class="evt"><b>{escape(item["event"])}</b>'
        f'<div class="kv-inline">{detail}</div></span></div>'
    )
