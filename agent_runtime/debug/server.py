"""Lightweight debug dashboard served via stdlib http.server.

Start with ``start_debug_server(memory_repository)`` — it spawns a daemon
thread so it doesn't block the main stdin/stdout loop.
"""
from __future__ import annotations

import json
import threading
from dataclasses import asdict
from datetime import datetime
from functools import partial
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent_runtime.memory.repository import SqliteMemoryRepository

DEFAULT_PORT = 19815
DEFAULT_SESSION = "default-session"


# ---------------------------------------------------------------------------
# JSON helpers
# ---------------------------------------------------------------------------

def _json_serial(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    return str(obj)


def _json_response(data) -> bytes:
    return json.dumps(data, ensure_ascii=False, default=_json_serial, indent=2).encode("utf-8")


# ---------------------------------------------------------------------------
# Data queries
# ---------------------------------------------------------------------------

def _build_snapshot(repo: "SqliteMemoryRepository", session_id: str) -> dict:
    snapshot = repo.load_snapshot(session_id)
    facts = repo.fact_repo.get_active_facts(session_id)
    episodes = repo.episode_repo.get_recent_episodes(session_id, limit=20)
    visual_obs = repo.visual_obs_repo.get_recent(session_id, limit=30)
    profile = repo.profile_repo.load(session_id)
    app_stats = repo.visual_obs_repo.get_app_usage_stats(session_id, days=7)

    return {
        "session_id": session_id,
        "queried_at": datetime.now().isoformat(),
        "emotion_state": snapshot.get("emotion_state", {}),
        "current_episode_id": snapshot.get("current_episode_id", ""),
        "facts": [
            {
                "key": f.fact_key,
                "value": f.fact_value,
                "confidence": round(f.confidence, 3),
                "mentioned_count": f.mentioned_count,
                "last_mentioned": f.last_mentioned_at,
                "first_seen": f.first_seen_at,
            }
            for f in facts
        ],
        "episodes": [
            {
                "id": e.id[:16] + "...",
                "started_at": e.started_at,
                "summary": e.summary,
                "turn_count": e.turn_count,
                "is_active": e.is_active,
                "last_affect_tag": e.last_affect_tag,
            }
            for e in episodes
        ],
        "visual_observations": [
            {
                "observed_at": v.observed_at,
                "screen_type": v.screen_type,
                "active_app": v.active_app,
                "detected_focus": v.detected_focus,
                "likely_user_goal": v.likely_user_goal,
                "summary": v.summary_text,
            }
            for v in visual_obs
        ],
        "app_usage_stats": app_stats,
        "profile": {
            "version": profile.version,
            "derived_at": profile.derived_at,
            "user_traits": profile.user_traits,
            "relationship": profile.relationship,
            "important_events": profile.important_events,
        },
        "recent_turns": snapshot.get("recent_turns", [])[-5:],
    }


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------

class _DebugHandler(BaseHTTPRequestHandler):
    repo: "SqliteMemoryRepository"

    def do_GET(self):
        if self.path == "/" or self.path == "/debug":
            self._serve_html()
        elif self.path.startswith("/api/snapshot"):
            session = self._param("session") or DEFAULT_SESSION
            data = _build_snapshot(self.repo, session)
            self._respond_json(data)
        else:
            self.send_error(404)

    def _param(self, key: str) -> str | None:
        if "?" not in self.path:
            return None
        query = self.path.split("?", 1)[1]
        for part in query.split("&"):
            if "=" in part:
                k, v = part.split("=", 1)
                if k == key:
                    return v
        return None

    def _respond_json(self, data: dict):
        body = _json_response(data)
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_html(self):
        body = _DASHBOARD_HTML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass  # Suppress request logs


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def start_debug_server(
    repo: "SqliteMemoryRepository",
    port: int = DEFAULT_PORT,
) -> threading.Thread:
    """Start the debug dashboard on a daemon thread. Returns the thread."""
    handler = type("Handler", (_DebugHandler,), {"repo": repo})
    server = HTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="debug-dashboard")
    thread.start()
    return thread


# ---------------------------------------------------------------------------
# Embedded HTML dashboard
# ---------------------------------------------------------------------------

_DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Awa Subaru — Memory Dashboard</title>
<style>
  :root {
    --bg: #1a1a1d; --surface: #2a2a2e; --border: #3a3a3e;
    --text: #e8e6e3; --dim: #8a8a8e; --accent: #ff8f6b;
    --green: #6bcf7f; --yellow: #f0c674; --red: #cc6666;
    --font: "SF Mono", "Cascadia Code", "Fira Code", monospace;
  }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body { background: var(--bg); color: var(--text); font-family: var(--font); font-size: 13px; line-height: 1.6; padding: 20px; }
  h1 { font-size: 18px; color: var(--accent); margin-bottom: 4px; }
  .subtitle { color: var(--dim); font-size: 12px; margin-bottom: 20px; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  @media (max-width: 900px) { .grid { grid-template-columns: 1fr; } }
  .card { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 14px; }
  .card-title { font-size: 13px; font-weight: 600; color: var(--accent); margin-bottom: 10px; display: flex; align-items: center; gap: 6px; }
  .card-title .count { background: var(--border); color: var(--dim); font-size: 11px; padding: 1px 6px; border-radius: 10px; }
  .wide { grid-column: 1 / -1; }
  table { width: 100%; border-collapse: collapse; }
  th { text-align: left; color: var(--dim); font-weight: 500; font-size: 11px; text-transform: uppercase; padding: 4px 8px; border-bottom: 1px solid var(--border); }
  td { padding: 5px 8px; border-bottom: 1px solid var(--border); font-size: 12px; max-width: 300px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .conf { display: inline-block; min-width: 40px; text-align: right; }
  .conf-high { color: var(--green); }
  .conf-mid { color: var(--yellow); }
  .conf-low { color: var(--red); }
  .badge { display: inline-block; padding: 1px 6px; border-radius: 4px; font-size: 11px; }
  .badge-active { background: rgba(107,207,127,0.15); color: var(--green); }
  .badge-closed { background: rgba(138,138,142,0.15); color: var(--dim); }
  .emotion-bar { display: flex; gap: 12px; flex-wrap: wrap; }
  .emotion-item { display: flex; flex-direction: column; align-items: center; gap: 2px; }
  .emotion-label { font-size: 10px; color: var(--dim); text-transform: uppercase; }
  .emotion-value { font-size: 16px; font-weight: 600; }
  .trait-group { margin-bottom: 8px; }
  .trait-category { font-size: 11px; color: var(--dim); text-transform: uppercase; margin-bottom: 2px; }
  .trait-item { font-size: 12px; padding: 2px 0; }
  .trait-item span { color: var(--accent); }
  .refresh-btn { background: var(--surface); border: 1px solid var(--border); color: var(--text); padding: 6px 14px; border-radius: 6px; cursor: pointer; font-family: var(--font); font-size: 12px; }
  .refresh-btn:hover { background: var(--border); }
  .auto-label { color: var(--dim); font-size: 11px; margin-left: 8px; }
  .header { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }
  .empty { color: var(--dim); font-style: italic; padding: 10px; }
  .time { color: var(--dim); font-size: 11px; }
</style>
</head>
<body>
<div class="header">
  <div>
    <h1>Awa Subaru Memory Dashboard</h1>
    <div class="subtitle" id="status">Loading...</div>
  </div>
  <button class="refresh-btn" onclick="refresh()">Refresh</button>
  <label class="auto-label"><input type="checkbox" id="autoRefresh" checked> Auto (5s)</label>
</div>

<div class="grid">
  <!-- Emotion State -->
  <div class="card">
    <div class="card-title">Emotion State</div>
    <div class="emotion-bar" id="emotion"></div>
  </div>

  <!-- Profile -->
  <div class="card">
    <div class="card-title">Long-Term Profile</div>
    <div id="profile"></div>
  </div>

  <!-- Facts -->
  <div class="card">
    <div class="card-title">Facts <span class="count" id="factCount">0</span></div>
    <table>
      <thead><tr><th>Key</th><th>Value</th><th>Conf</th><th>Mentions</th><th>Last Seen</th></tr></thead>
      <tbody id="facts"></tbody>
    </table>
  </div>

  <!-- Episodes -->
  <div class="card">
    <div class="card-title">Episodes <span class="count" id="epCount">0</span></div>
    <table>
      <thead><tr><th>Status</th><th>Summary</th><th>Turns</th><th>Mood</th><th>Started</th></tr></thead>
      <tbody id="episodes"></tbody>
    </table>
  </div>

  <!-- Visual Observations -->
  <div class="card wide">
    <div class="card-title">Visual Memory Archive <span class="count" id="visCount">0</span></div>
    <table>
      <thead><tr><th>Time</th><th>App</th><th>Screen Type</th><th>Focus</th><th>Goal</th></tr></thead>
      <tbody id="visual"></tbody>
    </table>
  </div>

  <!-- App Usage Stats -->
  <div class="card">
    <div class="card-title">App Usage (7d)</div>
    <div id="appStats"></div>
  </div>

  <!-- Recent Turns -->
  <div class="card">
    <div class="card-title">Recent Turns</div>
    <div id="turns"></div>
  </div>
</div>

<script>
const API = '/api/snapshot';
let timer = null;

function confClass(c) { return c >= 0.7 ? 'conf-high' : c >= 0.4 ? 'conf-mid' : 'conf-low'; }
function fmtTime(t) { if (!t) return '-'; const d = new Date(t); return d.toLocaleString('zh-CN', {month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}); }
function esc(s) { const d = document.createElement('div'); d.textContent = s; return d.innerHTML; }

async function refresh() {
  try {
    const r = await fetch(API);
    const d = await r.json();
    render(d);
    document.getElementById('status').textContent = `Session: ${d.session_id} | Updated: ${d.queried_at}`;
  } catch(e) {
    document.getElementById('status').textContent = `Error: ${e.message}`;
  }
}

function render(d) {
  // Emotion
  const em = d.emotion_state || {};
  document.getElementById('emotion').innerHTML = ['closeness','energy','focus','mood_tag'].map(k => {
    const v = em[k] ?? '-';
    const display = typeof v === 'number' ? v.toFixed(2) : v;
    return `<div class="emotion-item"><div class="emotion-label">${k}</div><div class="emotion-value">${display}</div></div>`;
  }).join('');

  // Facts
  const facts = d.facts || [];
  document.getElementById('factCount').textContent = facts.length;
  document.getElementById('facts').innerHTML = facts.length === 0 ? '<tr><td colspan="5" class="empty">No facts yet</td></tr>' :
    facts.map(f => `<tr>
      <td>${esc(f.key)}</td><td title="${esc(f.value)}">${esc(f.value)}</td>
      <td><span class="conf ${confClass(f.confidence)}">${f.confidence.toFixed(2)}</span></td>
      <td>${f.mentioned_count}</td><td class="time">${fmtTime(f.last_mentioned)}</td>
    </tr>`).join('');

  // Episodes
  const eps = d.episodes || [];
  document.getElementById('epCount').textContent = eps.length;
  document.getElementById('episodes').innerHTML = eps.length === 0 ? '<tr><td colspan="5" class="empty">No episodes</td></tr>' :
    eps.map(e => `<tr>
      <td><span class="badge ${e.is_active ? 'badge-active' : 'badge-closed'}">${e.is_active ? 'Active' : 'Closed'}</span></td>
      <td title="${esc(e.summary || '')}">${esc((e.summary || '').slice(0,60))}</td>
      <td>${e.turn_count}</td><td>${esc(e.last_affect_tag || '')}</td>
      <td class="time">${fmtTime(e.started_at)}</td>
    </tr>`).join('');

  // Visual
  const vis = d.visual_observations || [];
  document.getElementById('visCount').textContent = vis.length;
  document.getElementById('visual').innerHTML = vis.length === 0 ? '<tr><td colspan="5" class="empty">No visual observations archived</td></tr>' :
    vis.map(v => `<tr>
      <td class="time">${fmtTime(v.observed_at)}</td><td>${esc(v.active_app || '')}</td>
      <td>${esc(v.screen_type || '')}</td><td title="${esc(v.detected_focus || '')}">${esc((v.detected_focus || '').slice(0,40))}</td>
      <td title="${esc(v.likely_user_goal || '')}">${esc((v.likely_user_goal || '').slice(0,40))}</td>
    </tr>`).join('');

  // App stats
  const stats = d.app_usage_stats || [];
  document.getElementById('appStats').innerHTML = stats.length === 0 ? '<div class="empty">No data</div>' :
    stats.map(s => `<div style="display:flex;justify-content:space-between;padding:3px 0;border-bottom:1px solid var(--border)">
      <span>${esc(s.app)}</span><span style="color:var(--accent)">${s.count}x</span>
    </div>`).join('');

  // Turns
  const turns = d.recent_turns || [];
  document.getElementById('turns').innerHTML = turns.length === 0 ? '<div class="empty">No recent turns</div>' :
    turns.map(t => `<div style="padding:4px 0;border-bottom:1px solid var(--border)">
      <div style="color:var(--dim)">User: ${esc(t.user_text || '')}</div>
      <div>Reply: ${esc((t.reply_text || '').slice(0,80))}</div>
    </div>`).join('');

  // Profile
  const p = d.profile || {};
  const traits = p.user_traits || {};
  const html = Object.keys(traits).length === 0 ? '<div class="empty">No traits promoted yet</div>' :
    Object.entries(traits).map(([cat, entries]) => {
      if (typeof entries !== 'object' || entries === null) return '';
      const items = Object.entries(entries).map(([k,v]) => `<div class="trait-item"><span>${esc(k)}</span> = ${esc(String(v))}</div>`).join('');
      return `<div class="trait-group"><div class="trait-category">${esc(cat)}</div>${items}</div>`;
    }).join('');
  document.getElementById('profile').innerHTML = html;
}

function tick() {
  if (document.getElementById('autoRefresh').checked) refresh();
}

refresh();
timer = setInterval(tick, 5000);
</script>
</body>
</html>
"""
