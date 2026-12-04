"""Global CSS. Streamlit adds an `st-key-<key>` class to keyed elements, which we target here."""

CSS = """
<style>
:root {
  --accent: #6C5CE7;
  --accent-soft: #EFEDFF;
  --ink: #161A2B;
  --muted: #6B7185;
  --line: #E3E6EF;
  --surface: #FFFFFF;
  --ok: #12B76A;      --ok-soft: #E7F8EF;
  --run: #2E90FA;     --run-soft: #E8F2FF;
  --bad: #F04438;     --bad-soft: #FEECEB;
  --idle: #8A90A6;    --idle-soft: #F0F1F5;
}

/* ---------- shell ---------- */
[data-testid="stHeader"] { background: transparent; height: 0; }
[data-testid="stMainBlockContainer"], .block-container {
  max-width: 1320px; padding: 1.75rem 2.25rem 5rem;
}
h1, h2, h3 { letter-spacing: -0.02em; }
.ic { vertical-align: -3px; flex-shrink: 0; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes pulse { 50% { opacity: .45; } }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] { border-right: 1px solid #1C2136; }
[data-testid="stSidebarContent"] { padding-top: .5rem; }
.brand { display: flex; align-items: center; gap: .65rem; padding: .25rem 0 1rem; }
.brand__mark {
  width: 36px; height: 36px; border-radius: 10px; display: grid; place-items: center;
  background: linear-gradient(135deg, #8B7CF6, #5B47E0); color: #fff;
  box-shadow: 0 6px 18px rgba(108, 92, 231, .35);
}
.brand__name { font-family: 'Space Grotesk', sans-serif; font-weight: 700; font-size: 1.05rem; color: #F3F4FA; }
.brand__tag { font-size: .72rem; color: #8C93AD; margin-top: -2px; }
.nav-label {
  font-size: .68rem; font-weight: 700; letter-spacing: .09em; text-transform: uppercase;
  color: #6F7694; margin: 1.1rem 0 .35rem .15rem;
}
[class*="st-key-nav-"] button, [class*="st-key-navon-"] button {
  justify-content: flex-start; padding: .45rem .6rem; min-height: 0; border-radius: .55rem;
  color: #C9CEE0; border: 1px solid transparent; transition: background .12s;
}
[class*="st-key-nav-"] button:hover { background: #171C30; color: #fff; }
[class*="st-key-navon-"] button { background: #1E2440; color: #fff; border-color: #2C3458; }
[class*="st-key-nav-"] button p, [class*="st-key-navon-"] button p {
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: .86rem; text-align: left;
}
.nav-meta { font-size: .7rem; color: #6F7694; margin: -0.55rem 0 .25rem 2.05rem; }
.st-key-new_upload button {
  background: linear-gradient(135deg, #8B7CF6, #6C5CE7); border: 0; color: #fff;
  box-shadow: 0 8px 20px rgba(108, 92, 231, .35); font-weight: 600;
}
.st-key-new_upload button:hover { filter: brightness(1.08); color: #fff; }
.st-key-home_link button { justify-content: flex-start; color: #C9CEE0; }
.user-card {
  display: flex; align-items: center; gap: .7rem; padding: .7rem; margin-top: .6rem;
  border-radius: .75rem; background: #151A2E; border: 1px solid #232A45;
}
.avatar {
  width: 34px; height: 34px; border-radius: 50%; display: grid; place-items: center;
  font-weight: 700; font-size: .8rem; color: #fff; background: linear-gradient(135deg, #F59E0B, #EC4899);
}
.user-card__name { color: #F3F4FA; font-weight: 600; font-size: .86rem; line-height: 1.15; }
.user-card__role { color: #8C93AD; font-size: .72rem; text-transform: capitalize; }
.empty-nav { color: #6F7694; font-size: .8rem; padding: .2rem .2rem .6rem; }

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
.stat__value { font-family: 'Space Grotesk', sans-serif; font-size: 1.35rem; font-weight: 700; color: var(--ink); margin-top: .1rem; }
.stat__hint { font-size: .72rem; color: var(--muted); }

.kv { display: grid; grid-template-columns: auto 1fr; gap: .45rem .9rem; font-size: .84rem; }
.kv dt { color: var(--muted); }
.kv dd { margin: 0; color: var(--ink); text-align: right; font-weight: 500; overflow-wrap: anywhere; }
.mono { font-family: 'JetBrains Mono', monospace; font-size: .76rem; }

.timing { margin-top: .35rem; }
.timing__row { display: grid; grid-template-columns: 7.5rem 1fr 3.4rem; align-items: center; gap: .6rem; font-size: .8rem; margin: .35rem 0; }
.timing__bar { height: 7px; border-radius: 99px; background: #EEF0F6; overflow: hidden; }
.timing__bar span { display: block; height: 100%; border-radius: 99px; background: linear-gradient(90deg, #8B7CF6, #6C5CE7); }
.timing__val { text-align: right; color: var(--muted); font-family: 'JetBrains Mono', monospace; font-size: .74rem; }

.tip { display: flex; gap: .6rem; font-size: .83rem; color: #3A4058; margin: .55rem 0; }
.tip .ic { color: var(--accent); margin-top: 2px; }

/* ---------- upload ---------- */
.st-key-dropzone [data-testid="stFileUploaderDropzone"] {
  padding: 2.4rem 1rem; border: 2px dashed #C9C3F7; background: #FAF9FF; border-radius: 16px;
}
.st-key-dropzone [data-testid="stFileUploaderDropzone"]:hover { border-color: var(--accent); background: #F4F2FF; }
.hero-upload { text-align: center; padding: .4rem 0 .2rem; }
.hero-upload__icon {
  width: 56px; height: 56px; margin: 0 auto .7rem; border-radius: 16px; display: grid; place-items: center;
  color: var(--accent); background: var(--accent-soft);
}
.hero-upload h2 { font-size: 1.35rem; margin: 0; }
.hero-upload p { color: var(--muted); margin: .3rem 0 0; font-size: .9rem; }
.formats { text-align: center; color: var(--muted); font-size: .75rem; margin-top: .3rem; }

/* ---------- processing stepper ---------- */
.stepper { list-style: none; padding: 0; margin: .4rem 0 0; }
.step { display: grid; grid-template-columns: 2.1rem 1fr auto; gap: .8rem; align-items: start; position: relative; padding-bottom: 1.15rem; }
.step:not(:last-child)::after {
  content: ""; position: absolute; left: calc(1.05rem - 1px); top: 2.15rem; bottom: .1rem; width: 2px; background: #E6E8F0;
}
.step--done:not(:last-child)::after { background: #B5ADF7; }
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
  background: linear-gradient(90deg, #8B7CF6, #6C5CE7, #8B7CF6); background-size: 200% 100%;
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
  min-height: 78vh; border-radius: 24px; padding: 2.6rem; color: #E9EBF5; position: relative; overflow: hidden;
  background: radial-gradient(1200px 500px at -10% -20%, #3B2F9A 0%, transparent 60%),
              radial-gradient(800px 400px at 120% 120%, #7C3AED 0%, transparent 55%), #0E1120;
  display: flex; flex-direction: column; justify-content: space-between;
}
.login-hero h1 { font-family: 'Space Grotesk', sans-serif; color: #fff; font-size: 2.3rem; line-height: 1.1; margin: 2.2rem 0 .8rem; }
.login-hero p { color: #B8BDD6; font-size: 1rem; max-width: 30rem; }
.login-feature { display: flex; gap: .8rem; align-items: flex-start; margin: 1rem 0; }
.login-feature__icon { width: 34px; height: 34px; border-radius: 10px; display: grid; place-items: center; background: rgba(255,255,255,.08); color: #C4BBFF; flex-shrink: 0; }
.login-feature b { color: #fff; display: block; font-size: .92rem; }
.login-feature span { color: #A3A9C4; font-size: .84rem; }
.login-wave { display: flex; align-items: flex-end; gap: 4px; height: 44px; opacity: .55; }
.login-wave i { display: block; width: 5px; border-radius: 3px; background: #8B7CF6; animation: wave 1.4s ease-in-out infinite; }
@keyframes wave { 50% { transform: scaleY(.35); } }
.login-form-head { margin: 15vh 0 1.2rem; }
.login-form-head h2 { font-size: 1.7rem; margin: 0; }
.login-form-head p { color: var(--muted); margin: .3rem 0 0; }
.st-key-login_form [data-testid="stForm"] { border: 0; padding: 0; }
.login-note { color: var(--muted); font-size: .78rem; margin-top: 1rem; }

/* ---------- footer ---------- */
.app-footer {
  position: fixed; left: 0; right: 0; bottom: 0; height: 34px; z-index: 50;
  display: flex; justify-content: flex-end; align-items: center; gap: 1.2rem; padding: 0 1.4rem;
  background: rgba(255,255,255,.85); backdrop-filter: blur(8px); border-top: 1px solid var(--line);
  font-size: .74rem; color: var(--muted);
}
.app-footer a { color: var(--muted); text-decoration: none; }
.app-footer a:hover { color: var(--accent); }
.dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: .35rem; vertical-align: 1px; }
.dot--ok { background: var(--ok); box-shadow: 0 0 0 3px var(--ok-soft); }
.dot--bad { background: var(--bad); box-shadow: 0 0 0 3px var(--bad-soft); }
</style>
"""

LOGGED_OUT_CSS = """
<style>
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"] { display: none; }
[data-testid="stMainBlockContainer"], .block-container { max-width: 1180px; padding-top: 2rem; }
</style>
"""
