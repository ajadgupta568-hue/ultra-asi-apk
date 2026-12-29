"""ULTRA ASI — Phase 16.8: Multi-Agent Intelligence Router.

Antigravity-ready FastAPI module providing:
  - Specialized agent registry (Planner, Coder, Tester, Reviewer, Researcher)
  - Multi-agent task orchestration with SQLite audit logs
  - Owner-approval gate & Emergency STOP safety control
  - Fail-closed authentication (ADMIN_TOKEN or OWNER_TOKEN_SECRET)
  - Mobile-first HTML dashboard served at /agents
"""

from __future__ import annotations

import hmac
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

MULTI_AGENT_VERSION = "16.8"
AGENTS_DB = Path(os.getenv("MULTI_AGENT_DB", "ultra_asi_agents.db"))

DEFAULT_AGENTS = [
    ("planner", "Planner Agent", "Breaks complex goals into ordered subtasks."),
    ("coder", "Coder Agent", "Drafts Python/FastAPI/UI code inside workspace limits."),
    ("tester", "Tester Agent", "Runs syntax & health checks and reports issues."),
    ("reviewer", "Safety Reviewer", "Checks security, auth, and owner-approval gates."),
    ("researcher", "Research Agent", "Summarizes context and compares solution options."),
]

router = APIRouter(prefix="/api/v1/agents", tags=["Multi-Agent Brain (Phase 16.8)"])
page_router = APIRouter(tags=["Multi-Agent UI (Phase 16.8)"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(AGENTS_DB), timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def init_multi_agent_db() -> None:
    with _db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS agents_registry (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                role TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS agent_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                objective TEXT NOT NULL,
                selected_agents TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
                plan TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS agent_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        for aid, name, role in DEFAULT_AGENTS:
            conn.execute(
                """
                INSERT OR IGNORE INTO agents_registry (id, name, role, enabled, updated_at)
                VALUES (?, ?, ?, 1, ?)
                """,
                (aid, name, role, _now()),
            )
        conn.execute(
            "INSERT OR IGNORE INTO agent_settings (key, value) VALUES ('emergency_stop', '0')"
        )


init_multi_agent_db()


def _require_token(x_admin_token: Optional[str], authorization: Optional[str]) -> None:
    expected = os.getenv("OWNER_TOKEN_SECRET") or os.getenv("ADMIN_TOKEN") or ""
    if not expected:
        raise HTTPException(503, "Set ADMIN_TOKEN or OWNER_TOKEN_SECRET first")
    token = x_admin_token or ""
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(401, "Unauthorized")


def _check_not_stopped() -> None:
    with _db() as conn:
        row = conn.execute(
            "SELECT value FROM agent_settings WHERE key = 'emergency_stop'"
        ).fetchone()
    if row and row["value"] == "1":
        raise HTTPException(423, "Emergency STOP is active. Reset before running agents.")


class OrchestrateRequest(BaseModel):
    objective: str = Field(min_length=3, max_length=2000)
    agents: list[str] = Field(default_factory=lambda: ["planner", "coder", "tester", "reviewer"])


class StopRequest(BaseModel):
    enabled: bool


@router.get("/health")
async def agents_health():
    with _db() as conn:
        stop_row = conn.execute(
            "SELECT value FROM agent_settings WHERE key = 'emergency_stop'"
        ).fetchone()
        count_row = conn.execute("SELECT COUNT(*) AS c FROM agents_registry").fetchone()
    return {
        "module": "ULTRA ASI Multi-Agent Intelligence",
        "version": MULTI_AGENT_VERSION,
        "status": "ready",
        "agents_count": count_row["c"],
        "emergency_stop": bool(stop_row and stop_row["value"] == "1"),
    }


@router.get("")
async def list_agents(
    x_admin_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
):
    _require_token(x_admin_token, authorization)
    with _db() as conn:
        rows = conn.execute("SELECT * FROM agents_registry ORDER BY id").fetchall()
    return {"agents": [dict(r) for r in rows]}


@router.post("/orchestrate")
async def orchestrate(
    req: OrchestrateRequest,
    x_admin_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
):
    _require_token(x_admin_token, authorization)
    _check_not_stopped()

    valid_ids = {a[0] for a in DEFAULT_AGENTS}
    chosen = [a for a in req.agents if a in valid_ids]
    if not chosen:
        raise HTTPException(400, "No valid agents selected")

    plan = [
        {"step": idx + 1, "agent": aid, "status": "QUEUED", "note": f"Assigned to {aid}"}
        for idx, aid in enumerate(chosen)
    ]
    now = _now()
    with _db() as conn:
        cur = conn.execute(
            """
            INSERT INTO agent_runs (objective, selected_agents, status, plan, created_at, updated_at)
            VALUES (?, ?, 'PENDING_APPROVAL', ?, ?, ?)
            """,
            (req.objective, json.dumps(chosen), json.dumps(plan), now, now),
        )
        run_id = cur.lastrowid
    return {
        "success": True,
        "run_id": run_id,
        "status": "PENDING_APPROVAL",
        "plan": plan,
    }


@router.get("/runs")
async def list_runs(
    x_admin_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
):
    _require_token(x_admin_token, authorization)
    with _db() as conn:
        rows = conn.execute("SELECT * FROM agent_runs ORDER BY id DESC LIMIT 50").fetchall()
    return {"runs": [dict(r) for r in rows]}


@router.post("/emergency-stop")
async def set_emergency_stop(
    req: StopRequest,
    x_admin_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
):
    _require_token(x_admin_token, authorization)
    with _db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO agent_settings (key, value) VALUES ('emergency_stop', ?)",
            ("1" if req.enabled else "0",),
        )
    return {"emergency_stop": req.enabled, "updated_at": _now()}


AGENTS_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>ULTRA ASI · Multi-Agent (16.8)</title>
<style>
*{box-sizing:border-box}body{margin:0;padding:16px;background:#f6f7f9;color:#111827;font-family:system-ui,-apple-system,sans-serif}
.wrap{max-width:680px;margin:0 auto}.card{background:#fff;border:1px solid #e5e7eb;border-radius:14px;padding:16px;margin-bottom:12px}
h1{margin:0 0 4px;font-size:1.3rem}.sub{margin:0;color:#5b6472;font-size:.86rem}
input,textarea,button{width:100%;padding:11px;margin-top:8px;border-radius:10px;border:1px solid #e5e7eb;font-size:.92rem}
button{background:#0f766e;color:#fff;border:0;font-weight:600;cursor:pointer}.stop{background:#b91c1c}
.run{padding:10px;border:1px solid #e5e7eb;border-radius:10px;margin-top:8px;font-size:.85rem}
</style>
</head><body><div class="wrap">
<div class="card"><h1>ULTRA ASI · Multi-Agent Brain</h1><p class="sub">Phase 16.8 · Antigravity Workspace · Approval & Emergency STOP</p></div>
<div class="card"><input id="tok" type="password" placeholder="Admin / Owner Token"/><button onclick="loadRuns()">Load Runs</button><button class="stop" onclick="toggleStop(true)">EMERGENCY STOP</button></div>
<div class="card"><textarea id="obj" rows="3" placeholder="Enter objective for Planner, Coder, Tester & Reviewer..."></textarea><button onclick="createRun()">Create Multi-Agent Plan</button></div>
<div class="card"><strong>Recent Runs</strong><div id="runs" class="sub" style="margin-top:8px">Enter token and load runs.</div></div>
</div><script>
function hdr(x){const h=Object.assign({},x||{});if(tok.value.trim())h["X-Admin-Token"]=tok.value.trim();return h;}
async function createRun(){const r=await fetch("/api/v1/agents/orchestrate",{method:"POST",headers:hdr({"Content-Type":"application/json"}),body:JSON.stringify({objective:obj.value})});const d=await r.json();alert(r.ok?("Run #"+d.run_id+" created"):(d.detail||"Error"));if(r.ok)loadRuns();}
async function toggleStop(val){const r=await fetch("/api/v1/agents/emergency-stop",{method:"POST",headers:hdr({"Content-Type":"application/json"}),body:JSON.stringify({enabled:val})});alert(r.ok?"Emergency STOP updated":"Error");}
async function loadRuns(){const r=await fetch("/api/v1/agents/runs",{headers:hdr()});const d=await r.json();runs.innerHTML="";if(!r.ok){runs.textContent=d.detail||"Unauthorized";return;}(d.runs||[]).forEach(x=>{const el=document.createElement("div");el.className="run";el.textContent="#"+x.id+" ["+x.status+"] — "+x.objective;runs.appendChild(el);});}
</script></body></html>"""


@page_router.get("/agents", response_class=HTMLResponse)
async def agents_page():
    return HTMLResponse(AGENTS_HTML)
