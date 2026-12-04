"""Upload form, shared by the home page drop zone and the "New transcription" dialog."""

import streamlit as st
from api_client import ApiError
from common import ANY_LANGUAGE, capabilities, client, open_recording


def upload_form(key: str) -> None:
    """File picker, language and submit. On success, opens the new recording.

    File types, languages and limits come from the backend (GET /v1/capabilities), so the
    form only offers what the configured speech model can actually handle.
    """
    try:
        caps = capabilities(st.session_state.token)
    except ApiError as exc:
        st.error(exc.message, icon=":material/error:")
        return
    languages = {lang["name"]: lang["code"] for lang in caps["languages"]}
    if caps["auto_detect"]:
        languages = {ANY_LANGUAGE: None, **languages}
    limits = f"Up to {caps['max_upload_mb']} MB and {caps['max_duration_s'] // 60} minutes."
    with st.container(key=f"dropzone_{key}" if key != "home" else "dropzone"):
        uploaded = st.file_uploader(
            "Audio file",
            type=[ext.lstrip(".") for ext in caps["formats"]],
            key=f"file_{key}",
            label_visibility="collapsed",
            help=f"{limits} Audio only: {', '.join(caps['formats'])}",
        )
    language_col, button_col = st.columns([1.4, 1], vertical_alignment="bottom")
    language = language_col.selectbox(
        "Spoken language",
        list(languages),
        key=f"lang_{key}",
        help="Choosing the language skips detection and is slightly more accurate. "
        "If you choose a language the audio is not in, the transcript will be flagged.",
    )
    start = button_col.button(
        "Start transcription",
        key=f"start_{key}",
        type="primary",
        icon=":material/graphic_eq:",
        width="stretch",
        disabled=uploaded is None,
    )
    if not start or uploaded is None:
        return

    with st.spinner(f"Uploading {uploaded.name}…"):
        try:
            created = client().upload(
                uploaded.name, uploaded.getvalue(), uploaded.type, languages[language]
            )
        except ApiError as exc:
            st.error(exc.message, icon=":material/error:")
            return
    st.cache_data.clear()
    open_recording(created["job_id"])
    st.rerun()


@st.dialog("New transcription", width="medium", icon=":material/upload:")
def upload_dialog() -> None:
    st.caption(
        "MP3, WAV, M4A, FLAC, OGG, OPUS, WEBM and more. Processing continues in the "
        "background, so you can keep working."
    )
    upload_form("dialog")
