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
<title>Mitu Bot v2 — Creative Juniors Control Center</title>
<style>
  :root{
    --bg:#0b0816;--bg2:#120d24;--card:#18122d;--card2:#20183a;--border:#312456;
    --accent:#943ee8;--accent2:#b26cff;--teal:#00b8cc;--ok:#22c55e;--warn:#f59e0b;--err:#ef4444;
    --txt:#f6f3ff;--muted:#a499c7;--radius:14px;
  }
  *{box-sizing:border-box}
  body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--txt);min-height:100vh;display:flex;flex-direction:column}
  .topbar{position:sticky;top:0;z-index:20;background:rgba(15,10,30,.94);backdrop-filter:blur(8px);border-bottom:1px solid var(--border);padding:10px 16px;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px}
  .brand{display:flex;align-items:center;gap:10px}
  .brand-dot{width:11px;height:11px;border-radius:50%;background:var(--ok);box-shadow:0 0 10px var(--ok)}
  .brand-dot.paused{background:var(--warn);box-shadow:0 0 10px var(--warn)}
  .brand-dot.off{background:var(--err);box-shadow:0 0 10px var(--err)}
  .brand h1{margin:0;font-size:1.05rem;font-weight:800;letter-spacing:.2px}
  .brand small{display:block;font-size:.72rem;color:var(--muted)}
  .top-pills{display:flex;flex-wrap:wrap;align-items:center;gap:6px}
  .pill{padding:4px 10px;border-radius:999px;font-size:.75rem;font-weight:700;background:#271d46;color:#dfd0ff;border:1px solid #3a2b66;white-space:nowrap}
  .pill.ok{background:#103520;color:#86efac;border-color:#1e633b}
  .pill.err{background:#42151b;color:#fca5a5;border-color:#7f1d1d}
  .pill.warn{background:#422c0c;color:#fcd34d;border-color:#784f14}
  .pill.teal{background:#0c3b42;color:#67e8f9;border-color:#155e69}
  .pin-bar{display:flex;gap:6px;align-items:center}
  .pin-bar input{width:88px;padding:6px 8px;border-radius:8px;border:1px solid var(--border);background:var(--bg2);color:var(--txt);font-size:.82rem;margin:0}
  .layout{display:flex;flex:1;max-width:1280px;width:100%;margin:0 auto}
  .sidebar{width:210px;flex-shrink:0;border-right:1px solid var(--border);padding:14px 10px;display:flex;flex-direction:column;gap:6px;background:var(--bg2)}
  .nav-btn{width:100%;text-align:left;padding:10px 12px;border-radius:10px;border:1px solid transparent;background:transparent;color:var(--muted);font-weight:600;font-size:.88rem;cursor:pointer;display:flex;align-items:center;gap:8px;transition:.15s}
  .nav-btn:hover{background:#21183c;color:var(--txt)}
  .nav-btn.active{background:linear-gradient(135deg,#4f2185,#2f195c);color:#fff;border-color:#7a44c4}
  .main{flex:1;padding:16px;min-width:0}
  .tab{display:none}.tab.active{display:block}
  .kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-bottom:14px}
  .kpi{background:var(--card);border:1px solid var(--border);border-radius:var(--radius);padding:12px 14px}
  .kpi .k-lbl{font-size:.74rem;color:var(--muted);text-transform:uppercase;letter-spacing:.5px}
  .kpi .k-val{font-size:1.35rem;font-weight:800;margin-top:4px;color:#fff}
  .kpi .k-sub{font-size:.76rem;color:var(--muted);margin-top:2px}
  .heard-banner{background:linear-gradient(135deg,#211640,#17102c);border:1px solid #48327c;border-radius:var(--radius);padding:12px 16px;margin-bottom:14px;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
  .heard-banner .lbl{font-size:.75rem;color:var(--muted);text-transform:uppercase;letter-spacing:.5px}
  .heard-banner .txt{font-size:1.1rem;font-weight:700;color:#fff;margin-top:2px}
  .grid-2{display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:14px}
  .card{background:var(--card);border:1px solid var(--border);border-radius:var(--radius);padding:14px 16px;margin-bottom:14px}
  .card h2{margin:0 0 12px;font-size:.95rem;color:#e3ccff;display:flex;justify-content:space-between;align-items:center}
  .btns{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
  .btns-2{display:grid;grid-template-columns:repeat(2,1fr);gap:8px}
  .btns-5{display:grid;grid-template-columns:repeat(auto-fit,minmax(108px,1fr));gap:8px}
  button{background:#271c48;color:var(--txt);border:1px solid #3c2c6b;border-radius:10px;padding:10px 10px;font-weight:600;cursor:pointer;font-size:.84rem;transition:.12s}
  button:hover{filter:brightness(1.12)}
  button:active{transform:scale(.97)}
  button.primary{background:var(--accent);border-color:var(--accent2);color:#fff}
  button.teal{background:#0e5e68;border-color:var(--teal);color:#fff}
  button.danger{background:#661a24;border-color:var(--err);color:#fff}
  button.ok{background:#155e34;border-color:var(--ok);color:#fff}
  button.sm{padding:6px 10px;font-size:.78rem}
  .swatch-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}
  .swatch{display:flex;align-items:center;gap:10px;padding:10px 12px;border-radius:12px;background:var(--bg2);border:2px solid var(--border);cursor:pointer;color:var(--txt);font-weight:700;font-size:.85rem}
  .swatch.active{border-color:#fff;background:#261b48}
  .swatch-dot{width:22px;height:22px;border-radius:50%;flex-shrink:0;border:2px solid rgba(255,255,255,.35)}
  .kv{display:flex;justify-content:space-between;align-items:center;padding:7px 0;border-bottom:1px solid #251c42;font-size:.86rem}
  .kv:last-child{border-bottom:none}
  .muted{color:var(--muted)}
  .slider-row{margin:12px 0}
  .slider-row label{display:flex;justify-content:space-between;font-size:.84rem;margin-bottom:5px}
  input[type=range]{width:100%;accent-color:var(--accent);cursor:pointer}
  input[type=text],input[type=password],textarea{width:100%;background:var(--bg2);color:var(--txt);border:1px solid var(--border);border-radius:9px;padding:9px 10px;font-size:.88rem;margin-bottom:8px;font-family:inherit}
  .prog-bg{height:8px;background:#261d44;border-radius:999px;overflow:hidden;margin:8px 0}
  .prog-fill{height:100%;background:linear-gradient(90deg,var(--accent),var(--teal));width:0%;transition:width .3s}
  .list-box{max-height:240px;overflow-y:auto;border:1px solid #261d44;border-radius:10px;padding:6px 10px;background:var(--bg2)}
  .list-item{padding:7px 0;border-bottom:1px solid #22193d;font-size:.83rem}
  .list-item:last-child{border-bottom:none}
  .log-box{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:.78rem;line-height:1.45;background:#080611;border:1px solid var(--border);border-radius:10px;padding:12px;height:420px;overflow-y:auto;color:#d6cdf0;white-space:pre-wrap;word-break:break-word}
  .lb-row{display:flex;justify-content:space-between;align-items:center;padding:7px 10px;border-radius:8px;background:var(--bg2);margin-bottom:6px;font-size:.86rem}
  .toast{position:fixed;bottom:18px;right:18px;background:var(--accent);color:#fff;padding:10px 16px;border-radius:10px;font-size:.86rem;font-weight:600;box-shadow:0 8px 24px rgba(0,0,0,.45);opacity:0;transform:translateY(8px);transition:.2s;pointer-events:none;z-index:50}
  .toast.show{opacity:1;transform:translateY(0)}
  @media(max-width:760px){
    .layout{flex-direction:column}
    .sidebar{width:100%;flex-direction:row;overflow-x:auto;border-right:none;border-bottom:1px solid var(--border);padding:8px}
    .nav-btn{width:auto;white-space:nowrap;padding:8px 12px;font-size:.82rem}
  }
</style>
</head>
<body>
<header class="topbar">
  <div class="brand">
    <div id="live-dot" class="brand-dot"></div>
    <div>
      <h1>Mitu Bot v2 <span style="font-weight:500;color:var(--muted)">Control Center</span></h1>
      <small>Creative Juniors Offline Exhibition Suite</small>
    </div>
  </div>
  <div class="top-pills">
    <span id="p-state" class="pill">IDLE</span>
    <span id="p-eye" class="pill teal">eye: idle</span>
    <span id="p-hw"></span>
    <span id="p-sys" class="pill">--°C</span>
  </div>
  <div class="pin-bar">
    <input id="pin-in" type="password" placeholder="Staff PIN" aria-label="Staff PIN">
    <button class="primary sm" onclick="savePin()">Unlock</button>
  </div>
</header>

<div class="layout">
  <nav class="sidebar">
    <button class="nav-btn active" data-tab="overview" onclick="openTab('overview',this)">Overview &amp; Pad</button>
    <button class="nav-btn" data-tab="face" onclick="openTab('face',this)">Face &amp; Themes</button>
    <button class="nav-btn" data-tab="brain" onclick="openTab('brain',this)">AI Brain &amp; FAQ</button>
    <button class="nav-btn" data-tab="tuning" onclick="openTab('tuning',this)">Tuning &amp; Health</button>
    <button class="nav-btn" data-tab="logs" onclick="openTab('logs',this)">Live Logs</button>
  </nav>

  <main class="main">
    <!-- TAB 1: OVERVIEW & CONTROLS -->
    <section id="tab-overview" class="tab active">
      <div class="kpi-grid">
        <div class="kpi"><div class="k-lbl">Visitors Today</div><div id="k-vis" class="k-val">0</div><div id="k-comp" class="k-sub">0 quizzes completed</div></div>
        <div class="kpi"><div class="k-lbl">Avg Quiz Score</div><div id="k-avg" class="k-val">—</div><div id="k-rnd" class="k-sub">0 rounds done</div></div>
        <div class="kpi"><div class="k-lbl">Offline Brain</div><div id="k-kb" class="k-val">0</div><div id="k-phr" class="k-sub">0 indexed phrasings</div></div>
        <div class="kpi"><div class="k-lbl">Uptime &amp; Mode</div><div id="k-up" class="k-val">0m</div><div id="k-mode" class="k-sub">Chat-First</div></div>
      </div>

      <div class="heard-banner">
        <div>
          <div class="lbl">Last Heard (Offline Bangla ASR)</div>
          <div id="v-heard" class="txt">—</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button id="btn-m-chat" class="primary sm" onclick="ctrl('mode_chat_first')">Mode: Chat-First</button>
          <button id="btn-m-quiz" class="sm" onclick="ctrl('mode_quiz_first')">Mode: Quiz-First</button>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <h2>Session &amp; Exhibition Controls</h2>
          <div class="btns" style="margin-bottom:10px">
            <button class="primary" onclick="ctrl('start_chat')">Start Chat</button>
            <button class="teal" onclick="ctrl('start_solo')">Solo Quiz</button>
            <button class="teal" onclick="ctrl('start_battle')">2P Battle</button>
            <button onclick="ctrl('attract')">Attract</button>
            <button id="btn-pause" onclick="ctrl('toggle_pause')">Pause</button>
            <button id="btn-music" onclick="ctrl('toggle_music')">Music</button>
          </div>
          <h2 style="margin-top:14px">Mini-Games &amp; Booth Features</h2>
          <div class="btns" style="margin-bottom:10px">
            <button class="primary" onclick="ctrl('start_math')">Rapid Math</button>
            <button class="teal" onclick="ctrl('start_riddle')">Riddle Battle</button>
            <button class="ok" onclick="ctrl('start_story')">Story Mode</button>
            <button onclick="ctrl('promo_now')">Promo Now</button>
            <button id="btn-promo" onclick="ctrl('toggle_promo')">Promo: OFF</button>
            <button id="btn-wave" onclick="ctrl('toggle_wave')">Wave: ON</button>
            <button id="btn-video-mode" style="grid-column:span 3;background:#2e2254;border-color:#8b5cf6" onclick="ctrl('toggle_pause')">🎬 Pause Auto-Speak (Video Mode: OFF)</button>
            <button class="primary" style="grid-column:span 3;background:linear-gradient(135deg,#943ee8,#ec7218);border-color:#ffb347" onclick="ctrl('cit_19_speech')">🎉 CIT 18th Anniversary Speech (১৮ বছর পূর্তি)</button>
            <button class="primary" style="grid-column:span 3;background:linear-gradient(135deg,#00b8cc,#943ee8);border-color:#7dd3fc" onclick="ctrl('cit_19_short')">🎂 CIT 19th Short Wish (ছোট শুভেচ্ছা)</button>
            <button class="danger" style="grid-column:span 3" onclick="confirmPoweroff(this)">⏻ Safe Power Off Pi</button>
          </div>
          <h2 style="margin-top:14px">Staff Quiz Backup Keypad</h2>
          <div class="btns">
            <button onclick="ctrl('answer_1')">Option 1</button>
            <button onclick="ctrl('answer_2')">Option 2</button>
            <button onclick="ctrl('answer_3')">Option 3</button>
            <button class="ok" onclick="ctrl('yes')">Yes</button>
            <button onclick="ctrl('no')">No</button>
            <button class="danger" onclick="ctrl('reset')">Reset Idle</button>
          </div>
        </div>

        <div class="card">
          <h2>Today's Top-5 Leaderboard <button class="danger sm" onclick="ctrl('reset_leaderboard')">Clear</button></h2>
          <div id="lb-list"><div class="muted" style="font-size:.85rem">No scores recorded yet today.</div></div>
        </div>
      </div>
    </section>

    <!-- TAB 2: FACE & THEMES -->
    <section id="tab-face" class="tab">
      <div class="card">
        <h2>Live 2D Eye Color Theme (Saved to config.yaml)</h2>
        <div id="swatch-grid" class="swatch-grid"></div>
      </div>
      <div class="card">
        <h2>Live Expression Studio (Instant 3.5" Screen Preview)</h2>
        <div class="btns-5">
          <button onclick="ctrl('expr:idle')">Idle</button>
          <button onclick="ctrl('expr:greeting')">Greeting</button>
          <button class="primary" onclick="ctrl('expr:love')">Love Eyes</button>
          <button class="teal" onclick="ctrl('expr:cool')">Cool Shades</button>
          <button onclick="ctrl('expr:sleepy')">Sleepy Zzz</button>
          <button onclick="ctrl('expr:confused')">Confused ?</button>
          <button class="ok" onclick="ctrl('expr:excited')">Star Excited</button>
          <button onclick="ctrl('expr:speaking')">Speaking</button>
          <button onclick="ctrl('expr:listening')">Listening</button>
          <button onclick="ctrl('expr:chat_thinking')">Thinking</button>
          <button onclick="ctrl('expr:attract')">Attract</button>
          <button onclick="ctrl('expr:bye')">Bye Wink</button>
        </div>
      </div>
    </section>

    <!-- TAB 3: AI BRAIN, LEARNING & FAQ -->
    <section id="tab-brain" class="tab">
      <div class="grid-2">
        <div class="card">
          <h2>Self-Learning Unknown Queue</h2>
          <div class="kv"><span class="muted">Queue Status</span><strong id="v-lq">0 pending / 0 learned</strong></div>
          <div style="margin:10px 0"><button class="primary" style="width:100%" onclick="ctrl('sync_learn')">Sync &amp; Learn Pending Questions (Gemini)</button></div>
          <div class="muted" style="font-size:.78rem;margin-bottom:6px">Waiting in offline queue:</div>
          <div id="pending-list" class="list-box"><div class="muted">Queue is empty.</div></div>
        </div>

        <div class="card">
          <h2>Autonomous Bangla Conversation Trainer</h2>
          <div class="kv"><span class="muted">Daily Progress</span><strong id="v-tr">0 / 24 today</strong></div>
          <div class="prog-bg"><div id="tr-bar" class="prog-fill"></div></div>
          <div class="kv"><span class="muted">Status</span><span id="v-tr-st">idle</span></div>
          <div class="btns-2" style="margin-top:10px">
            <button class="teal" onclick="ctrl('train_now')">Train Now (3 Topics)</button>
            <button id="btn-tr" onclick="ctrl('toggle_trainer')">Auto: ON</button>
          </div>
        </div>
      </div>

      <div class="card">
        <h2>Knowledge Base &amp; Quick Bangla Q&amp;A Editor <span id="v-kb-badge" class="pill">0 entries</span></h2>
        <div class="grid-2">
          <div>
            <input id="fq-id" type="text" placeholder="Short ID (e.g. cj_booth_floor)">
            <input id="fq-q" type="text" placeholder="Visitor question in Bangla">
            <textarea id="fq-a" rows="3" placeholder="Natural spoken Bangla answer"></textarea>
            <button class="teal" style="width:100%" onclick="addFaq()">Add Entry to knowledge.yaml</button>
          </div>
          <div>
            <input id="fq-search" type="text" placeholder="Search knowledge.yaml entries..." oninput="renderFaq()">
            <div id="faq-list" class="list-box" style="max-height:200px"></div>
          </div>
        </div>
      </div>
    </section>

    <!-- TAB 4: TUNING & HEALTH -->
    <section id="tab-tuning" class="tab">
      <div class="grid-2">
        <div class="card">
          <h2>Audio &amp; Display Live Tuning</h2>
          <div class="slider-row">
            <label><span>Voice Gain (USB-safe max 1.45)</span><strong id="l-vg">1.40</strong></label>
            <input id="s-vg" type="range" min="0.60" max="1.45" step="0.05" value="1.40" oninput="l('l-vg',this.value)">
          </div>
          <div class="slider-row">
            <label><span>Background Music Volume</span><strong id="l-mv">0.30</strong></label>
            <input id="s-mv" type="range" min="0.00" max="0.35" step="0.01" value="0.30" oninput="l('l-mv',this.value)">
          </div>
          <div class="slider-row">
            <label><span>Left Bezel Padding (px)</span><strong id="l-pl">22</strong></label>
            <input id="s-pl" type="range" min="0" max="36" step="1" value="22" oninput="l('l-pl',this.value)">
          </div>
          <div class="slider-row">
            <label><span>Quiz Countdown Timer (sec)</span><strong id="l-to">10</strong></label>
            <input id="s-to" type="range" min="5" max="15" step="1" value="10" oninput="l('l-to',this.value)">
          </div>
          <button class="primary" style="width:100%;margin-top:6px" onclick="applyTuning()">Apply &amp; Save to config.yaml</button>
        </div>

        <div class="card">
          <h2>Hardware &amp; System Diagnostics</h2>
          <div class="kv"><span class="muted">USB Camera (C270)</span><strong id="d-cam">—</strong></div>
          <div class="kv"><span class="muted">Microphone Stream</span><strong id="d-mic">—</strong></div>
          <div class="kv"><span class="muted">3.5mm Speaker Output</span><strong id="d-spk">—</strong></div>
          <div class="kv"><span class="muted">Pi 4 CPU Temperature</span><strong id="d-temp">—</strong></div>
          <div class="kv"><span class="muted">Mitu Process RAM (RSS)</span><strong id="d-rss">—</strong></div>
          <div class="kv"><span class="muted">Service Uptime</span><strong id="d-up">—</strong></div>
          <button class="danger" style="width:100%;margin-top:12px" onclick="confirmPoweroff(this)">⏻ Safe Power Off Raspberry Pi</button>
        </div>
      </div>
    </section>

    <!-- TAB 5: LIVE LOGS -->
    <section id="tab-logs" class="tab">
      <div class="card">
        <h2>Live Mitu Activity Feed <button id="btn-log-lock" class="sm" onclick="toggleLogScroll()">Auto-Scroll: ON</button></h2>
        <div id="log-box" class="log-box">Waiting for live events...</div>
      </div>
    </section>
  </main>
</div>

<div id="toast" class="toast"></div>

<script>
const $=id=>document.getElementById(id);
const l=(id,v)=>{$(id).textContent=v};
let tuningLoaded=false,allFaq=[],logScroll=true;
$('pin-in').value=localStorage.getItem('mitu_pin')||'';
function savePin(){localStorage.setItem('mitu_pin',$('pin-in').value.trim());toast('Staff PIN saved');}
function pinHdr(){return {'Content-Type':'application/json','X-Mitu-Pin':localStorage.getItem('mitu_pin')||$('pin-in').value.trim()};}
function toast(msg,err){const t=$('toast');t.textContent=msg;t.style.background=err?'#b91c1c':'#943ee8';t.classList.add('show');clearTimeout(t._tm);t._tm=setTimeout(()=>t.classList.remove('show'),2400);}
function esc(s){return String(s||'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}

function openTab(name,btn){
  document.querySelectorAll('.tab').forEach(el=>el.classList.remove('active'));
  document.querySelectorAll('.nav-btn').forEach(el=>el.classList.remove('active'));
  $('tab-'+name).classList.add('active');
  if(btn)btn.classList.add('active');
}
function toggleLogScroll(){logScroll=!logScroll;$('btn-log-lock').textContent='Auto-Scroll: '+(logScroll?'ON':'OFF');}

let _poArmed=false,_poTm=null;
function confirmPoweroff(btn){
  if(!_poArmed){
    _poArmed=true;
    if(btn){btn.dataset.orig=btn.textContent;btn.textContent='Tap again within 5s to POWER OFF Pi';}
    toast('Tap Safe Power Off again within 5s to confirm',true);
    clearTimeout(_poTm);
    _poTm=setTimeout(()=>{_poArmed=false;if(btn&&btn.dataset.orig)btn.textContent=btn.dataset.orig;},5000);
    return;
  }
  _poArmed=false;clearTimeout(_poTm);
  if(btn&&btn.dataset.orig)btn.textContent=btn.dataset.orig;
  ctrl('poweroff_pi');
}
async function ctrl(action){
  try{
    const r=await fetch('/api/control',{method:'POST',headers:pinHdr(),body:JSON.stringify({action})});
    const j=await r.json();
    if(!r.ok)return toast(j.error||'PIN required (default 2026)',true);
    toast(j.message||'Done');
    poll();
  }catch(e){toast('Connection error',true);}
}

async function applyTuning(){
  const body={
    voice_gain:parseFloat($('s-vg').value),
    music_volume:parseFloat($('s-mv').value),
    padding_left:parseInt($('s-pl').value,10),
    silence_timeout_sec:parseFloat($('s-to').value)
  };
  const r=await fetch('/api/tuning',{method:'POST',headers:pinHdr(),body:JSON.stringify(body)});
  const j=await r.json();
  if(!r.ok)return toast(j.error||'Failed',true);
  toast('Tuning applied & saved to config.yaml');
}

async function loadFaq(){
  try{
    const r=await fetch('/api/faq');
    const j=await r.json();
    allFaq=j.entries||[];
    $('v-kb-badge').textContent=allFaq.length+' entries';
    renderFaq();
  }catch(e){}
}
function renderFaq(){
  const q=($('fq-search').value||'').trim().toLowerCase();
  const list=q?allFaq.filter(e=>(e.id+' '+(e.questions||[]).join(' ')+' '+e.answer).toLowerCase().includes(q)):allFaq;
  $('faq-list').innerHTML=list.slice(-30).reverse().map(e=>`<div class="list-item"><strong>${esc(e.id)}</strong> <span class="muted">(${esc(e.category||'kb')})</span><br>${esc((e.questions&&e.questions[0])||'')}<br><span class="muted">${esc(e.answer)}</span></div>`).join('')||'<div class="muted">No matching entries.</div>';
}

async function addFaq(){
  const body={id:$('fq-id').value.trim(),question:$('fq-q').value.trim(),answer:$('fq-a').value.trim()};
  const r=await fetch('/api/faq',{method:'POST',headers:pinHdr(),body:JSON.stringify(body)});
  const j=await r.json();
  if(!r.ok)return toast(j.error||'Failed',true);
  $('fq-id').value='';$('fq-q').value='';$('fq-a').value='';
  toast('Added to knowledge.yaml');
  loadFaq();
}

async function poll(){
  try{
    const r=await fetch('/api/status');
    const d=await r.json();
    $('live-dot').className='brand-dot '+(d.paused?'paused':'');
    $('p-state').textContent=d.paused?'MANUAL / VIDEO MODE':(d.state||'IDLE');
    $('p-eye').textContent='eye: '+(d.eye_state||'idle');
    const hw=d.hardware||{};
    $('p-hw').innerHTML=`<span class="pill ${hw.camera_ok?'ok':'err'}">CAM</span> <span class="pill ${hw.mic_ok?'ok':'err'}">MIC</span> <span class="pill ${hw.speaker_ok?'ok':'err'}">SPK</span>`;
    const h=d.health||{};
    const tempTxt=h.cpu_temp_c!=null?h.cpu_temp_c.toFixed(1)+'°C':'n/a';
    $('p-sys').textContent=tempTxt;
    $('p-sys').className='pill '+(h.cpu_temp_c>72?'warn':'ok');

    // KPIs
    const st=d.stats||{};
    $('k-vis').textContent=st.visitors_today||0;
    $('k-comp').textContent=(st.completed_today||0)+' quizzes completed';
    $('k-avg').textContent=st.avg_score!=null?Number(st.avg_score).toFixed(1)+' / 3':'—';
    $('k-rnd').textContent=(h.rounds_done||0)+' rounds since boot';
    const br=d.brain||{};
    $('k-kb').textContent=br.entries||allFaq.length||0;
    $('k-phr').textContent=(br.phrasings||0)+' indexed phrasings';
    const upm=Math.floor((h.uptime_sec||0)/60);
    $('k-up').textContent=upm>=60?Math.floor(upm/60)+'h '+(upm%60)+'m':upm+'m';
    $('k-mode').textContent=d.mode==='quiz_first'?'Quiz-First':'Chat-First';

    $('v-heard').textContent=d.last_transcript||'—';
    $('btn-m-chat').className='sm '+(d.mode!=='quiz_first'?'primary':'');
    $('btn-m-quiz').className='sm '+(d.mode==='quiz_first'?'primary':'');
    $('btn-pause').textContent=d.paused?'Resume Auto':'Pause Auto';
    const vm=$('btn-video-mode');
    if(vm){
      vm.textContent=d.paused?'🎬 Auto-Speak PAUSED — Manual Video Mode ON (Tap to Resume)':'🎬 Pause Auto-Speak (Video Mode: OFF)';
      vm.style.background=d.paused?'#b45309':'#2e2254';
      vm.style.borderColor=d.paused?'#fbbf24':'#8b5cf6';
    }
    $('btn-music').textContent=d.music_enabled?'Music: ON':'Music: OFF';
    const bth=d.booth||{};
    if($('btn-promo'))$('btn-promo').textContent=bth.promo_enabled?'Promo: ON':'Promo: OFF';
    if($('btn-wave'))$('btn-wave').textContent=bth.wave_enabled!==false?'Wave: ON':'Wave: OFF';

    // Leaderboard
    const lb=st.leaderboard||[];
    const medals=['🥇','🥈','🥉','4.','5.'];
    $('lb-list').innerHTML=lb.length?lb.map((row,i)=>`<div class="lb-row"><span>${medals[i]||((i+1)+'.')} <strong>${esc(row[0]||row.name||'Visitor')}</strong></span><span class="pill ok">${esc(row[1]!=null?row[1]:row.score)} / 3</span></div>`).join(''):'<div class="muted" style="font-size:.85rem">No scores recorded yet today.</div>';

    // Theme swatches
    const themes=d.themes||[];
    if(themes.length){
      $('swatch-grid').innerHTML=themes.map(t=>`<button class="swatch ${d.theme===t.id?'active':''}" onclick="ctrl('set_theme:${t.id}')"><span class="swatch-dot" style="background:${t.hex}"></span><span>${esc(t.label)}</span></button>`).join('');
    }

    // Queue & Trainer
    const lq=d.learning||{};
    $('v-lq').textContent=`${lq.pending||0} pending / ${lq.learned||0} learned (${lq.status||'idle'})`;
    const pq=d.pending_questions||[];
    $('pending-list').innerHTML=pq.length?pq.map((q,i)=>`<div class="list-item">${i+1}. ${esc(q)}</div>`).join(''):'<div class="muted">No pending unknown questions.</div>';
    const tr=d.trainer||{};
    const cap=tr.daily_cap||24,done=tr.trained_today||0;
    $('v-tr').textContent=`${done} / ${cap} today`;
    $('v-tr-st').textContent=tr.status||'idle';
    $('tr-bar').style.width=Math.min(100,Math.round((done/cap)*100))+'%';
    $('btn-tr').textContent=tr.enabled?'Auto-Trainer: ON':'Auto-Trainer: OFF';

    // Diagnostics
    $('d-cam').textContent=hw.camera_ok?'Connected (OK)':'Offline';
    $('d-mic').textContent=hw.mic_ok?'Streaming (OK)':'Inactive';
    $('d-spk').textContent=hw.speaker_ok?'Ready (OK)':'Error';
    $('d-temp').textContent=tempTxt;
    $('d-rss').textContent=h.rss_mb!=null?h.rss_mb.toFixed(0)+' MB':'n/a';
    $('d-up').textContent=$('k-up').textContent;

    // Live Logs
    const logs=d.recent_logs||[];
    if(logs.length){
      const box=$('log-box');
      box.textContent=logs.join(String.fromCharCode(10));
      if(logScroll)box.scrollTop=box.scrollHeight;
    }

    if(!tuningLoaded && d.tuning){
      tuningLoaded=true;
      $('s-vg').value=d.tuning.voice_gain;$('l-vg').textContent=d.tuning.voice_gain;
      $('s-mv').value=d.tuning.music_volume;$('l-mv').textContent=d.tuning.music_volume;
      $('s-pl').value=d.tuning.padding_left;$('l-pl').textContent=d.tuning.padding_left;
      $('s-to').value=d.tuning.silence_timeout_sec;$('l-to').textContent=d.tuning.silence_timeout_sec;
    }
  }catch(e){$('live-dot').className='brand-dot off';}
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
