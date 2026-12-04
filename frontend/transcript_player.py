"""Interactive transcript: an audio player whose lines seek the audio when clicked.

Rendered as a self-contained HTML component so seeking happens in the browser, to the exact
sub-second position, without a Streamlit rerun. The audio streams from a signed API link,
and the API answers Range requests, so seeking works on long files too.
"""

import json
import math
from html import escape
from typing import Any

import streamlit as st

# Lines Whisper was unsure about (average token probability below this) get a marker.
LOW_CONFIDENCE = 0.5


def confidence(avg_logprob: float | None) -> float | None:
    return math.exp(avg_logprob) if avg_logprob is not None else None


def build_html(segments: list[dict[str, Any]], audio_url: str, duration: float) -> str:
    """Return the complete HTML document for the player."""
    rows = [
        {
            "start": seg["start"],
            "end": seg["end"],
            "text": seg["text"],
            "low": (c := confidence(seg.get("avg_logprob"))) is not None and c < LOW_CONFIDENCE,
        }
        for seg in segments
    ]
    data = json.dumps(rows).replace("</", "<\\/")  # never let text close the script tag
    return (
        _TEMPLATE.replace("__AUDIO_URL__", escape(audio_url, quote=True))
        .replace("__DURATION__", f"{duration:.3f}")
        .replace("__SEGMENTS__", data)
    )


def render(
    segments: list[dict[str, Any]], audio_url: str, duration: float, height: int = 640
) -> None:
    # Transcript text is untrusted: it is JSON-encoded into the script and rendered with
    # textContent (search matches are escaped), never interpolated as markup.
    st.iframe(build_html(segments, audio_url, duration), height=height)


_TEMPLATE = """<!doctype html>
<html><head><meta charset="utf-8">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@500&display=swap" rel="stylesheet">
<style>
  :root { --accent:#6C5CE7; --soft:#EFEDFF; --ink:#161A2B; --muted:#6B7185; --line:#E3E6EF; --warn:#F79009; }
  * { box-sizing: border-box; }
  html, body { margin:0; height:100%; font-family:'Plus Jakarta Sans', system-ui, sans-serif; color:var(--ink); background:transparent; }
  .shell { height:100%; display:flex; flex-direction:column; background:#fff; border:1px solid var(--line); border-radius:16px; overflow:hidden; }
  .player { display:flex; align-items:center; gap:14px; padding:14px 16px; background:linear-gradient(180deg,#FBFAFF,#F5F3FF); border-bottom:1px solid var(--line); }
  .play { width:46px; height:46px; border-radius:50%; border:0; cursor:pointer; color:#fff; display:grid; place-items:center;
          background:linear-gradient(135deg,#8B7CF6,#6C5CE7); box-shadow:0 8px 18px rgba(108,92,231,.35); flex-shrink:0; }
  .play:hover { filter:brightness(1.07); }
  .track-wrap { flex:1; min-width:0; }
  .times { display:flex; justify-content:space-between; font-family:'JetBrains Mono',monospace; font-size:11.5px; color:var(--muted); margin-bottom:6px; }
  .now { color:var(--ink); font-size:12.5px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:70%; font-family:'Plus Jakarta Sans',sans-serif; font-weight:600; }
  .track { position:relative; height:8px; border-radius:99px; background:#E4E1FB; cursor:pointer; }
  .fill { position:absolute; inset:0 auto 0 0; width:0; border-radius:99px; background:var(--accent); }
  .knob { position:absolute; top:50%; width:14px; height:14px; margin:-7px 0 0 -7px; border-radius:50%; background:#fff; border:3px solid var(--accent); left:0; }
  .tick { position:absolute; top:-3px; width:3px; height:14px; border-radius:2px; background:var(--warn); opacity:.75; }
  select { font:inherit; font-size:12.5px; border:1px solid var(--line); border-radius:8px; padding:6px 8px; background:#fff; color:var(--ink); cursor:pointer; }
  .toolbar { display:flex; align-items:center; gap:10px; padding:10px 16px; border-bottom:1px solid var(--line); }
  .search { flex:1; display:flex; align-items:center; gap:8px; border:1px solid var(--line); border-radius:10px; padding:7px 10px; color:var(--muted); }
  .search:focus-within { border-color:var(--accent); box-shadow:0 0 0 3px var(--soft); }
  .search input { border:0; outline:0; font:inherit; font-size:13.5px; width:100%; color:var(--ink); background:transparent; }
  .count { font-size:12px; color:var(--muted); white-space:nowrap; }
  .follow { display:flex; align-items:center; gap:6px; font-size:12.5px; color:var(--muted); cursor:pointer; user-select:none; white-space:nowrap; }
  .follow input { accent-color:var(--accent); }
  .list { flex:1; overflow-y:auto; padding:6px 8px 10px; scroll-behavior:smooth; }
  .row { display:grid; grid-template-columns:74px 1fr auto; gap:12px; align-items:start; padding:9px 10px; border-radius:10px; cursor:pointer; border-left:3px solid transparent; }
  .row:hover { background:#F7F6FF; }
  .row:hover .ts { color:var(--accent); }
  .row.active { background:var(--soft); border-left-color:var(--accent); }
  .row.active .txt { color:#2B2170; }
  .ts { font-family:'JetBrains Mono',monospace; font-size:12px; color:var(--muted); padding-top:2px; display:flex; align-items:center; gap:4px; }
  .ts svg { opacity:0; transition:opacity .12s; }
  .row:hover .ts svg, .row.active .ts svg { opacity:1; }
  .txt { font-size:14.5px; line-height:1.55; }
  mark { background:#FFE58F; color:inherit; border-radius:3px; padding:0 1px; }
  .flag { font-size:10.5px; font-weight:700; color:#B54708; background:#FFF4E5; border-radius:99px; padding:2px 8px; margin-top:3px; white-space:nowrap; }
  .empty { color:var(--muted); text-align:center; padding:40px 0; font-size:14px; }
  .error { margin:10px 16px 0; padding:9px 12px; border-radius:10px; background:#FEECEB; color:#B42318; font-size:13px; display:none; }
  kbd { font-family:'JetBrains Mono',monospace; font-size:10.5px; border:1px solid var(--line); border-bottom-width:2px; border-radius:5px; padding:0 5px; color:var(--muted); }
  .hint { font-size:11.5px; color:var(--muted); padding:7px 16px; border-top:1px solid var(--line); background:#FCFCFE; }
</style></head>
<body><div class="shell">
  <div class="player">
    <button class="play" id="play" title="Play / pause (space)"></button>
    <div class="track-wrap">
      <div class="times"><span id="cur">00:00.0</span><span class="now" id="now"></span><span id="dur">00:00</span></div>
      <div class="track" id="track"><div class="fill" id="fill"></div><div class="knob" id="knob"></div></div>
    </div>
    <select id="speed" title="Playback speed">
      <option value="0.75">0.75×</option><option value="1" selected>1×</option>
      <option value="1.25">1.25×</option><option value="1.5">1.5×</option><option value="2">2×</option>
    </select>
  </div>
  <div class="error" id="error">The audio could not be loaded. Reload the page to get a fresh link.</div>
  <div class="toolbar">
    <label class="search">
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>
      <input id="q" placeholder="Search the transcript…" autocomplete="off">
    </label>
    <span class="count" id="count"></span>
    <label class="follow"><input type="checkbox" id="follow" checked>Follow along</label>
  </div>
  <div class="list" id="list"></div>
  <div class="hint">Click any line to play it · <kbd>space</kbd> play/pause · <kbd>←</kbd><kbd>→</kbd> 5 s · amber marks are lines worth a second listen</div>
</div>
<audio id="audio" preload="metadata" src="__AUDIO_URL__"></audio>
<script>
const SEGMENTS = __SEGMENTS__;
const FALLBACK_DURATION = __DURATION__;
const $ = (id) => document.getElementById(id);
const audio = $("audio"), list = $("list"), fill = $("fill"), knob = $("knob"), track = $("track");
const PLAY = '<svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><polygon points="7 4 20 12 7 20 7 4"/></svg>';
const PAUSE = '<svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/></svg>';
const MINI = '<svg width="11" height="11" viewBox="0 0 24 24" fill="currentColor"><polygon points="7 4 20 12 7 20 7 4"/></svg>';
let active = -1, userScrolledAt = 0;

const pad = (n, w = 2) => String(n).padStart(w, "0");
function fmt(t, tenths) {
  t = Math.max(0, t || 0);
  const h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), s = Math.floor(t % 60);
  const base = (h ? h + ":" + pad(m) : pad(m)) + ":" + pad(s);
  return tenths ? base + "." + Math.floor(t * 10 % 10) : base;
}
const esc = (s) => s.replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const duration = () => (isFinite(audio.duration) && audio.duration > 0 ? audio.duration : FALLBACK_DURATION);

// ---- transcript rows ----
const rows = SEGMENTS.map((seg, i) => {
  const row = document.createElement("div");
  row.className = "row";
  row.innerHTML = '<div class="ts">' + MINI + fmt(seg.start, true) + '</div><div class="txt"></div>' +
                  (seg.low ? '<span class="flag" title="Whisper was unsure about this line">check</span>' : "<span></span>");
  row.querySelector(".txt").textContent = seg.text;
  row.addEventListener("click", () => playFrom(i));
  list.appendChild(row);
  return row;
});
if (!SEGMENTS.length) list.innerHTML = '<div class="empty">No speech was detected in this recording.</div>';

// low-confidence ticks on the timeline
SEGMENTS.forEach((seg) => {
  if (!seg.low) return;
  const tick = document.createElement("div");
  tick.className = "tick";
  tick.style.left = (seg.start / FALLBACK_DURATION * 100) + "%";
  track.appendChild(tick);
});

function playFrom(i) {
  audio.currentTime = SEGMENTS[i].start;
  setActive(i, true);
  audio.play().catch(() => {});
}

function indexAt(t) {
  let lo = 0, hi = SEGMENTS.length - 1, found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (SEGMENTS[mid].start <= t + 0.05) { found = mid; lo = mid + 1; } else { hi = mid - 1; }
  }
  return found;
}

function setActive(i, force) {
  if (i === active && !force) return;
  if (active >= 0 && rows[active]) rows[active].classList.remove("active");
  active = i;
  $("now").textContent = i >= 0 ? SEGMENTS[i].text : "";
  if (i < 0 || !rows[i]) return;
  rows[i].classList.add("active");
  const recentlyScrolled = Date.now() - userScrolledAt < 4000;
  if ($("follow").checked && !recentlyScrolled && rows[i].style.display !== "none") {
    rows[i].scrollIntoView({ block: "center", behavior: "smooth" });
  }
}

// ---- player ----
function paint() {
  const pct = Math.min(100, audio.currentTime / duration() * 100);
  fill.style.width = pct + "%";
  knob.style.left = pct + "%";
  $("cur").textContent = fmt(audio.currentTime, true);
  setActive(indexAt(audio.currentTime));
}
function loop() { paint(); if (!audio.paused) requestAnimationFrame(loop); }
const setIcon = () => { $("play").innerHTML = audio.paused ? PLAY : PAUSE; };
setIcon();

$("play").addEventListener("click", () => (audio.paused ? audio.play() : audio.pause()));
audio.addEventListener("play", () => { setIcon(); requestAnimationFrame(loop); });
audio.addEventListener("pause", () => { setIcon(); paint(); });
audio.addEventListener("seeked", paint);
audio.addEventListener("loadedmetadata", () => { $("dur").textContent = fmt(duration()); });
audio.addEventListener("error", () => { $("error").style.display = "block"; });
$("dur").textContent = fmt(FALLBACK_DURATION);
$("speed").addEventListener("change", (e) => { audio.playbackRate = parseFloat(e.target.value); });

track.addEventListener("click", (e) => {
  const rect = track.getBoundingClientRect();
  audio.currentTime = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width)) * duration();
  paint();
});
list.addEventListener("wheel", () => { userScrolledAt = Date.now(); }, { passive: true });

document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
  if (e.code === "Space") { e.preventDefault(); audio.paused ? audio.play() : audio.pause(); }
  if (e.code === "ArrowRight") { audio.currentTime = Math.min(duration(), audio.currentTime + 5); paint(); }
  if (e.code === "ArrowLeft") { audio.currentTime = Math.max(0, audio.currentTime - 5); paint(); }
});

// ---- search ----
$("q").addEventListener("input", (e) => {
  const q = e.target.value.trim().toLowerCase();
  let shown = 0;
  rows.forEach((row, i) => {
    const text = SEGMENTS[i].text;
    const at = q ? text.toLowerCase().indexOf(q) : -1;
    const match = !q || at >= 0;
    row.style.display = match ? "" : "none";
    if (!match) return;
    shown++;
    const txt = row.querySelector(".txt");
    if (!q) { txt.textContent = text; return; }
    let html = "", from = 0, lower = text.toLowerCase(), pos;
    while ((pos = lower.indexOf(q, from)) >= 0) {
      html += esc(text.slice(from, pos)) + "<mark>" + esc(text.slice(pos, pos + q.length)) + "</mark>";
      from = pos + q.length;
    }
    txt.innerHTML = html + esc(text.slice(from));
  });
  $("count").textContent = q ? shown + " of " + SEGMENTS.length + " lines" : SEGMENTS.length + " lines";
});
$("count").textContent = SEGMENTS.length + " lines";
</script>
</body></html>
"""
