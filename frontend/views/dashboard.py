"""Administrator dashboard: usage metrics, per-user breakdown and everyone's recordings."""

from datetime import date
from html import escape

import streamlit as st
from api_client import ApiError
from common import (
    admin_overview,
    clock,
    file_size,
    hours_minutes,
    language_name,
    list_jobs,
    open_recording,
    pill,
    relative,
    section_title,
    short_duration,
    stat,
)

_DEVICE_LABELS = {"cpu": "CPU", "cuda": "GPU", "api": "API"}
FLAG_LABELS = {
    "empty_transcript": "No speech recognised",
    "too_few_words": "Too few words",
    "mostly_silence": "Mostly silence",
    "language_mismatch": "Wrong language chosen",
    "language_uncertain": "Language uncertain",
    "low_confidence": "Low confidence",
    "repetitive_output": "Repetitive output",
}
_STATUS_FILTER = {"All statuses": None, "Ready": "DONE", "Processing": "PROCESSING",
                  "Queued": "QUEUED", "Failed": "FAILED", "Needs review": "REVIEW"}  # fmt: skip
_ROW_LIMIT = 25
_ROW_WIDTHS = [3.2, 2.2, 1.5, 1, 1.4]


def render() -> None:
    token = st.session_state.token
    try:
        data = admin_overview(token)
        jobs = list_jobs(token)
    except ApiError as exc:
        st.error(exc.message)
        return

    head, refresh = st.columns([6, 1], vertical_alignment="bottom")
    head.html(
        '<div class="page-head"><div class="eyebrow">Administration</div>'
        '<div class="page-title">Dashboard</div>'
        '<p class="page-sub">Usage, performance and every recording across all users.</p></div>'
    )
    if refresh.button("Refresh", icon=":material/refresh:", key="dash_refresh", width="stretch"):
        admin_overview.clear()
        list_jobs.clear()
        st.rerun()

    _metrics(data)
    _health(data)
    left, right = st.columns([2, 1], gap="medium")
    with left, st.container(key="card_dash_trend"):
        section_title("Uploads per day", "Last 14 days")
        st.bar_chart(
            {
                "Day": [date.fromisoformat(d["date"]) for d in data["daily"]],
                "Recordings": [d["jobs"] for d in data["daily"]],
            },
            x="Day",
            y="Recordings",
            color="#0F766E",
            height=230,
        )
    with right, st.container(key="card_dash_lang"):
        section_title("Languages", "Detected in finished transcripts")
        if data["languages"]:
            st.bar_chart(
                {
                    "Language": [language_name(code) for code in data["languages"]],
                    "Recordings": list(data["languages"].values()),
                },
                x="Language",
                y="Recordings",
                color="#0F766E",
                horizontal=True,
                height=230,
            )
        else:
            st.html('<div class="empty-nav">No finished transcripts yet.</div>')

    with st.container(key="card_dash_users"):
        section_title("Users", "Who is using the system and how much")
        st.html(_users_table(data["per_user"]))

    with st.container(key="card_dash_jobs"):
        section_title("All recordings", "Every upload, with who uploaded it and where it stands")
        _recordings(jobs)


def _metrics(data: dict) -> None:
    finished = data["done"] + data["failed"]
    success = f"{data['done'] / finished * 100:.0f}%" if finished else "–"
    cards = [
        stat("Users", str(data["users"])),
        stat("Recordings", str(data["jobs"]), f"{data['active']} in progress"),
        stat("Audio transcribed", hours_minutes(data["audio_s"])),
        stat("Success rate", success, f"{data['failed']} failed"),
        stat("Avg processing", short_duration(data["avg_processing_s"]), "per recording"),
        stat("Storage used", file_size(data["storage_bytes"]), "original uploads"),
    ]
    st.html('<div class="stats stats--6">' + "".join(cards) + "</div>")


def _health(data: dict) -> None:
    """Second row: signals that something needs attention."""
    speed = f"{data['realtime_factor']}×" if data["realtime_factor"] else "–"
    device = _DEVICE_LABELS.get(data.get("speed_device") or "")
    cards = [
        stat("Flagged transcripts", str(data["flagged"]), "worth a second look"),
        stat("Retried jobs", str(data["retried"]), "needed more than one attempt"),
        stat("Speed", speed, "audio time per processing time", chip=device),
        stat("Slowest 5%", short_duration(data["p95_processing_s"]), "95th percentile"),
        stat("Errors, 24 h", str(data["log_errors_24h"]), "see the Logs page"),
    ]
    st.html('<div class="stats stats--5">' + "".join(cards) + "</div>")
    if data["flag_counts"]:
        with st.container(key="card_dash_flags"):
            section_title("Quality flags", "Why finished transcripts were flagged")
            st.html(
                "".join(
                    f'<span class="chip"><span class="flagdot"></span>'
                    f"{escape(FLAG_LABELS.get(code, code))} · {count}</span> "
                    for code, count in data["flag_counts"].items()
                )
            )


def _users_table(rows: list[dict]) -> str:
    body = "".join(
        "<tr>"
        f'<td><div class="who"><div class="avatar avatar--sm">{escape(_initials(row))}</div>'
        f"<div><b>{escape(row['full_name'] or row['username'])}</b>"
        f"<span>@{escape(row['username'])}</span></div></div></td>"
        f"<td>{escape(row['role'].title())}</td>"
        f'<td class="num">{row["jobs"]}</td>'
        f'<td class="num">{row["done"]}</td>'
        f'<td class="num{" bad" if row["failed"] else ""}">{row["failed"]}</td>'
        f'<td class="num">{hours_minutes(row["audio_s"])}</td>'
        f'<td class="num">{file_size(row["storage_bytes"])}</td>'
        f"<td>{relative(row['last_upload_at']) if row['last_upload_at'] else '–'}</td></tr>"
        for row in rows
    )
    heads = ["User", "Role", "Recordings", "Ready", "Failed", "Audio", "Storage", "Last upload"]
    numeric = {"Recordings", "Ready", "Failed", "Audio", "Storage"}
    header = "".join(f'<th class="{"num" if h in numeric else ""}">{h}</th>' for h in heads)
    return f'<table class="dtable"><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>'


def _initials(row: dict) -> str:
    return "".join(part[0] for part in (row["full_name"] or row["username"]).split()[:2]).upper()


def _recordings(jobs: list[dict]) -> None:
    owners = sorted({job["owner"] for job in jobs if job["owner"]})
    who, state, _ = st.columns([1.4, 1.4, 4], gap="small")
    chosen_user = who.selectbox(
        "User", ["All users", *owners], key="dash_user", label_visibility="collapsed"
    )
    chosen_state = state.selectbox(
        "Status", list(_STATUS_FILTER), key="dash_status", label_visibility="collapsed"
    )
    wanted = _STATUS_FILTER[chosen_state]
    rows = [
        job
        for job in jobs
        if (chosen_user == "All users" or job["owner"] == chosen_user)
        and (
            wanted is None
            or (job.get("needs_review") if wanted == "REVIEW" else job["status"] == wanted)
        )
    ]
    if not rows:
        st.html('<div class="empty-nav">No recordings match these filters.</div>')
        return

    header = st.columns(_ROW_WIDTHS, vertical_alignment="center")
    for col, title in zip(
        header, ["File", "Uploaded by", "Status", "Length", "Uploaded"], strict=True
    ):
        col.html(f'<div class="th">{title}</div>')
    for job in rows[:_ROW_LIMIT]:
        with st.container(key=f"dashrow-{job['job_id']}"):
            name, owner, status, length, when = st.columns(_ROW_WIDTHS, vertical_alignment="center")
            if name.button(
                job["filename"],
                key=f"dashfile_{job['job_id']}",
                icon=":material/description:",
                type="tertiary",
                width="stretch",
                help="Open this recording",
            ):
                open_recording(job["job_id"])
                st.rerun()
            owner.html(_owner_html(job))
            status.html(pill(job["status"]) + _review_dot(job))
            length.html(f'<span class="mono">{clock(job["duration_s"])}</span>')
            when.html(f'<span class="muted">{relative(job["created_at"])}</span>')
    if len(rows) > _ROW_LIMIT:
        st.caption(f"Showing the latest {_ROW_LIMIT} of {len(rows)} recordings.")


def _review_dot(job: dict) -> str:
    if not job.get("needs_review"):
        return ""
    return (
        ' <span class="chip" title="Quality flags raised">'
        '<span class="flagdot"></span>Review</span>'
    )


def _owner_html(job: dict) -> str:
    if not job["owner"]:
        return '<span class="muted">Deleted user</span>'
    name = job.get("owner_name") or job["owner"]
    return (
        f'<div class="who"><div><b>{escape(name)}</b>'
        f"<span>@{escape(job['owner'])}</span></div></div>"
    )
