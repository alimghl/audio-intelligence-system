import streamlit as st
from common import APP_VERSION, api_healthy, public_api_url


def render() -> None:
    healthy = api_healthy()
    status = (
        '<span><span class="dot dot--ok"></span>All systems normal</span>'
        if healthy
        else '<span><span class="dot dot--bad"></span>API unreachable</span>'
    )
    st.html(
        f'<div class="app-footer">{status}'
        f'<a href="{public_api_url()}/docs" target="_blank" rel="noopener">API reference</a>'
        f"<span>Audio Intelligence v{APP_VERSION}</span></div>"
    )
