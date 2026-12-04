import streamlit as st
from api_client import ApiError
from common import client, landing_view
from icons import icon

_FEATURES = [
    ("captions", "Timestamped subtitles", "Every line is linked to its moment in the recording."),
    ("zap", "Runs in the background", "Upload and carry on; long files are processed by workers."),
    ("shield", "Private by default", "You only see your own recordings unless you are an admin."),
]


def render() -> None:
    hero, _, form = st.columns([1.15, 0.12, 1])
    with hero:
        st.html(_hero_html())
    with form:
        _sign_in_form()


def _hero_html() -> str:
    features = "".join(
        '<div class="login-feature"><div class="login-feature__icon">'
        f"{icon(name, 17, color='#0F766E')}</div>"
        f"<div><b>{title}</b><span>{text}</span></div></div>"
        for name, title, text in _FEATURES
    )
    bars = "".join(
        f'<i style="height:{h}%;animation-delay:{i * 0.09:.2f}s"></i>'
        for i, h in enumerate([30, 55, 80, 45, 95, 60, 35, 70, 100, 50, 75, 40, 85, 55, 30, 65, 45])
    )
    return f"""
    <div class="login-hero">
      <div>
        <div class="brand"><div class="brand__mark">{icon("waves", 19, color="#FFFFFF")}</div>
          <div><div class="brand__name">Audio Intelligence</div>
          <div class="brand__tag">Transcripts you can listen to</div></div></div>
        <h1>Turn recordings into searchable, timestamped transcripts.</h1>
        <p>Upload a call, interview or meeting. Read it, search it, and jump to any moment
        with a click.</p>
        {features}
      </div>
      <div class="login-wave">{bars}</div>
    </div>"""


def _sign_in_form() -> None:
    st.html(
        '<div class="login-form-head"><h2>Welcome back</h2>'
        "<p>Sign in with the account your administrator gave you.</p></div>"
    )
    with st.container(key="login_form"), st.form("login"):
        username = st.text_input("Username", placeholder="e.g. ali", autocomplete="username")
        password = st.text_input(
            "Password", type="password", placeholder="••••••••", autocomplete="current-password"
        )
        submitted = st.form_submit_button("Sign in", type="primary", width="stretch")

    if submitted:
        if not username or not password:
            st.error("Enter your username and password.")
        else:
            try:
                session = client().login(username.strip(), password)
            except ApiError as exc:
                st.error(exc.message, icon=":material/lock:")
            else:
                st.session_state.token = session["access_token"]
                st.session_state.user = session["user"]
                st.session_state.view = landing_view()
                st.rerun()

    st.html(
        '<p class="login-note">Accounts are managed by an administrator. '
        "Ask them if you need access.</p>"
    )
