"""
Mitu Bot v2 — Lightweight 100% Offline Staff Web Dashboard (aiohttp on :8080).

Features:
  - Live status panel (state, last transcript, hardware health, CPU temp, RAM, uptime)
  - Remote Staff Control Pad (< 100ms virtual keypad injection, pause/mute)
  - Live tuning sliders (USB-safe voice_gain, music volume, bezel padding_left, vad_threshold, quiz timer)
  - Today's exhibition stats & leaderboard reset
  - Quick FAQ viewer/editor for knowledge.yaml
  - PIN authentication loaded from /etc/mitu-dashboard.env (outside git)
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import yaml
from aiohttp import web

log = logging.getLogger("mitu.dashboard")

ROOT = Path(__file__).resolve().parent
ENV_PIN_FILE = Path("/etc/mitu-dashboard.env")


def load_dashboard_pin(env_path: Path = ENV_PIN_FILE) -> str:
    """Load staff PIN from environment or /etc/mitu-dashboard.env (never stored in git)."""
    env_pin = os.environ.get("MITU_DASHBOARD_PIN", "").strip()
    if env_pin:
        return env_pin
    if env_path.exists():
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("MITU_DASHBOARD_PIN="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if val:
                        return val
        except OSError:
            pass
    return "2026"


DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Mitu Bot v2 — Creative Juniors Staff Dashboard</title>
<style>
  :root{--bg:#0f0b1a;--card:#1a1330;--border:#34265a;--accent:#943ee8;--teal:#00b2c4;--ok:#22c55e;--warn:#f59e0b;--err:#ef4444;--txt:#f4f1ff;--muted:#a89ec9}
  *{box-sizing:border-box}
  body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--txt);padding:14px;max-width:960px;margin-inline:auto}
  header{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px;margin-bottom:14px;padding-bottom:10px;border-bottom:1px solid var(--border)}
  h1{margin:0;font-size:1.25rem;display:flex;align-items:center;gap:8px}
  .pill{padding:4px 10px;border-radius:999px;font-size:.8rem;font-weight:700;background:#2a1f4a;color:#d8b4fe}
  .pill.ok{background:#123822;color:#86efac}.pill.err{background:#42151b;color:#fca5a5}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:12px}
  .card{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:14px}
  .card h2{margin:0 0 10px;font-size:1rem;color:#d8b4fe}
  .kv{display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid #261d44;font-size:.9rem}
  .kv:last-child{border-bottom:none}
  .muted{color:var(--muted)}
  .btns{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
  button{background:#2c1f52;color:var(--txt);border:1px solid var(--border);border-radius:10px;padding:10px 8px;font-weight:600;cursor:pointer;font-size:.88rem}
  button:active{transform:scale(.97)}
  button.primary{background:var(--accent);border-color:#b26cff}
  button.teal{background:#0e5e68;border-color:var(--teal)}
  button.danger{background:#661a24;border-color:var(--err)}
  button.full{grid-column:span 3}
  .slider-row{margin:8px 0}
  .slider-row label{display:flex;justify-content:space-between;font-size:.85rem;margin-bottom:4px}
  input[type=range]{width:100%;accent-color:var(--accent)}
  input[type=text],input[type=password],textarea{width:100%;background:#120d24;color:var(--txt);border:1px solid var(--border);border-radius:8px;padding:8px;font-size:.9rem;margin-bottom:8px}
  .pin-bar{display:flex;gap:8px;align-items:center}
  .pin-bar input{width:110px;margin:0}
  .toast{position:fixed;bottom:16px;right:16px;background:var(--accent);color:#fff;padding:10px 14px;border-radius:10px;font-size:.88rem;opacity:0;transition:opacity .2s;pointer-events:none}
  .toast.show{opacity:1}
  .faq-list{max-height:190px;overflow-y:auto;font-size:.84rem;border-top:1px solid var(--border);margin-top:8px;padding-top:6px}
  .faq-item{padding:6px 0;border-bottom:1px solid #241b40}
</style>
</head>
<body>
<header>
  <h1>Mitu Bot v2 <span id="st-badge" class="pill">IDLE</span></h1>
  <div class="pin-bar">
    <input id="pin-in" type="password" placeholder="Staff PIN" autocomplete="off">
    <button onclick="savePin()">Save PIN</button>
  </div>
</header>

<div class="grid">
  <section class="card">
    <h2>Live Status &amp; Health</h2>
    <div class="kv"><span class="muted">State / Mode</span><strong id="v-state">—</strong></div>
    <div class="kv"><span class="muted">Last Heard</span><span id="v-heard">—</span></div>
    <div class="kv"><span class="muted">Hardware</span><span id="v-hw">—</span></div>
    <div class="kv"><span class="muted">CPU Temp / RAM</span><span id="v-sys">—</span></div>
    <div class="kv"><span class="muted">Uptime / Rounds</span><span id="v-up">—</span></div>
  </section>

  <section class="card">
    <h2>Remote Staff Control Pad</h2>
    <div class="btns">
      <button class="primary" onclick="ctrl('start_solo')">Start Quiz</button>
      <button class="teal" onclick="ctrl('start_battle')">2P Battle</button>
      <button onclick="ctrl('attract')">Attract</button>
      <button onclick="ctrl('answer_1')">Option 1</button>
      <button onclick="ctrl('answer_2')">Option 2</button>
      <button onclick="ctrl('answer_3')">Option 3</button>
      <button class="teal" onclick="ctrl('yes')">Yes</button>
      <button onclick="ctrl('no')">No</button>
      <button class="danger" onclick="ctrl('reset')">Reset Idle</button>
      <button id="btn-pause" onclick="ctrl('toggle_pause')">Pause</button>
      <button id="btn-music" onclick="ctrl('toggle_music')">Music</button>
      <button class="danger" onclick="ctrl('reset_leaderboard')">Clear Top5</button>
      <button id="btn-m-chat" class="primary" onclick="ctrl('mode_chat_first')">Mode: Chat</button>
      <button id="btn-m-quiz" onclick="ctrl('mode_quiz_first')">Mode: Quiz</button>
      <button onclick="ctrl('start_chat')">Start Chat</button>
    </div>
  </section>

  <section class="card">
    <h2>Live Tuning (Saved to config.yaml)</h2>
    <div class="slider-row">
      <label><span>Voice Gain (USB-safe max 1.45)</span><strong id="l-vg">1.35</strong></label>
      <input id="s-vg" type="range" min="0.60" max="1.45" step="0.05" value="1.35" oninput="l('l-vg',this.value)">
    </div>
    <div class="slider-row">
      <label><span>Background Music Volume</span><strong id="l-mv">0.15</strong></label>
      <input id="s-mv" type="range" min="0.00" max="0.35" step="0.01" value="0.15" oninput="l('l-mv',this.value)">
    </div>
    <div class="slider-row">
      <label><span>Left Bezel Padding (px)</span><strong id="l-pl">19</strong></label>
      <input id="s-pl" type="range" min="0" max="36" step="1" value="19" oninput="l('l-pl',this.value)">
    </div>
    <div class="slider-row">
      <label><span>Quiz Countdown (sec)</span><strong id="l-to">10</strong></label>
      <input id="s-to" type="range" min="5" max="15" step="1" value="10" oninput="l('l-to',this.value)">
    </div>
    <button class="primary full" style="width:100%" onclick="applyTuning()">Apply &amp; Save Tuning</button>
  </section>

  <section class="card">
    <h2>Today's Stats &amp; Quick FAQ</h2>
    <div class="kv"><span class="muted">Visitors / Completed</span><strong id="v-stats">0 / 0</strong></div>
    <div class="kv"><span class="muted">KB Entries</span><strong id="v-kb">0</strong></div>
    <div class="kv"><span class="muted">Auto-Learn Queue</span><strong id="v-lq">0 pending / 0 learned</strong></div>
    <div class="kv"><span class="muted">Gemini Trainer</span><strong id="v-tr">0 / 24 today</strong></div>
    <div style="display:flex;gap:6px;margin-top:6px">
      <button class="primary" style="flex:1" onclick="ctrl('sync_learn')">Sync Queue</button>
      <button class="teal" style="flex:1" onclick="ctrl('train_now')">Train Now</button>
      <button id="btn-tr" onclick="ctrl('toggle_trainer')">Auto: ON</button>
    </div>
    <h2 style="margin-top:12px">Add Bangla Q&amp;A (knowledge.yaml)</h2>
    <input id="fq-id" type="text" placeholder="Short ID (e.g. cj_booth_floor)">
    <input id="fq-q" type="text" placeholder="Question in Bangla">
    <textarea id="fq-a" rows="2" placeholder="Spoken Bangla answer"></textarea>
    <button class="teal" style="width:100%" onclick="addFaq()">Add Entry to knowledge.yaml</button>
    <div id="faq-list" class="faq-list"></div>
  </section>
</div>
<div id="toast" class="toast"></div>

<script>
const $=id=>document.getElementById(id);
const l=(id,v)=>{$(id).textContent=v};
let tuningLoaded=false;
$('pin-in').value=localStorage.getItem('mitu_pin')||'';
function savePin(){localStorage.setItem('mitu_pin',$('pin-in').value.trim());toast('PIN saved');}
function pinHdr(){return {'Content-Type':'application/json','X-Mitu-Pin':localStorage.getItem('mitu_pin')||$('pin-in').value.trim()};}
function toast(msg){const t=$('toast');t.textContent=msg;t.classList.add('show');setTimeout(()=>t.classList.remove('show'),2000);}

async function ctrl(action){
  const r=await fetch('/api/control',{method:'POST',headers:pinHdr(),body:JSON.stringify({action})});
  const d=await r.json();
  toast(r.ok?(d.message||'OK'):(d.error||'PIN required'));
  poll();
}
async function applyTuning(){
  const body={
    voice_gain:parseFloat($('s-vg').value),
    music_volume:parseFloat($('s-mv').value),
    padding_left:parseInt($('s-pl').value,10),
    silence_timeout_sec:parseFloat($('s-to').value)
  };
  const r=await fetch('/api/tuning',{method:'POST',headers:pinHdr(),body:JSON.stringify(body)});
  const d=await r.json();
  toast(r.ok?'Tuning saved!':(d.error||'PIN required'));
}
async function addFaq(){
  const body={id:$('fq-id').value.trim(),question:$('fq-q').value.trim(),answer:$('fq-a').value.trim()};
  const r=await fetch('/api/faq',{method:'POST',headers:pinHdr(),body:JSON.stringify(body)});
  const d=await r.json();
  toast(r.ok?'FAQ added!':(d.error||'Error'));
  if(r.ok){$('fq-id').value='';$('fq-q').value='';$('fq-a').value='';loadFaq();}
}
async function loadFaq(){
  const r=await fetch('/api/faq');
  if(!r.ok)return;
  const d=await r.json();
  $('v-kb').textContent=d.entries.length;
  $('faq-list').innerHTML=d.entries.slice(-8).reverse().map(e=>`<div class="faq-item"><strong>${e.id}</strong>: ${(e.questions||[])[0]||''}</div>`).join('');
}
async function poll(){
  try{
    const r=await fetch('/api/status');
    if(!r.ok)return;
    const d=await r.json();
    $('st-badge').textContent=d.paused?'PAUSED':d.state;
    $('v-state').textContent=(d.paused?'PAUSED':d.state)+' ('+(d.mode==='quiz_first'?'Quiz-First':'Chat-First')+')';
    $('btn-m-chat').className=d.mode!=='quiz_first'?'primary':'';
    $('btn-m-quiz').className=d.mode==='quiz_first'?'primary':'';
    $('v-heard').textContent=d.last_transcript||'—';
    const hw=d.hardware||{};
    $('v-hw').innerHTML=`<span class="pill ${hw.camera_ok?'ok':'err'}">CAM</span> <span class="pill ${hw.mic_ok?'ok':'err'}">MIC</span> <span class="pill ${hw.speaker_ok?'ok':'err'}">SPK</span>`;
    const h=d.health||{};
    $('v-sys').textContent=`${h.cpu_temp_c!=null?h.cpu_temp_c.toFixed(1)+'°C':'n/a'} / ${h.rss_mb!=null?h.rss_mb.toFixed(0)+' MB':'n/a'}`;
    $('v-up').textContent=`${Math.floor((h.uptime_sec||0)/60)}m / ${h.rounds_done||0}`;
    const st=d.stats||{};
    $('v-stats').textContent=`${st.visitors_today||0} / ${st.completed_today||0}`;
    const lq=d.learning||{};
    $('v-lq').textContent=`${lq.pending||0} pending / ${lq.learned||0} learned (${lq.status||'idle'})`;
    const tr=d.trainer||{};
    $('v-tr').textContent=`${tr.trained_today||0} / ${tr.daily_cap||24} today (${tr.status||'idle'})`;
    $('btn-tr').textContent=tr.enabled?'Auto: ON':'Auto: OFF';
    $('btn-pause').textContent=d.paused?'Resume':'Pause';
    $('btn-music').textContent=d.music_enabled?'Music: ON':'Music: OFF';
    if(!tuningLoaded && d.tuning){
      tuningLoaded=true;
      $('s-vg').value=d.tuning.voice_gain;$('l-vg').textContent=d.tuning.voice_gain;
      $('s-mv').value=d.tuning.music_volume;$('l-mv').textContent=d.tuning.music_volume;
      $('s-pl').value=d.tuning.padding_left;$('l-pl').textContent=d.tuning.padding_left;
      $('s-to').value=d.tuning.silence_timeout_sec;$('l-to').textContent=d.tuning.silence_timeout_sec;
    }
  }catch(e){}
}
poll();loadFaq();setInterval(poll,1500);
</script>
</body>
</html>
"""


class StaffDashboardServer:
    """Offline aiohttp web server running in a background daemon thread."""

    def __init__(
        self,
        get_status_fn: Callable[[], Dict[str, Any]],
        on_control_fn: Callable[[str], Dict[str, Any]],
        on_tuning_fn: Callable[[Dict[str, Any]], Dict[str, Any]],
        kb_path: Path = ROOT / "knowledge.yaml",
        host: str = "0.0.0.0",
        port: int = 8080,
        pin: Optional[str] = None,
    ) -> None:
        self.get_status_fn = get_status_fn
        self.on_control_fn = on_control_fn
        self.on_tuning_fn = on_tuning_fn
        self.kb_path = Path(kb_path)
        self.host = host
        self.port = int(port)
        self.pin = pin if pin is not None else load_dashboard_pin()

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event: Optional[asyncio.Event] = None
        self._ready = threading.Event()

    def _check_pin(self, request: web.Request) -> bool:
        got = request.headers.get("X-Mitu-Pin", "").strip()
        return bool(self.pin) and got == self.pin

    def build_app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/", self._handle_index)
        app.router.add_get("/api/status", self._handle_status)
        app.router.add_post("/api/control", self._handle_control)
        app.router.add_post("/api/tuning", self._handle_tuning)
        app.router.add_get("/api/faq", self._handle_faq_get)
        app.router.add_post("/api/faq", self._handle_faq_post)
        return app

    async def _handle_index(self, request: web.Request) -> web.Response:
        return web.Response(text=DASHBOARD_HTML, content_type="text/html")

    async def _handle_status(self, request: web.Request) -> web.Response:
        return web.json_response(self.get_status_fn())

    async def _handle_control(self, request: web.Request) -> web.Response:
        if not self._check_pin(request):
            return web.json_response({"error": "Invalid staff PIN"}, status=401)
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)
        action = str(body.get("action", "")).strip()
        if not action:
            return web.json_response({"error": "Missing action"}, status=400)
        res = self.on_control_fn(action)
        return web.json_response(res)

    async def _handle_tuning(self, request: web.Request) -> web.Response:
        if not self._check_pin(request):
            return web.json_response({"error": "Invalid staff PIN"}, status=401)
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)
        res = self.on_tuning_fn(body)
        return web.json_response(res)

    async def _handle_faq_get(self, request: web.Request) -> web.Response:
        entries: List[Dict[str, Any]] = []
        if self.kb_path.exists():
            data = yaml.safe_load(self.kb_path.read_text(encoding="utf-8")) or {}
            entries = list(data.get("entries", []))
        return web.json_response({"entries": entries})

    async def _handle_faq_post(self, request: web.Request) -> web.Response:
        if not self._check_pin(request):
            return web.json_response({"error": "Invalid staff PIN"}, status=401)
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"error": "Invalid JSON"}, status=400)

        raw_id = str(body.get("id", "")).strip()
        q = str(body.get("question", "")).strip()
        a = str(body.get("answer", "")).strip()
        if not raw_id or not q or not a:
            return web.json_response({"error": "id, question, and answer are required"}, status=400)
        eid = re.sub(r"[^a-z0-9_]+", "_", raw_id.lower()).strip("_")
        if not eid:
            return web.json_response({"error": "Invalid entry id"}, status=400)

        data = yaml.safe_load(self.kb_path.read_text(encoding="utf-8")) if self.kb_path.exists() else {"entries": [], "fallbacks": []}
        entries = list(data.get("entries", []))
        if any(e.get("id") == eid for e in entries):
            return web.json_response({"error": f"Entry '{eid}' already exists"}, status=409)

        new_entry = {
            "id": eid,
            "category": str(body.get("category", "custom")).strip() or "custom",
            "questions": [q],
            "keywords": [w for w in q.split() if len(w) >= 3][:4],
            "answer": a,
        }
        entries.append(new_entry)
        data["entries"] = entries
        self.kb_path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return web.json_response({"ok": True, "entry": new_entry})

    def _run_thread(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._stop_event = asyncio.Event()
        try:
            loop.run_until_complete(self._serve())
        except Exception as e:
            log.warning("Dashboard server stopped with error: %s", e)
        finally:
            self._ready.set()
            loop.close()

    async def _serve(self) -> None:
        app = self.build_app()
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, self.host, self.port)
        await site.start()
        log.info("Offline Staff Dashboard listening on http://%s:%d", self.host, self.port)
        self._ready.set()
        assert self._stop_event is not None
        await self._stop_event.wait()
        await runner.cleanup()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._ready.clear()
        self._thread = threading.Thread(target=self._run_thread, name="MituDashboard", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=3.0)

    def stop(self) -> None:
        if self._loop is not None and self._stop_event is not None:
            try:
                self._loop.call_soon_threadsafe(self._stop_event.set)
            except RuntimeError:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
