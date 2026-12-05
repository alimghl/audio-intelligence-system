"""Streamlit client. A thin layer over the HTTP API: no business logic, no models."""

import streamlit as st
from common import is_admin, landing_view
from styles import CSS, LOGGED_OUT_CSS
from views import dashboard, footer, home, login, logs, recording, sidebar

st.set_page_config(
    page_title="Audio Intelligence",
    page_icon=":material/graphic_eq:",
    layout="wide",
    initial_sidebar_state="expanded",
)
st.html(CSS)

if "token" not in st.session_state:
    st.html(LOGGED_OUT_CSS)
    login.render()
else:
    sidebar.render()
    view = st.session_state.get("view") or landing_view()
    if view == "dashboard" and is_admin():
        dashboard.render()
    elif view == "logs" and is_admin():
        logs.render()
    elif view in ("home", "dashboard", "logs"):
        home.render()
    else:
        recording.render(view)
    footer.render()
