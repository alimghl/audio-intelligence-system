"""Global CSS. Streamlit adds an `st-key-<key>` class to keyed elements, which we target here."""

CSS = """
<style>
:root {
  --accent: #0F766E;
  --accent-soft: #DDF4F0;
  --ink: #172033;
  --muted: #5D6779;
  --line: #D8E0E8;
  --surface: #FFFFFF;
  --ok: #12B76A;      --ok-soft: #E7F8EF;
  --run: #2E90FA;     --run-soft: #E8F2FF;
  --bad: #F04438;     --bad-soft: #FEECEB;
  --idle: #8A90A6;    --idle-soft: #F0F1F5;
}

/* ---------- shell ---------- */
[data-testid="stHeader"] { background: transparent; pointer-events: none; }
[data-testid="stHeader"] button, [data-testid="stHeader"] a { pointer-events: auto; }
[data-testid="stMainBlockContainer"], .block-container {
  max-width: 1320px; padding: 1.75rem 2.25rem 5rem;
}
h1, h2, h3 { letter-spacing: -0.02em; }
.ic { vertical-align: -3px; flex-shrink: 0; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes pulse { 50% { opacity: .45; } }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] { border-right: 1px solid var(--line); background: #F4F7F6; }
/* Column layout: header on top, recordings scroll in the middle, account pinned to the bottom. */
[data-testid="stSidebarContent"] { height: 100vh; overflow: hidden; display: flex; flex-direction: column; }
[data-testid="stSidebarUserContent"] { flex: 1; min-height: 0; padding-top: .9rem; padding-bottom: .75rem; }
[data-testid="stSidebarUserContent"] > div { height: 100%; }
[data-testid="stSidebarUserContent"] > div > [data-testid="stVerticalBlock"] { height: 100%; gap: .5rem; }
/* The sidebar header only carries Streamlit's own collapse button; ours sits next to the title. */
[data-testid="stSidebarHeader"] { display: none; }
[data-testid="stSidebar"] [data-testid="stLayoutWrapper"]:has(> .st-key-sidebar_recordings) {
  flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column;
}
[data-testid="stSidebar"] [data-testid="stLayoutWrapper"]:has(> .st-key-sidebar_account) { margin-top: auto; flex: 0 0 auto; }
.st-key-sidebar_header { flex: 0 0 auto; gap: .35rem; position: relative; padding-bottom: .6rem; border-bottom: 1px solid var(--line); }
.st-key-sidebar_recordings { flex: 1 1 auto; min-height: 0; max-height: 100%; overflow-y: auto; gap: .15rem; padding-right: .15rem; }
.st-key-sidebar_account { flex: 0 0 auto; margin-top: auto; padding-top: .6rem; border-top: 1px solid var(--line); gap: .2rem; }
.st-key-sidebar_recordings [data-testid="stVerticalBlock"] { gap: .1rem; }
.brand { display: flex; align-items: center; gap: .65rem; padding: .25rem 0 .6rem; }
.brand__mark {
  width: 36px; height: 36px; border-radius: 10px; display: grid; place-items: center;
  background: var(--accent); color: #fff;
  box-shadow: none;
}
.brand__name { font-family: 'Space Grotesk', sans-serif; font-weight: 700; font-size: 1.05rem; color: var(--ink); }
.brand__tag { font-size: .72rem; color: var(--muted); margin-top: -2px; }
.nav-label {
  font-size: .68rem; font-weight: 700; letter-spacing: .09em; text-transform: uppercase;
  color: var(--muted); margin: .6rem 0 .2rem .15rem;
}
[class*="st-key-nav-"] button, [class*="st-key-navon-"] button {
  justify-content: flex-start; padding: .35rem .5rem; min-height: 0; border-radius: .45rem;
  color: #344054; border: 1px solid transparent; transition: background .12s;
}
[class*="st-key-nav-"] button:hover { background: #E7F3F0; color: var(--ink); }
[class*="st-key-navon-"] button { background: var(--accent-soft); color: var(--ink); border-color: #B7E3D9; }
[class*="st-key-nav-"] button > div, [class*="st-key-navon-"] button > div,
.st-key-home_link button > div, [class*="st-key-recent-"] button > div {
  width: 100%; justify-content: flex-start; text-align: left;
}
[class*="st-key-nav-"] button p, [class*="st-key-navon-"] button p {
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: .86rem; text-align: left; flex: 1;
}
[class*="st-key-nav-"] button, [class*="st-key-navon-"] button { min-height: 2rem; }
.st-key-new_upload button {
  background: var(--accent); border: 0; color: #fff;
  box-shadow: none; font-weight: 600;
}
.st-key-new_upload button:hover { background: #0B5D57; color: #fff; }
.st-key-home_link button { justify-content: flex-start; color: #344054; }
.st-key-user_card {
  padding: .5rem .6rem; border-radius: .75rem; background: #FFFFFF; border: 1px solid var(--line); gap: .3rem;
}
.user-card { display: flex; align-items: center; gap: .65rem; min-width: 0; }
.user-card > div:last-child { min-width: 0; }
.user-card__name, .user-card__role { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.st-key-user_card [data-testid="stHorizontalBlock"] { flex-wrap: nowrap; }
.st-key-user_card [data-testid="stColumn"]:last-child { min-width: 2.25rem; flex: 0 0 2.25rem; }
.st-key-sidebar_header [data-testid="stHorizontalBlock"] { flex-wrap: nowrap; align-items: center; }
.st-key-sidebar_header [data-testid="stColumn"]:last-child { min-width: 2.25rem; flex: 0 0 2.25rem; }
.st-key-nav_toggle button, .st-key-sign_out button { min-height: 2.25rem; padding: .25rem; justify-content: center; color: #344054; }
.st-key-nav_toggle [data-testid="stIconMaterial"], .st-key-sign_out [data-testid="stIconMaterial"] { font-size: 1.4rem; width: 1.4rem; height: 1.4rem; }
.st-key-nav_toggle button:hover { background: #E2ECE9; }
.st-key-sign_out button, .st-key-sign_out [data-testid="stIconMaterial"] { color: #D92D20; }
.st-key-sign_out button:hover { background: var(--bad-soft); }
/* No scrollbars in the sidebar; the list still scrolls with wheel or touch. */
[data-testid="stSidebar"] *, [data-testid="stSidebar"] { scrollbar-width: none; }
[data-testid="stSidebar"] *::-webkit-scrollbar { display: none; }
.st-key-nav_toggle button p, .st-key-sign_out button p { display: none; }
.avatar {
  width: 34px; height: 34px; border-radius: 50%; display: grid; place-items: center;
  font-weight: 700; font-size: .8rem; color: var(--accent); background: var(--accent-soft);
}
.user-card__name { color: var(--ink); font-weight: 600; font-size: .86rem; line-height: 1.15; }
.user-card__role { color: var(--muted); font-size: .72rem; text-transform: capitalize; }
.empty-nav { color: var(--muted); font-size: .8rem; padding: .2rem .2rem .6rem; }

[class*="st-key-recent-"] {
  border: 1px solid transparent; border-radius: .6rem; padding: .3rem .5rem; transition: background .12s, border-color .12s;
}
[class*="st-key-recent-"]:hover, [class*="st-key-recent-"]:focus-within { background: #EAF7F4; border-color: #B7E3D9; }
[class*="st-key-recent-"] button[kind="tertiary"] { justify-content: flex-start; color: var(--ink); font-weight: 600; }
[class*="st-key-recent-"]:hover button[kind="tertiary"] { background: transparent; color: var(--accent); }
[class*="st-key-recent_go_"] button { min-height: 2rem; padding: .2rem .8rem; }
[class*="st-key-recent_go_"] { opacity: 0; transition: opacity .12s; }
[class*="st-key-recent-"]:hover [class*="st-key-recent_go_"],
[class*="st-key-recent-"]:focus-within [class*="st-key-recent_go_"] { opacity: 1; }
.recent-meta { flex-wrap: wrap; align-items: center; display: flex; gap: .4rem; justify-content: flex-end; }

/* ---------- cards & typography ---------- */
[class*="st-key-card"] {
  background: var(--surface); border: 1px solid var(--line); border-radius: 16px;
  padding: 1.1rem 1.2rem; box-shadow: 0 1px 2px rgba(16, 24, 40, .04);
}
.page-head { margin-bottom: .4rem; }
.eyebrow { font-size: .75rem; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--accent); }
.page-title { font-family: 'Space Grotesk', sans-serif; font-size: 1.85rem; font-weight: 700; margin: .15rem 0 .2rem; color: var(--ink); }
.page-sub { color: var(--muted); margin: 0; }
.crumbs { font-size: .8rem; color: var(--muted); margin-bottom: .25rem; }
.meta-row { display: flex; flex-wrap: wrap; gap: .45rem; margin-top: .6rem; }
.chip {
  display: inline-flex; align-items: center; gap: .35rem; padding: .25rem .6rem; border-radius: 999px;
  font-size: .78rem; color: #3A4058; background: #fff; border: 1px solid var(--line);
}
.section { margin: .2rem 0 .5rem; }
.section__title { font-size: .98rem; margin: 0; }
.section__sub { color: var(--muted); font-size: .82rem; margin: .1rem 0 0; }

.pill {
  display: inline-flex; align-items: center; gap: .3rem; padding: .2rem .6rem; border-radius: 999px;
  font-size: .75rem; font-weight: 600; white-space: nowrap;
}
.pill--done { color: #067647; background: var(--ok-soft); }
.pill--processing { color: #175CD3; background: var(--run-soft); }
.pill--queued { color: #545B73; background: var(--idle-soft); }
.pill--failed { color: #B42318; background: var(--bad-soft); }

.stats { display: grid; grid-template-columns: repeat(2, 1fr); gap: .6rem; }
.stat { padding: .75rem .8rem; border-radius: 12px; background: #F8F9FC; border: 1px solid #EDEFF5; }
.stat__label { font-size: .72rem; color: var(--muted); font-weight: 600; text-transform: uppercase; letter-spacing: .05em; }
.stat__chip { margin-left: .45rem; padding: .05rem .45rem; border-radius: 999px; font-size: .64rem; font-weight: 700; letter-spacing: .06em; color: var(--accent); background: var(--accent-soft); vertical-align: 1px; }
.stat__value { font-family: 'Space Grotesk', sans-serif; font-size: 1.35rem; font-weight: 700; color: var(--ink); margin-top: .1rem; }
.stat__hint { font-size: .72rem; color: var(--muted); }

.stats--6 { grid-template-columns: repeat(6, 1fr); margin-bottom: .9rem; }
.stats--5 { grid-template-columns: repeat(5, 1fr); margin-bottom: .9rem; }
@media (max-width: 1200px) { .stats--6, .stats--5 { grid-template-columns: repeat(3, 1fr); } }
.avatar--sm { width: 28px; height: 28px; font-size: .7rem; flex-shrink: 0; }
.who { display: flex; align-items: center; gap: .55rem; min-width: 0; }
.who b { display: block; font-size: .85rem; color: var(--ink); line-height: 1.15; }
.who span { font-size: .74rem; color: var(--muted); }
.muted { color: var(--muted); font-size: .82rem; }
.notice { border-radius: 12px; padding: .75rem .9rem; margin-bottom: .7rem; border: 1px solid #F5D9A8; background: #FFF7E6; color: #5A3A05; font-size: .86rem; }
.notice--error { border-color: #F6C6C2; background: var(--bad-soft); color: #7A1710; }
.notice__title { font-weight: 700; margin-bottom: .25rem; display: flex; align-items: center; gap: .4rem; }
.notice ul { margin: .2rem 0 0 1.1rem; padding: 0; }
.notice li { margin: .15rem 0; }
.flagdot { display: inline-block; width: .5rem; height: .5rem; border-radius: 50%; background: #F79009; margin-right: .35rem; }
.logrow { display: grid; grid-template-columns: 9.5rem 4.2rem 3.8rem 1fr; gap: .6rem; padding: .35rem .2rem; border-bottom: 1px solid #EEF2F6; font-size: .8rem; align-items: baseline; }
.logrow .ts, .logrow .svc { color: var(--muted); font-family: 'JetBrains Mono', monospace; font-size: .72rem; }
.logrow .lvl { font-weight: 700; font-size: .7rem; text-transform: uppercase; letter-spacing: .04em; }
.lvl--info { color: #175CD3; } .lvl--warning { color: #B54708; } .lvl--error, .lvl--critical { color: #B42318; } .lvl--debug { color: var(--idle); }
.logrow .evt b { color: var(--ink); }
.logrow .kv-inline { color: var(--muted); font-family: 'JetBrains Mono', monospace; font-size: .72rem; word-break: break-word; }
.th { font-size: .68rem; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
.dtable { width: 100%; border-collapse: collapse; font-size: .85rem; }
.dtable th { text-align: left; font-size: .68rem; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); padding: .45rem .6rem; border-bottom: 1px solid var(--line); }
.dtable td { padding: .55rem .6rem; border-bottom: 1px solid #EEF2F6; color: var(--ink); }
.dtable tr:last-child td { border-bottom: 0; }
.dtable .num { text-align: right; font-variant-numeric: tabular-nums; }
.dtable .bad { color: var(--bad); font-weight: 600; }
[class*="st-key-dashrow-"] { border-bottom: 1px solid #EEF2F6; padding: .15rem 0; }
[class*="st-key-dashrow-"]:hover { background: #F2F9F7; }
[class*="st-key-dashfile_"] button { justify-content: flex-start; font-weight: 600; color: var(--ink); }
[class*="st-key-dashfile_"] button > div { width: 100%; justify-content: flex-start; text-align: left; }
.kv { display: grid; grid-template-columns: auto 1fr; gap: .45rem .9rem; font-size: .84rem; }
.kv dt { color: var(--muted); }
.kv dd { margin: 0; color: var(--ink); text-align: right; font-weight: 500; overflow-wrap: anywhere; }
.mono { font-family: 'JetBrains Mono', monospace; font-size: .76rem; }

.timing { margin-top: .35rem; }
.timing__row { display: grid; grid-template-columns: 7.5rem 1fr 3.4rem; align-items: center; gap: .6rem; font-size: .8rem; margin: .35rem 0; }
.timing__bar { height: 7px; border-radius: 99px; background: #EEF0F6; overflow: hidden; }
.timing__bar span { display: block; height: 100%; border-radius: 99px; background: var(--accent); }
.timing__val { text-align: right; color: var(--muted); font-family: 'JetBrains Mono', monospace; font-size: .74rem; }

.tip { display: flex; gap: .6rem; font-size: .83rem; color: #3A4058; margin: .55rem 0; }
.tip .ic { color: var(--accent); margin-top: 2px; }

/* ---------- upload ---------- */
.st-key-dropzone [data-testid="stFileUploaderDropzone"] {
  padding: 2.4rem 1rem; border: 2px dashed #A7D8CF; background: #F4FBF9; border-radius: 16px;
}
.st-key-dropzone [data-testid="stFileUploaderDropzone"]:hover { border-color: var(--accent); background: #EAF7F4; }
.hero-upload { text-align: left; padding: .4rem 0 .2rem; }
.hero-upload__icon {
  width: 56px; height: 56px; margin: 0 0 .7rem; border-radius: 16px; display: grid; place-items: center;
  color: var(--accent); background: var(--accent-soft);
}
.hero-upload h2 { font-size: 1.35rem; margin: 0; }
.hero-upload p { color: var(--muted); margin: .3rem 0 0; font-size: .9rem; }
.formats { text-align: left; color: var(--muted); font-size: .75rem; margin-top: .3rem; }

/* ---------- processing stepper ---------- */
.stepper { list-style: none; padding: 0; margin: .4rem 0 0; }
.step { display: grid; grid-template-columns: 2.1rem 1fr auto; gap: .8rem; align-items: start; position: relative; padding-bottom: 1.15rem; }
.step:not(:last-child)::after {
  content: ""; position: absolute; left: calc(1.05rem - 1px); top: 2.15rem; bottom: .1rem; width: 2px; background: #E6E8F0;
}
.step--done:not(:last-child)::after { background: #A7D8CF; }
.step__dot {
  width: 2.1rem; height: 2.1rem; border-radius: 50%; display: grid; place-items: center;
  background: #F0F1F5; color: #9AA0B5; border: 2px solid #E6E8F0;
}
.step--done .step__dot { background: var(--accent); border-color: var(--accent); color: #fff; }
.step--active .step__dot { background: #fff; border-color: var(--accent); color: var(--accent); box-shadow: 0 0 0 5px var(--accent-soft); }
.step--failed .step__dot { background: var(--bad-soft); border-color: var(--bad); color: var(--bad); }
.step__title { font-weight: 600; color: var(--ink); font-size: .92rem; margin-top: .25rem; }
.step--pending .step__title { color: #9AA0B5; }
.step__desc { color: var(--muted); font-size: .8rem; }
.step--active .step__desc { animation: pulse 1.6s ease-in-out infinite; }
.step__time { font-family: 'JetBrains Mono', monospace; font-size: .74rem; color: var(--muted); margin-top: .35rem; }
.progress-track { height: 8px; border-radius: 99px; background: #EEF0F6; overflow: hidden; margin: .9rem 0 .4rem; }
.progress-track span {
  display: block; height: 100%; border-radius: 99px; transition: width .6s ease;
  background: var(--accent);
  animation: shimmer 2s linear infinite;
}
@keyframes shimmer { to { background-position: -200% 0; } }
.queue-item { display: grid; grid-template-columns: 1fr auto; gap: .2rem .8rem; align-items: center; padding: .55rem 0; border-bottom: 1px solid #F0F1F5; }
.queue-item:last-child { border-bottom: 0; }
.queue-item__name { font-weight: 600; font-size: .87rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.queue-item__stage { font-size: .76rem; color: var(--muted); }
.queue-item .progress-track { grid-column: 1 / -1; margin: .25rem 0 0; height: 5px; }

/* ---------- login ---------- */
.login-hero {
  min-height: 78vh; border-radius: 16px; padding: 2.6rem; color: var(--ink); position: relative; overflow: hidden;
  background: #EAF5EE; border: 1px solid #C9E4D2;
  display: flex; flex-direction: column; justify-content: space-between;
}
.login-hero h1 { font-family: 'Space Grotesk', sans-serif; color: #1F3A2F; font-size: 2.3rem; line-height: 1.1; margin: 2.2rem 0 .8rem; }
.login-hero p { color: #476254; font-size: 1rem; max-width: 30rem; }
.login-feature { display: flex; gap: .8rem; align-items: flex-start; margin: 1rem 0; }
.login-feature__icon { width: 34px; height: 34px; border-radius: 8px; display: grid; place-items: center; background: #D8EDE0; color: var(--accent); flex-shrink: 0; }
.login-feature b { color: #1F3A2F; display: block; font-size: .92rem; }
.login-feature span { color: #476254; font-size: .84rem; }
.login-wave { display: flex; align-items: flex-end; gap: 4px; height: 44px; opacity: .55; }
.login-wave i { display: block; width: 5px; border-radius: 3px; background: var(--accent); animation: wave 1.4s ease-in-out infinite; }
@keyframes wave { 50% { transform: scaleY(.35); } }
.login-form-head { margin: 15vh 0 1.2rem; }
.login-form-head h2 { font-size: 1.7rem; margin: 0; }
.login-form-head p { color: var(--muted); margin: .3rem 0 0; }
.st-key-login_form [data-testid="stForm"] { border: 0; padding: 0; }
.st-key-login_form input::placeholder {
  color: #98A9A1 !important;
  opacity: 1;
}
.login-note { color: var(--muted); font-size: .78rem; margin-top: 1rem; }

/* ---------- footer ---------- */
.app-footer {
  position: fixed; left: 0; right: 0; bottom: 0; height: 34px; z-index: 50;
  display: flex; justify-content: flex-end; align-items: center; gap: 1.2rem; padding: 0 1.4rem;
  background: #F8FAFC; border-top: 1px solid var(--line);
  font-size: .74rem; color: var(--muted);
}
.app-footer a { color: var(--muted); text-decoration: none; }
.app-footer a:hover { color: var(--accent); }
.dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: .35rem; vertical-align: 1px; }
.dot--ok { background: var(--ok); box-shadow: 0 0 0 3px var(--ok-soft); }
.dot--bad { background: var(--bad); box-shadow: 0 0 0 3px var(--bad-soft); }

/* The sidebar stays fixed; only the central workspace needs to scroll. */
[data-testid="stMain"] { height: 100vh; overflow-y: auto; }
</style>
"""

LOGGED_OUT_CSS = """
<style>
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"] { display: none; }
[data-testid="stMainBlockContainer"], .block-container { max-width: 1180px; padding-top: 2rem; }
</style>
"""

COLLAPSED_CSS = """
<style>
/* Icon rail: same layout, labels hidden, narrow width. */
[data-testid="stSidebar"] { width: 4.5rem !important; min-width: 4.5rem !important; max-width: 4.5rem !important; }
[data-testid="stSidebarResizeHandle"] { display: none; }
[data-testid="stSidebarUserContent"] { padding-left: .6rem; padding-right: .6rem; }
[data-testid="stSidebar"] button p { display: none; }
[data-testid="stSidebar"] button { justify-content: center !important; padding-left: 0; padding-right: 0; }
[data-testid="stSidebar"] button > div { justify-content: center !important; }
.brand { justify-content: center; padding-bottom: .4rem; }
[data-testid="stSidebar"] [data-testid="stIconMaterial"] { font-size: 1.35rem; width: 1.35rem; height: 1.35rem; }
[data-testid="stSidebar"] button { min-height: 2.5rem; }
/* The expand button sits on top of the logo: invisible until hovered, then it replaces the logo. */
.st-key-nav_toggle { position: absolute; top: .25rem; left: 50%; transform: translateX(-50%); width: 36px; z-index: 3; }
.st-key-nav_toggle button { min-height: 36px !important; height: 36px; width: 36px; border-radius: 10px; opacity: 0; background: var(--accent); color: #fff; }
.st-key-nav_toggle button:hover, .st-key-nav_toggle button:focus-visible { opacity: 1; background: var(--accent); color: #fff; }
.st-key-nav_toggle button:hover [data-testid="stIconMaterial"] { color: #fff; }
.st-key-sidebar_recordings { overflow-x: hidden; }
.st-key-user_card { padding: .4rem 0 0; background: transparent; border: 0; align-items: center; }
.st-key-sidebar_account { align-items: center; }
</style>
"""
