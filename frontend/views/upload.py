"""Upload form, shared by the home page drop zone and the "New transcription" dialog."""

import streamlit as st
from api_client import ApiError
from common import AUDIO_TYPES, LANGUAGES, client, open_recording


def upload_form(key: str) -> None:
    """File picker, language and submit. On success, opens the new recording."""
    with st.container(key=f"dropzone_{key}" if key != "home" else "dropzone"):
        uploaded = st.file_uploader(
            "Audio file",
            type=AUDIO_TYPES,
            key=f"file_{key}",
            label_visibility="collapsed",
            help="Up to 500 MB and 3 hours.",
        )
    language_col, button_col = st.columns([1.4, 1], vertical_alignment="bottom")
    language = language_col.selectbox(
        "Spoken language",
        list(LANGUAGES),
        key=f"lang_{key}",
        help="Choosing the language skips detection and is slightly more accurate.",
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
                uploaded.name, uploaded.getvalue(), uploaded.type, LANGUAGES[language]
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
