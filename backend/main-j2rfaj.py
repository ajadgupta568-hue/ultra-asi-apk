"""ULTRA ASI — Phase 16.1 Standalone Cloud Brain + Multi-Provider AI Router.

Designed for Android/Termux, Linux, or cloud deployment on port 8016.
Uses FastAPI + stdlib SQLite3 + httpx with zero dependency on Phase 15 DB tables.

Security & Honesty:
  - Protected by ADMIN_TOKEN env var (X-Admin-Token or Authorization: Bearer).
  - Parameterized SQLite queries only.
  - Honest HTTP 503 when no provider is configured or reachable (no fake replies).
"""

from __future__ import annotations

import hmac
import os
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

DB_PATH = Path(os.getenv("ULTRA_BRAIN_DB", "ultra_brain_16_1.db"))
DEFAULT_SYSTEM_PROMPT = (
    "You are ULTRA ASI assistant. Be honest, never claim consciousness or "
    "actual ASI, never pretend external actions were executed, and match the "
    "owner's language (Hindi Devanagari or English)."
)

ProviderId = Literal["auto", "ollama", "gemini", "openai", "openai_compatible"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _timeout() -> float:
    try:
        return max(3.0, min(120.0, float(os.getenv("AI_TIMEOUT", "30"))))
    except ValueError:
        return 30.0


def _max_history() -> int:
    try:
        return max(2, min(40, int(os.getenv("MAX_HISTORY", "12"))))
    except ValueError:
        return 12


def _norm_provider(name: str) -> str:
    p = name.strip().lower()
    return "openai_compatible" if p == "openai" else p


def _provider_order() -> list[str]:
    raw = os.getenv("PROVIDER_ORDER", "ollama,gemini,openai_compatible")
    seen: set[str] = set()
    out: list[str] = []
    for item in raw.split(","):
        p = _norm_provider(item)
        if p in ("ollama", "gemini", "openai_compatible") and p not in seen:
            seen.add(p)
            out.append(p)
    return out or ["ollama", "gemini", "openai_compatible"]


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = _get_conn()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                system_prompt TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                provider TEXT NOT NULL DEFAULT '',
                model TEXT NOT NULL DEFAULT '',
                latency_ms INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id)
            );
            CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id);
            CREATE TABLE IF NOT EXISTS provider_logs (
                id TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                model TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL,
                latency_ms INTEGER NOT NULL DEFAULT 0,
                error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.commit()
    finally:
        conn.close()


def require_admin(
    authorization: str | None = Header(default=None),
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> str:
    secret = os.getenv("ADMIN_TOKEN", "").strip() or os.getenv("OWNER_TOKEN_SECRET", "").strip()
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Set ADMIN_TOKEN environment variable before calling protected endpoints.",
        )
    provided = ""
    if x_admin_token:
        provided = x_admin_token.strip()
    elif authorization and authorization.startswith("Bearer "):
        provided = authorization.removeprefix("Bearer ").strip()
    if not provided or not hmac.compare_digest(provided, secret):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing ADMIN_TOKEN.",
        )
    return "OWNER"


def _log_provider(provider: str, model: str, call_status: str, latency_ms: int, error: str = "") -> None:
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO provider_logs (id, provider, model, status, latency_ms, error, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (f"pl-{uuid.uuid4().hex[:12]}", provider, model[:80], call_status, max(0, latency_ms), error[:500], _now()),
        )
        conn.commit()
    finally:
        conn.close()


def _providers_info() -> list[dict]:
    ollama_url = os.getenv("OLLAMA_BASE_URL", "").strip().rstrip("/")
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    return [
        {
            "provider": "ollama",
            "configured": bool(ollama_url),
            "cost_tier": "FREE_SELF_HOSTED",
            "model": os.getenv("OLLAMA_MODEL", "llama3.2").strip(),
            "note": "Configure OLLAMA_BASE_URL for local free inference.",
        },
        {
            "provider": "gemini",
            "configured": bool(gemini_key),
            "cost_tier": "CLOUD_API",
            "model": os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip(),
            "note": "Configure GEMINI_API_KEY on the backend server.",
        },
        {
            "provider": "openai_compatible",
            "configured": bool(openai_key),
            "cost_tier": "CONFIGURED_API",
            "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip(),
            "note": "Configure OPENAI_API_KEY (and optional OPENAI_BASE_URL).",
        },
    ]


async def _call_ollama(messages: list[dict[str, str]], temperature: float, max_tokens: int) -> tuple[str, str]:
    base = os.getenv("OLLAMA_BASE_URL", "").strip().rstrip("/")
    if not base:
        raise RuntimeError("OLLAMA_BASE_URL not configured.")
    model = os.getenv("OLLAMA_MODEL", "llama3.2").strip()
    payload = {
        "model": model,
        "stream": False,
        "messages": messages,
        "options": {"temperature": temperature, "num_predict": max_tokens},
    }
    async with httpx.AsyncClient(timeout=_timeout()) as client:
        r = await client.post(f"{base}/api/chat", json=payload)
        r.raise_for_status()
        text = ((r.json().get("message") or {}).get("content") or "").strip()
        if not text:
            raise RuntimeError("Ollama returned empty reply.")
        return model, text


async def _call_gemini(system_prompt: str, history: list[dict[str, str]], temperature: float, max_tokens: int) -> tuple[str, str]:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY not configured.")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    contents = [
        {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
        for m in history
    ]
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
    }
    async with httpx.AsyncClient(timeout=_timeout()) as client:
        r = await client.post(url, headers={"x-goog-api-key": key}, json=payload)
        r.raise_for_status()
        cands = r.json().get("candidates") or []
        parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
        text = "".join(p.get("text", "") for p in parts).strip()
        if not text:
            raise RuntimeError("Gemini returned empty reply.")
        return model, text


async def _call_openai(messages: list[dict[str, str]], temperature: float, max_tokens: int) -> tuple[str, str]:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("OPENAI_API_KEY not configured.")
    base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
    payload = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    async with httpx.AsyncClient(timeout=_timeout()) as client:
        r = await client.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=payload,
        )
        r.raise_for_status()
        choices = r.json().get("choices") or []
        text = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
        if not text:
            raise RuntimeError("OpenAI-compatible provider returned empty reply.")
        return model, text


class ConversationCreate(BaseModel):
    title: str = Field(default="New Conversation", min_length=1, max_length=160)
    system_prompt: str = Field(default="", max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    conversation_id: str | None = None
    system_prompt: str = Field(default="", max_length=4000)
    preferred_provider: ProviderId = "auto"
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1200, ge=50, le=8000)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="ULTRA ASI Phase 16.1 Cloud Brain", version="16.1.0", lifespan=lifespan)


@app.get("/api/health")
def health():
    providers = _providers_info()
    return {
        "status": "ok",
        "service": "ULTRA ASI Phase 16.1 Cloud Brain",
        "version": "16.1.0",
        "database": "ok",
        "configured_providers": sum(1 for p in providers if p["configured"]),
        "provider_order": _provider_order(),
    }


@app.get("/api/providers")
def providers(_actor: str = Depends(require_admin)):
    return _providers_info()


@app.get("/api/conversations")
def list_conversations(limit: int = Query(default=30, ge=1, le=100), _actor: str = Depends(require_admin)):
    conn = _get_conn()
    try:
        rows = conn.execute(
            """
            SELECT c.id, c.title, c.updated_at, COUNT(m.id) AS message_count
            FROM conversations c
            LEFT JOIN messages m ON m.conversation_id = c.id
            GROUP BY c.id
            ORDER BY c.updated_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.post("/api/conversations", status_code=status.HTTP_201_CREATED)
def create_conversation(payload: ConversationCreate, _actor: str = Depends(require_admin)):
    cid = f"cv-{uuid.uuid4().hex[:12]}"
    ts = _now()
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO conversations (id, title, system_prompt, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (cid, payload.title.strip(), payload.system_prompt.strip(), ts, ts),
        )
        conn.commit()
        return {"id": cid, "title": payload.title.strip(), "message_count": 0, "updated_at": ts}
    finally:
        conn.close()


@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: str, _actor: str = Depends(require_admin)):
    conn = _get_conn()
    try:
        conv = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        msgs = conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at ASC",
            (conversation_id,),
        ).fetchall()
        out = dict(conv)
        out["messages"] = [dict(m) for m in msgs]
        return out
    finally:
        conn.close()


@app.post("/api/chat")
async def chat(payload: ChatRequest, _actor: str = Depends(require_admin)):
    ts = _now()
    conn = _get_conn()
    try:
        cid = payload.conversation_id
        conv = conn.execute("SELECT * FROM conversations WHERE id = ?", (cid,)).fetchone() if cid else None
        if not conv:
            cid = f"cv-{uuid.uuid4().hex[:12]}"
            conn.execute(
                "INSERT INTO conversations (id, title, system_prompt, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (cid, payload.message.strip()[:72] or "New Conversation", payload.system_prompt.strip(), ts, ts),
            )
            conv_prompt = payload.system_prompt.strip()
        else:
            conv_prompt = conv["system_prompt"]

        conn.execute(
            "INSERT INTO messages (id, conversation_id, role, content, created_at) VALUES (?, ?, 'user', ?, ?)",
            (f"msg-{uuid.uuid4().hex[:12]}", cid, payload.message.strip(), ts),
        )
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (ts, cid))
        conn.commit()

        rows = conn.execute(
            "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY created_at DESC LIMIT ?",
            (cid, _max_history()),
        ).fetchall()
        history = [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]
    finally:
        conn.close()

    system_prompt = payload.system_prompt.strip() or conv_prompt or DEFAULT_SYSTEM_PROMPT
    full_messages = [{"role": "system", "content": system_prompt}, *history]
    norm_pref = _norm_provider(payload.preferred_provider)
    order = [norm_pref] if norm_pref != "auto" else _provider_order()

    attempted: list[str] = []
    errors: list[str] = []
    overall_start = time.perf_counter()

    for idx, provider in enumerate(order):
        attempted.append(provider)
        p_start = time.perf_counter()
        try:
            if provider == "ollama":
                model_used, reply = await _call_ollama(full_messages, payload.temperature, payload.max_tokens)
            elif provider == "gemini":
                model_used, reply = await _call_gemini(system_prompt, history, payload.temperature, payload.max_tokens)
            elif provider == "openai_compatible":
                model_used, reply = await _call_openai(full_messages, payload.temperature, payload.max_tokens)
            else:
                continue

            p_ms = max(1, int((time.perf_counter() - p_start) * 1000))
            total_ms = max(1, int((time.perf_counter() - overall_start) * 1000))
            _log_provider(provider, model_used, "SUCCESS", p_ms)

            done_ts = _now()
            conn = _get_conn()
            try:
                conn.execute(
                    "INSERT INTO messages (id, conversation_id, role, content, provider, model, latency_ms, created_at) "
                    "VALUES (?, ?, 'assistant', ?, ?, ?, ?, ?)",
                    (f"msg-{uuid.uuid4().hex[:12]}", cid, reply, provider, model_used, total_ms, done_ts),
                )
                conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (done_ts, cid))
                conn.commit()
            finally:
                conn.close()

            return {
                "conversation_id": cid,
                "provider_used": provider,
                "model_used": model_used,
                "used_fallback": idx > 0,
                "attempted_providers": attempted,
                "latency_ms": total_ms,
                "reply": reply,
                "external_action_executed": False,
            }
        except Exception as exc:
            p_ms = max(1, int((time.perf_counter() - p_start) * 1000))
            err = str(exc)[:300]
            errors.append(f"{provider}: {err}")
            _log_provider(provider, "", "ERROR", p_ms, err)

    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="No configured AI provider responded. " + " | ".join(errors[:4]),
    )


@app.get("/api/provider-logs")
def provider_logs(limit: int = Query(default=30, ge=1, le=100), _actor: str = Depends(require_admin)):
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM provider_logs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.get("/api/stats")
def stats(_actor: str = Depends(require_admin)):
    conn = _get_conn()
    try:
        convs = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        msgs = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        calls = conn.execute("SELECT COUNT(*) FROM provider_logs").fetchone()[0]
        ok_calls = conn.execute("SELECT COUNT(*) FROM provider_logs WHERE status = 'SUCCESS'").fetchone()[0]
        fail_calls = conn.execute("SELECT COUNT(*) FROM provider_logs WHERE status = 'ERROR'").fetchone()[0]
        avg_ms = conn.execute("SELECT COALESCE(AVG(latency_ms), 0) FROM provider_logs WHERE status = 'SUCCESS'").fetchone()[0]
    finally:
        conn.close()

    return {
        "conversations": int(convs),
        "messages": int(msgs),
        "provider_calls": int(calls),
        "success_calls": int(ok_calls),
        "failed_calls": int(fail_calls),
        "avg_latency_ms": int(avg_ms),
        "configured_providers": sum(1 for p in _providers_info() if p["configured"]),
        "provider_order": _provider_order(),
        "timeout_seconds": _timeout(),
        "max_history": _max_history(),
    }


@app.get("/api/dashboard", response_class=HTMLResponse)
def dashboard():
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>ULTRA ASI 16.1 Cloud Brain</title>
<style>body{margin:0;background:#08101c;color:#e6eef8;font-family:system-ui,sans-serif;padding:16px}.card{background:#0f1b2d;border:1px solid #1e3352;border-radius:14px;padding:14px;margin-bottom:12px;max-width:720px;margin-left:auto;margin-right:auto}input,select,textarea,button{width:100%;box-sizing:border-box;border-radius:10px;border:1px solid #284266;background:#08101c;color:#e6eef8;padding:10px;margin-top:6px}button{background:#0284c7;border:none;font-weight:600;min-height:44px}pre{white-space:pre-wrap;word-break:break-word;background:#08101c;padding:10px;border-radius:10px;border:1px solid #1e3352}</style>
</head><body>
<div class="card"><h2>ULTRA ASI · Phase 16.1 Cloud Brain (Port 8016)</h2>
<input id="tok" type="password" placeholder="Enter ADMIN_TOKEN"/>
<button onclick="loadAll()">Sync Stats &amp; Logs</button><pre id="out">Enter token to inspect.</pre></div>
<div class="card"><h3>Quick Chat</h3>
<select id="prov"><option value="auto">Auto</option><option value="ollama">Ollama</option><option value="gemini">Gemini</option><option value="openai">OpenAI-compatible</option></select>
<textarea id="msg" rows="3" placeholder="Message..."></textarea>
<button onclick="send()">Send</button><pre id="rep">Ready.</pre></div>
<script>
const h=()=>{const t=tok.value.trim();return t?{"Content-Type":"application/json","X-Admin-Token":t}:{"Content-Type":"application/json"};};
async function loadAll(){const [s,p,l]=await Promise.all([fetch("/api/stats",{headers:h()}),fetch("/api/providers",{headers:h()}),fetch("/api/provider-logs?limit=15",{headers:h()})]);out.textContent=JSON.stringify({stats:await s.json(),providers:await p.json(),logs:await l.json()},null,2);}
async function send(){rep.textContent="Routing...";const r=await fetch("/api/chat",{method:"POST",headers:h(),body:JSON.stringify({message:msg.value,preferred_provider:prov.value})});rep.textContent="HTTP "+r.status+"\\n"+await r.text();}
</script></body></html>"""


# ============================================================
# ULTRA ASI PHASE 16.2 — VOICE BRAIN
# ============================================================
import json as _json

VOICE_VERSION = "16.2"
VOICE_SETTINGS_KEY = "voice_brain_settings"
DEFAULT_VOICE_SETTINGS = {
    "language": "hi-IN",
    "speech_rate": 1.0,
    "speech_pitch": 1.0,
    "voice_enabled": True,
    "auto_speak": True,
}


class VoiceChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    conversation_id: str | None = None
    language: str = Field(default="hi-IN", pattern="^(hi-IN|en-IN|en-US)$")
    auto_speak: bool = True


class VoiceSettingsRequest(BaseModel):
    language: str = Field(default="hi-IN", pattern="^(hi-IN|en-IN|en-US)$")
    speech_rate: float = Field(default=1.0, ge=0.5, le=2.0)
    speech_pitch: float = Field(default=1.0, ge=0.5, le=2.0)
    voice_enabled: bool = True
    auto_speak: bool = True


def _load_voice_settings() -> dict:
    conn = _get_conn()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (VOICE_SETTINGS_KEY,)).fetchone()
        if not row or not row["value"]:
            return dict(DEFAULT_VOICE_SETTINGS)
        loaded = _json.loads(row["value"])
        merged = dict(DEFAULT_VOICE_SETTINGS)
        for key in DEFAULT_VOICE_SETTINGS:
            if key in loaded:
                merged[key] = loaded[key]
        return merged
    except Exception:
        return dict(DEFAULT_VOICE_SETTINGS)
    finally:
        conn.close()


def _save_voice_settings(data: dict) -> None:
    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (VOICE_SETTINGS_KEY, _json.dumps(data), _now()),
        )
        conn.commit()
    finally:
        conn.close()


@app.get("/api/voice/health")
def voice_health():
    return {
        "module": "ULTRA ASI Voice Brain",
        "version": VOICE_VERSION,
        "status": "ready",
        "speech_recognition": "browser-dependent",
        "text_to_speech": "browser-dependent",
        "microphone_permission": "required",
        "cloud_brain": "Phase 16.1",
    }


@app.get("/api/voice/settings")
def voice_settings():
    return _load_voice_settings()


@app.post("/api/voice/settings")
def update_voice_settings(request: VoiceSettingsRequest, _actor: str = Depends(require_admin)):
    data = request.model_dump()
    _save_voice_settings(data)
    return {"updated": True, "settings": data}


@app.post("/api/voice/chat")
async def voice_chat(request: VoiceChatRequest, _actor: str = Depends(require_admin)):
    clean_text = request.text.strip()
    if not clean_text:
        raise HTTPException(status_code=400, detail="Voice text is empty")
    chat_request = ChatRequest(
        message=clean_text,
        conversation_id=request.conversation_id,
        system_prompt=(
            "You are ULTRA ASI Voice Assistant. Understand the user's language "
            "(Hindi Devanagari or English). Reply naturally and briefly for voice "
            "conversation. Never claim consciousness or external actions without "
            "verified tool execution."
        ),
        max_tokens=1200,
    )
    result = await chat(chat_request, _actor)
    return {
        "success": True,
        "input_text": clean_text,
        "language": request.language,
        "conversation_id": result["conversation_id"],
        "answer": result["reply"],
        "reply": result["reply"],
        "provider": result["provider_used"],
        "model": result["model_used"],
        "latency_ms": result["latency_ms"],
        "auto_speak": request.auto_speak,
    }


VOICE_BRAIN_HTML = r"""<!DOCTYPE html>
<html lang="hi"><head><meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1.0"/>
<title>ULTRA ASI Voice Brain</title>
<style>*{box-sizing:border-box}body{margin:0 auto;padding:18px;background:#08101c;color:#e6eef8;font-family:system-ui,sans-serif;max-width:700px}h1{text-align:center;color:#38bdf8;margin:4px 0}.card{background:#0f1b2d;border:1px solid #1e3352;padding:16px;border-radius:16px;margin:12px 0}label{display:block;font-size:.85rem;color:#cbd5e1;margin-top:8px}button,select,input,textarea{width:100%;padding:12px;margin-top:6px;border-radius:10px;border:1px solid #284266;background:#08101c;color:#e6eef8;font-size:15px}button{background:#0284c7;border:none;font-weight:600;min-height:46px}.stop{background:#be123c}.mic{background:#0f766e}.sec{background:#1e3352}#status{color:#34d399;text-align:center;padding:8px}#answer{white-space:pre-wrap;line-height:1.55;background:#08101c;border:1px solid #1e3352;border-radius:10px;padding:12px;min-height:54px}.wave{height:64px;display:flex;align-items:center;justify-content:center;gap:6px}.bar{width:7px;height:14px;background:#38bdf8;border-radius:10px}.active .bar{animation:wave .65s infinite alternate}.bar:nth-child(2){animation-delay:.1s}.bar:nth-child(3){animation-delay:.2s}.bar:nth-child(4){animation-delay:.3s}.bar:nth-child(5){animation-delay:.4s}@keyframes wave{from{height:12px}to{height:56px}}</style>
</head><body>
<h1>ULTRA ASI</h1><p style="text-align:center;color:#94a3b8">Phase 16.2 · Voice Brain (Port 8016)</p>
<div class="card">
<label>Admin Token</label><input id="token" type="password" placeholder="Private admin token"/>
<label>Voice Language</label><select id="language"><option value="hi-IN">Hindi (India)</option><option value="en-IN">English (India)</option><option value="en-US">English (US)</option></select>
<label>Speech Rate: <span id="rv">1.0</span>x</label><input id="rate" type="range" min="0.5" max="2.0" step="0.1" value="1.0" oninput="rv.textContent=this.value"/>
<label>Speech Pitch: <span id="pv">1.0</span>x</label><input id="pitch" type="range" min="0.5" max="2.0" step="0.1" value="1.0" oninput="pv.textContent=this.value"/>
<div class="wave" id="wave"><div class="bar"></div><div class="bar"></div><div class="bar"></div><div class="bar"></div><div class="bar"></div></div>
<div id="status">Ready</div>
<button class="mic" onclick="startListening()">START LISTENING</button>
<button class="stop" onclick="stopEverything()">STOP</button>
<button class="sec" onclick="saveSettings()">Save Voice Settings</button>
</div>
<div class="card"><label>Your Message (say "Stop" / "रुको")</label>
<textarea id="input" rows="3" placeholder="Speak or type here..."></textarea>
<button onclick="sendMessage()">SEND TO ULTRA ASI</button></div>
<div class="card"><label>ULTRA ASI Reply</label><div id="answer">Waiting...</div>
<button class="sec" onclick="speakAnswer()">SPEAK AGAIN</button>
<button class="stop" onclick="stopSpeaking()">STOP SPEAKING</button></div>
<script>
let recognition=null,lastAnswer="",stopped=false,conversationId=null;
const stopWords=["stop","ruko","band karo","रुको","बंद करो","चुप हो जाओ","माइक बंद"];
const hdr=()=>({"Content-Type":"application/json","X-Admin-Token":token.value.trim()});
const st=(t)=>statusBox.textContent=t;
const statusBox=document.getElementById("status");
const isStop=(t)=>{const l=t.trim().toLowerCase();return stopWords.some(w=>l===w||l.startsWith(w+" "));};
async function saveSettings(){try{const r=await fetch("/api/voice/settings",{method:"POST",headers:hdr(),body:JSON.stringify({language:language.value,speech_rate:parseFloat(rate.value),speech_pitch:parseFloat(pitch.value),voice_enabled:true,auto_speak:true})});const d=await r.json();if(!r.ok)throw new Error(d.detail||JSON.stringify(d));st("Saved to SQLite.");}catch(e){st("Error: "+e.message);}}
function startListening(){stopped=false;const SR=window.SpeechRecognition||window.webkitSpeechRecognition;if(!SR){st("Speech recognition not supported in this browser.");return;}if(recognition){try{recognition.stop()}catch(e){}}recognition=new SR();recognition.lang=language.value;recognition.continuous=false;recognition.interimResults=true;recognition.onstart=()=>{wave.classList.add("active");st("Listening...");};recognition.onresult=(e)=>{let t="";for(let i=e.resultIndex;i<e.results.length;i++)t+=e.results[i][0].transcript;input.value=t.trim();if(e.results[e.results.length-1].isFinal&&isStop(t))stopEverything();};recognition.onerror=(e)=>st("Mic error: "+e.error);recognition.onend=()=>{wave.classList.remove("active");if(!stopped)st("Listening finished.");};try{recognition.start();}catch(e){st("Mic failed: "+e.message);}}
async function sendMessage(){const m=input.value.trim();if(!m){st("Enter or speak a message first.");return;}if(isStop(m)){stopEverything();return;}stopped=false;st("Thinking...");answer.textContent="Routing via Cloud Brain 16.1...";try{const r=await fetch("/api/voice/chat",{method:"POST",headers:hdr(),body:JSON.stringify({text:m,conversation_id:conversationId,language:language.value,auto_speak:true})});const d=await r.json();if(!r.ok)throw new Error(d.detail||JSON.stringify(d));conversationId=d.conversation_id;lastAnswer=d.answer||d.reply||"";answer.textContent=lastAnswer;st("Reply from "+d.provider+" ("+d.latency_ms+"ms)");if(d.auto_speak)speakAnswer();}catch(e){answer.textContent="Error: "+e.message;st("Cloud Brain unavailable.");}}
function speakAnswer(){if(stopped||!lastAnswer||!("speechSynthesis" in window))return;speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(lastAnswer);u.lang=language.value;u.rate=parseFloat(rate.value)||1;u.pitch=parseFloat(pitch.value)||1;u.onstart=()=>st("Speaking...");u.onend=()=>st("Speech finished.");speechSynthesis.speak(u);}
function stopSpeaking(){if("speechSynthesis" in window)speechSynthesis.cancel();st("Speech stopped.");}
function stopEverything(){stopped=true;if(recognition){try{recognition.stop()}catch(e){}}if("speechSynthesis" in window)speechSynthesis.cancel();wave.classList.remove("active");st("VOICE STOPPED");}
</script></body></html>"""


@app.get("/voice", response_class=HTMLResponse)
def voice_page():
    return VOICE_BRAIN_HTML


# ============================================================
# ULTRA ASI — PHASE 16.3: VISION BRAIN
# ============================================================
import base64 as _base64
from fastapi import File, Form, UploadFile

VISION_VERSION = "16.3"
VISION_MAX_BYTES = 8 * 1024 * 1024


def _vision_provider_order() -> list[str]:
    raw = os.getenv("VISION_PROVIDER_ORDER", "gemini,openai,ollama")
    out: list[str] = []
    seen: set[str] = set()
    for item in raw.split(","):
        p = item.strip().lower()
        if p == "openai_compatible":
            p = "openai"
        if p in ("gemini", "openai", "ollama") and p not in seen:
            seen.add(p)
            out.append(p)
    return out or ["gemini", "openai", "ollama"]


def _vision_timeout() -> float:
    try:
        return max(5.0, min(180.0, float(os.getenv("VISION_TIMEOUT", "90"))))
    except ValueError:
        return 90.0


def _vision_detect_image(data: bytes) -> str:
    if not data:
        raise HTTPException(status_code=400, detail="Empty image")
    if len(data) > VISION_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Image maximum size is 8 MB")
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise HTTPException(status_code=415, detail="Only JPEG, PNG and WebP images are supported")


async def _vision_gemini(prompt: str, image_data: bytes, mime: str) -> tuple[str, str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not configured")
    model = os.getenv("GEMINI_VISION_MODEL", os.getenv("GEMINI_MODEL", "gemini-2.5-flash")).strip()
    encoded = _base64.b64encode(image_data).decode("ascii")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": mime, "data": encoded}}]}],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 2048},
    }
    async with httpx.AsyncClient(timeout=_vision_timeout()) as client:
        r = await client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
        r.raise_for_status()
        res = r.json()
    cands = res.get("candidates") or []
    parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
    answer = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
    if not answer:
        raise RuntimeError("Empty Gemini vision response")
    return model, answer


async def _vision_openai(prompt: str, image_data: bytes, mime: str) -> tuple[str, str]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_VISION_MODEL", os.getenv("OPENAI_MODEL", "")).strip()
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    if not api_key or not model:
        raise RuntimeError("OpenAI vision not configured")
    encoded = _base64.b64encode(image_data).decode("ascii")
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}},
                ],
            }
        ],
        "max_tokens": 2048,
        "temperature": 0.3,
    }
    async with httpx.AsyncClient(timeout=_vision_timeout()) as client:
        r = await client.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
        )
        r.raise_for_status()
        res = r.json()
    choices = res.get("choices") or []
    content = ((choices[0].get("message") or {}).get("content", "")) if choices else ""
    if isinstance(content, list):
        content = "\n".join(item.get("text", "") for item in content if isinstance(item, dict))
    answer = str(content).strip()
    if not answer:
        raise RuntimeError("Empty OpenAI vision response")
    return model, answer


async def _vision_ollama(prompt: str, image_data: bytes, mime: str) -> tuple[str, str]:
    base_url = os.getenv("OLLAMA_URL", os.getenv("OLLAMA_BASE_URL", "")).strip().rstrip("/")
    if not base_url:
        raise RuntimeError("OLLAMA_URL not configured")
    model = os.getenv("OLLAMA_VISION_MODEL", os.getenv("OLLAMA_MODEL", "llava")).strip()
    encoded = _base64.b64encode(image_data).decode("ascii")
    payload = {
        "model": model,
        "stream": False,
        "messages": [{"role": "user", "content": prompt, "images": [encoded]}],
    }
    async with httpx.AsyncClient(timeout=_vision_timeout()) as client:
        r = await client.post(f"{base_url}/api/chat", json=payload)
        r.raise_for_status()
        answer = ((r.json().get("message") or {}).get("content") or "").strip()
    if not answer:
        raise RuntimeError("Empty Ollama vision response")
    return model, answer


@app.post("/api/vision/analyze")
async def vision_analyze(
    image: UploadFile = File(...),
    question: str = Form("Describe this image in detail in Hindi."),
    language: str = Form("hi"),
    _actor: str = Depends(require_admin),
):
    clean_q = question.strip() or "Describe this image."
    if len(clean_q) > 3000:
        raise HTTPException(status_code=400, detail="Question maximum length is 3000 characters")
    image_data = await image.read(VISION_MAX_BYTES + 1)
    mime = _vision_detect_image(image_data)
    lang_instr = (
        "Answer in clear English. Mention uncertainty when something is unclear."
        if language == "en"
        else "उत्तर सरल और स्पष्ट हिंदी में दीजिए। जो चीज स्पष्ट नहीं है उसके अनुमान को तथ्य की तरह मत बताइए।"
    )
    prompt = (
        "You are ULTRA ASI Vision Brain. Analyze the supplied image carefully. "
        "Describe visible objects, text, scene and useful details. "
        "Do not claim hidden information, identify a person, or infer sensitive personal traits."
        f"\n\nUser question: {clean_q}\n\nLanguage instruction: {lang_instr}"
    )
    adapters = {"gemini": _vision_gemini, "openai": _vision_openai, "ollama": _vision_ollama}
    errors = []
    for name in _vision_provider_order():
        fn = adapters.get(name)
        if fn is None:
            continue
        p_start = time.perf_counter()
        try:
            model_used, answer = await fn(prompt, image_data, mime)
            ms = max(1, int((time.perf_counter() - p_start) * 1000))
            _log_provider(f"vision:{name}", model_used, "SUCCESS", ms)
            return {
                "success": True,
                "mime_type": mime,
                "image_bytes": len(image_data),
                "stored_permanently": False,
                "provider": name,
                "model": model_used,
                "latency_ms": ms,
                "answer": answer,
                "version": VISION_VERSION,
            }
        except Exception as exc:
            ms = max(1, int((time.perf_counter() - p_start) * 1000))
            err_kind = type(exc).__name__
            _log_provider(f"vision:{name}", "", "ERROR", ms, err_kind)
            errors.append({"provider": name, "error": err_kind})
    raise HTTPException(
        status_code=503,
        detail={"message": "No configured vision provider succeeded", "provider_errors": errors},
    )


@app.get("/api/vision/health")
async def vision_health():
    return {
        "module": "ULTRA ASI Vision Brain",
        "version": VISION_VERSION,
        "status": "ready",
        "providers": _vision_provider_order(),
        "max_image_size_mb": 8,
        "supported_formats": ["JPEG", "PNG", "WebP"],
        "permanent_image_storage": False,
    }


VISION_HTML = r"""<!DOCTYPE html>
<html lang="hi"><head><meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>ULTRA ASI Vision Brain</title>
<style>*{box-sizing:border-box}body{margin:0;padding:18px;background:#08101c;color:#e6eef8;font-family:system-ui,sans-serif}.wrap{max-width:650px;margin:auto}h1{color:#38bdf8}.card{background:#0f1b2d;border:1px solid #1e3352;padding:16px;border-radius:16px;margin-top:12px}input,textarea,select,button{width:100%;padding:12px;margin-top:8px;border-radius:10px;border:1px solid #284266;background:#08101c;color:#e6eef8;font-size:15px}button{background:#0284c7;border:0;font-weight:600;min-height:46px}button:disabled{opacity:.5}.preview{width:100%;max-height:320px;object-fit:contain;margin-top:12px;border-radius:10px;display:none;background:#040810}.answer{white-space:pre-wrap;line-height:1.55;overflow-wrap:anywhere}.small{color:#94a3b8;font-size:13px}</style>
</head><body><div class="wrap">
<h1>ULTRA ASI · Vision Brain</h1><p class="small">Phase 16.3 · Port 8016 · JPEG/PNG/WebP ≤ 8 MB · In-Memory Only</p>
<div class="card"><label class="small">Admin Token</label><input id="token" type="password" placeholder="Private admin token"/></div>
<div class="card"><input id="image" type="file" accept="image/jpeg,image/png,image/webp" capture="environment"/>
<img id="preview" class="preview"/><select id="language"><option value="hi">Hindi</option><option value="en">English</option></select>
<textarea id="question" rows="3" placeholder="इस फोटो में क्या दिखाई दे रहा है?"></textarea>
<button id="analyze" onclick="analyzeImage()">फोटो का विश्लेषण करें</button></div>
<div class="card"><div id="status" class="small">Ready</div><div id="answer" class="answer">फोटो चुनकर विश्लेषण शुरू करें।</div></div>
</div><script>
image.addEventListener("change",()=>{const f=image.files[0];if(!f)return;if(f.size>8*1024*1024){alert("Max 8 MB");image.value="";preview.style.display="none";return;}if(!["image/jpeg","image/png","image/webp"].includes(f.type)){alert("JPEG, PNG या WebP चुनें");image.value="";preview.style.display="none";return;}preview.src=URL.createObjectURL(f);preview.style.display="block";});
async function analyzeImage(){const f=image.files[0];if(!f){alert("पहले फोटो चुनें");return;}analyze.disabled=true;status.textContent="AI फोटो समझ रहा है...";answer.textContent="";const fd=new FormData();fd.append("image",f);fd.append("question",question.value);fd.append("language",language.value);const h=token.value.trim()?{"X-Admin-Token":token.value.trim()}:{};try{const r=await fetch("/api/vision/analyze",{method:"POST",headers:h,body:fd});const d=await r.json();if(!r.ok)throw new Error(d.detail?.message||d.detail||"Vision request failed");status.textContent="Success · "+d.provider+" ("+d.latency_ms+"ms)";answer.textContent=d.answer;}catch(e){status.textContent="Error";answer.textContent=e.message;}finally{analyze.disabled=false;}}
</script></body></html>"""


@app.get("/vision", response_class=HTMLResponse)
async def vision_page():
    return HTMLResponse(VISION_HTML)


# ============================================================
# PHASE 16.4: HEARING BRAIN (Speech-to-Text + Audio -> Brain)
# ============================================================

HEARING_VERSION = "16.4"
HEARING_MAX_BYTES = 20 * 1024 * 1024
HEARING_MIME_TYPES = {
    "audio/mpeg",
    "audio/mp3",
    "audio/wav",
    "audio/x-wav",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/webm",
    "audio/ogg",
    "audio/flac",
    "audio/aac",
}
_HEARING_EXT_MIME = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
}


def _hearing_provider_order() -> list[str]:
    raw = os.getenv("HEARING_PROVIDER_ORDER", "openai,gemini")
    out: list[str] = []
    for item in raw.split(","):
        p = item.strip().lower()
        if p == "openai_compatible":
            p = "openai"
        if p in ("openai", "gemini") and p not in out:
            out.append(p)
    return out or ["openai", "gemini"]


def _hearing_timeout() -> float:
    try:
        return max(10.0, min(240.0, float(os.getenv("HEARING_TIMEOUT", "120"))))
    except ValueError:
        return 120.0


def _hearing_resolve_mime(upload: UploadFile) -> tuple[str, str]:
    filename = os.path.basename(upload.filename or "recording.wav") or "recording.wav"
    mime = (upload.content_type or "").split(";")[0].strip().lower()
    if mime in HEARING_MIME_TYPES:
        return filename, mime
    ext = os.path.splitext(filename)[1].lower()
    inferred = _HEARING_EXT_MIME.get(ext)
    if inferred and (not mime or mime == "application/octet-stream"):
        return filename, inferred
    raise HTTPException(
        status_code=415,
        detail="Unsupported audio format. Use MP3, WAV, M4A, MP4, WebM, OGG, FLAC or AAC.",
    )


async def _hearing_openai(audio_data: bytes, filename: str, mime: str, language: str) -> tuple[str, str]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not configured")
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    model = os.getenv("HEARING_OPENAI_MODEL", "gpt-4o-mini-transcribe").strip()
    data: dict[str, str] = {"model": model}
    if language in ("hi", "en"):
        data["language"] = language
    async with httpx.AsyncClient(timeout=_hearing_timeout()) as client:
        r = await client.post(
            f"{base_url}/audio/transcriptions",
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": (filename, audio_data, mime)},
            data=data,
        )
        r.raise_for_status()
        transcript = str(r.json().get("text") or "").strip()
    if not transcript:
        raise RuntimeError("Empty OpenAI transcript")
    return model, transcript


async def _hearing_gemini(audio_data: bytes, mime: str, language: str) -> tuple[str, str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not configured")
    model = os.getenv("HEARING_GEMINI_MODEL", os.getenv("GEMINI_MODEL", "gemini-2.5-flash")).strip()
    encoded = _base64.b64encode(audio_data).decode("ascii")
    lang_name = "Hindi" if language == "hi" else "English" if language == "en" else "the spoken language"
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": (
                            "Transcribe the spoken audio accurately. "
                            f"Preserve {lang_name}. Return only the transcript."
                        )
                    },
                    {"inline_data": {"mime_type": mime, "data": encoded}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 4096},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    async with httpx.AsyncClient(timeout=_hearing_timeout()) as client:
        r = await client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
        r.raise_for_status()
        res = r.json()
    candidates = res.get("candidates") or []
    parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
    transcript = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
    if not transcript:
        raise RuntimeError("Empty Gemini transcript")
    return model, transcript


async def _hearing_route(audio_data: bytes, filename: str, mime: str, language: str) -> dict:
    errors = []
    for name in _hearing_provider_order():
        p_start = time.perf_counter()
        try:
            if name == "openai":
                model_used, transcript = await _hearing_openai(audio_data, filename, mime, language)
            elif name == "gemini":
                model_used, transcript = await _hearing_gemini(audio_data, mime, language)
            else:
                continue
            ms = max(1, int((time.perf_counter() - p_start) * 1000))
            _log_provider(f"hearing:{name}", model_used, "SUCCESS", ms)
            return {
                "success": True,
                "provider": name,
                "model": model_used,
                "latency_ms": ms,
                "transcript": transcript,
                "mime_type": mime,
                "audio_bytes": len(audio_data),
                "stored_permanently": False,
                "version": HEARING_VERSION,
            }
        except Exception as exc:
            ms = max(1, int((time.perf_counter() - p_start) * 1000))
            err_kind = type(exc).__name__
            _log_provider(f"hearing:{name}", "", "ERROR", ms, err_kind)
            errors.append({"provider": name, "error": err_kind})
    raise HTTPException(
        status_code=503,
        detail={"message": "No configured speech transcription provider succeeded", "provider_errors": errors},
    )


@app.post("/api/hearing/transcribe")
async def hearing_transcribe_api(
    audio: UploadFile = File(...),
    language: str = Form("auto"),
    _actor: str = Depends(require_admin),
):
    if language not in ("auto", "hi", "en"):
        raise HTTPException(status_code=400, detail="Language must be auto, hi or en")
    filename, mime = _hearing_resolve_mime(audio)
    audio_data = await audio.read(HEARING_MAX_BYTES + 1)
    if not audio_data:
        raise HTTPException(status_code=400, detail="Empty audio file")
    if len(audio_data) > HEARING_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Audio maximum size is 20 MB")
    return await _hearing_route(audio_data, filename, mime, language)


@app.post("/api/hearing/ask")
async def hearing_ask_api(
    audio: UploadFile = File(...),
    language: str = Form("auto"),
    conversation_id: str | None = Form(None),
    _actor: str = Depends(require_admin),
):
    if language not in ("auto", "hi", "en"):
        raise HTTPException(status_code=400, detail="Language must be auto, hi or en")
    filename, mime = _hearing_resolve_mime(audio)
    audio_data = await audio.read(HEARING_MAX_BYTES + 1)
    if not audio_data:
        raise HTTPException(status_code=400, detail="Empty audio file")
    if len(audio_data) > HEARING_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Audio maximum size is 20 MB")
    st_result = await _hearing_route(audio_data, filename, mime, language)
    brain_request = ChatRequest(
        message=st_result["transcript"],
        conversation_id=(conversation_id or "").strip() or None,
    )
    brain_result = await chat(brain_request, _actor=_actor)
    return {
        "success": True,
        "transcript": st_result["transcript"],
        "transcription_provider": st_result["provider"],
        "transcription_model": st_result["model"],
        "audio_bytes": st_result["audio_bytes"],
        "latency_ms": st_result["latency_ms"],
        "stored_permanently": False,
        "brain_response": brain_result,
        "version": HEARING_VERSION,
    }


@app.get("/api/hearing/health")
async def hearing_health():
    return {
        "module": "ULTRA ASI Hearing Brain",
        "version": HEARING_VERSION,
        "status": "ready",
        "providers": _hearing_provider_order(),
        "max_audio_size_mb": 20,
        "supported_formats": ["MP3", "WAV", "M4A", "MP4", "WebM", "OGG", "FLAC", "AAC"],
        "permanent_audio_storage": False,
    }


HEARING_HTML = r"""<!DOCTYPE html>
<html lang="hi"><head><meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>ULTRA ASI Hearing Brain</title>
<style>*{box-sizing:border-box}body{background:#080d18;color:#e6eef8;font-family:system-ui,sans-serif;padding:18px;margin:0}.wrap{max-width:650px;margin:auto}h1{color:#48d7bb}.card{background:#0f1b2d;border:1px solid #1e3352;padding:16px;border-radius:16px;margin-top:12px}input,select,button{width:100%;padding:12px;margin-top:8px;border-radius:10px;border:1px solid #284266;background:#08101c;color:#e6eef8;font-size:15px}button{background:#0284c7;border:0;font-weight:600;min-height:46px}button:disabled{opacity:.5}.answer{white-space:pre-wrap;line-height:1.55;overflow-wrap:anywhere}.small{color:#94a3b8;font-size:13px}</style>
</head><body><div class="wrap">
<h1>ULTRA ASI · Hearing Brain</h1><p class="small">Phase 16.4 · Port 8016 · MP3/WAV/M4A/WebM/OGG/FLAC ≤ 20 MB · In-Memory Only</p>
<div class="card"><label class="small">Admin Token</label><input id="token" type="password" placeholder="Private admin token"/>
<label class="small" style="display:block;margin-top:10px">Conversation ID (optional)</label><input id="convId" type="text" placeholder="cv-xxxxxxxxxxxx"/></div>
<div class="card"><select id="language"><option value="auto">Automatic</option><option value="hi">Hindi</option><option value="en">English</option></select>
<input type="file" id="audio" accept="audio/*"/>
<button id="btnTrans" onclick="sendAudio(false)">आवाज को Text में बदलें</button>
<button id="btnAsk" onclick="sendAudio(true)">आवाज सुनकर AI से जवाब लें</button></div>
<div class="card"><div id="status" class="small">Ready</div><hr style="border-color:#1e3352"/><div id="answer" class="answer">Audio चुनकर शुरू करें।</div></div>
</div><script>
async function sendAudio(askBrain){const f=audio.files[0];if(!f){alert("पहले Audio File चुनें");return;}if(f.size>20*1024*1024){alert("Max 20 MB");return;}btnTrans.disabled=true;btnAsk.disabled=true;status.textContent="Audio processing...";answer.textContent="";const fd=new FormData();fd.append("audio",f);fd.append("language",language.value);if(askBrain&&convId.value.trim())fd.append("conversation_id",convId.value.trim());const h=token.value.trim()?{"X-Admin-Token":token.value.trim()}:{};try{const r=await fetch(askBrain?"/api/hearing/ask":"/api/hearing/transcribe",{method:"POST",headers:h,body:fd});const d=await r.json();if(!r.ok)throw new Error(d.detail?.message||d.detail||"Request failed");status.textContent="Success · "+(d.transcription_provider||d.provider)+" ("+(d.latency_ms||0)+"ms)";let out="Transcript:\n"+d.transcript;if(d.brain_response){if(d.brain_response.conversation_id)convId.value=d.brain_response.conversation_id;out+="\n\nAI Response:\n"+(d.brain_response.reply||JSON.stringify(d.brain_response,null,2));}answer.textContent=out;}catch(e){status.textContent="Error";answer.textContent=e.message;}finally{btnTrans.disabled=false;btnAsk.disabled=false;}}
</script></body></html>"""


@app.get("/hearing", response_class=HTMLResponse)
async def hearing_page():
    return HTMLResponse(HEARING_HTML)


# ============================================================
# PHASE 16.5: DIGITAL HANDS & EXECUTION BRAIN
# Approval-gated workspace file creation + AST-only syntax check
# ============================================================

import ast as _ast
import hashlib as _hashlib
from pathlib import Path as _Path
from fastapi import Query as _Query

EXECUTION_VERSION = "16.5"
EXECUTION_DB = _Path(os.getenv("EXECUTION_DB", "ultra_asi_execution.db"))
EXECUTION_WORKSPACE = _Path(os.getenv("ULTRA_WORKSPACE", "ultra_workspace")).resolve()
EXEC_MAX_FILE_BYTES = 512 * 1024
EXEC_MAX_PATH_LENGTH = 180
EXEC_ALLOWED_EXT = {".py", ".md", ".txt", ".json", ".csv"}
EXEC_ALLOWED_ACTIONS = {"create_text_file", "python_syntax_check"}
EXECUTION_WORKSPACE.mkdir(parents=True, exist_ok=True)


def _exec_db():
    conn = sqlite3.connect(str(EXECUTION_DB), timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def _exec_init():
    with _exec_db() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS execution_proposals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                payload TEXT NOT NULL,
                payload_sha256 TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'PENDING',
                result TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS execution_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event TEXT NOT NULL,
                proposal_id INTEGER,
                details TEXT,
                created_at TEXT NOT NULL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS execution_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                status TEXT NOT NULL DEFAULT 'PLANNED',
                plan TEXT,
                created_at TEXT NOT NULL
            )"""
        )


_exec_init()


def _exec_sha256(text: str) -> str:
    return _hashlib.sha256(text.encode("utf-8")).hexdigest()


def _exec_audit(event: str, proposal_id: int | None = None, details: dict | None = None):
    with _exec_db() as conn:
        conn.execute(
            "INSERT INTO execution_audit (event, proposal_id, details, created_at) VALUES (?, ?, ?, ?)",
            (event, proposal_id, json.dumps(details or {}, ensure_ascii=False), _now()),
        )


def _exec_safe_path(relative_path: str) -> _Path:
    if not relative_path or not isinstance(relative_path, str):
        raise HTTPException(status_code=400, detail="File path required")
    if len(relative_path) > EXEC_MAX_PATH_LENGTH or "\\" in relative_path or "\x00" in relative_path:
        raise HTTPException(status_code=400, detail="Invalid path")
    rel = _Path(relative_path)
    if rel.is_absolute() or not rel.parts or any(p in ("..", ".", "") for p in rel.parts):
        raise HTTPException(status_code=400, detail="Path traversal blocked")
    if rel.suffix.lower() not in EXEC_ALLOWED_EXT:
        raise HTTPException(status_code=415, detail="File extension not allowed")
    target = (EXECUTION_WORKSPACE / rel).resolve()
    if not target.is_relative_to(EXECUTION_WORKSPACE) or target == EXECUTION_WORKSPACE:
        raise HTTPException(status_code=403, detail="Workspace escape blocked")
    cur = EXECUTION_WORKSPACE
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise HTTPException(status_code=403, detail="Symlinks are forbidden")
    return target


class ExecutionProposalRequest(BaseModel):
    action: str
    path: str | None = None
    content: str | None = None
    code: str | None = None


class ExecutionTaskRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)


class ExecutionDecisionRequest(BaseModel):
    decision: str


def _exec_validate(action: str, payload: dict):
    if action not in EXEC_ALLOWED_ACTIONS:
        raise HTTPException(status_code=400, detail="Action is not in the approved allowlist")
    if action == "create_text_file":
        content = payload.get("content")
        if not isinstance(content, str):
            raise HTTPException(status_code=400, detail="File content must be text")
        if len(content.encode("utf-8")) > EXEC_MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="File exceeds 512 KB maximum size")
        _exec_safe_path(payload.get("path") or "")
    elif action == "python_syntax_check":
        code = payload.get("code")
        if not isinstance(code, str) or not code.strip():
            raise HTTPException(status_code=400, detail="Python code is required")
        if len(code.encode("utf-8")) > EXEC_MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="Code exceeds 512 KB maximum size")


def _exec_run_allowlisted(action: str, payload: dict) -> dict:
    _exec_validate(action, payload)
    if action == "create_text_file":
        target = _exec_safe_path(payload["path"])
        if target.exists():
            raise RuntimeError("File already exists; overwrite is disabled")
        target.parent.mkdir(parents=True, exist_ok=True)
        target = _exec_safe_path(payload["path"])
        with open(target, "x", encoding="utf-8") as fh:
            fh.write(payload["content"])
        return {
            "success": True,
            "action": action,
            "path": str(target.relative_to(EXECUTION_WORKSPACE)),
            "bytes": target.stat().st_size,
        }
    try:
        _ast.parse(payload["code"], filename="<ultra_asi_candidate>")
        return {
            "success": True,
            "action": action,
            "syntax": "valid",
            "executed": False,
            "message": "Python syntax is valid (AST parse only, not executed).",
        }
    except SyntaxError as exc:
        return {
            "success": False,
            "action": action,
            "syntax": "invalid",
            "executed": False,
            "error": str(exc),
            "line": exc.lineno,
        }


@app.get("/api/execution/health")
async def execution_health():
    return {
        "module": "ULTRA ASI Digital Hands",
        "version": EXECUTION_VERSION,
        "status": "ready",
        "workspace": str(EXECUTION_WORKSPACE),
        "allowed_actions": sorted(EXEC_ALLOWED_ACTIONS),
        "allowed_extensions": sorted(EXEC_ALLOWED_EXT),
        "max_file_bytes": EXEC_MAX_FILE_BYTES,
        "shell_access": False,
        "arbitrary_code_execution": False,
        "approval_required": True,
        "file_overwrite": False,
    }


@app.post("/api/execution/tasks")
async def execution_create_task(request: ExecutionTaskRequest, _actor: str = Depends(require_admin)):
    plan = [
        {"step": 1, "name": "Understand", "description": "Understand the requested objective."},
        {"step": 2, "name": "Plan", "description": "Break the objective into smaller safe steps."},
        {"step": 3, "name": "Prepare", "description": "Prepare the required files or code drafts."},
        {"step": 4, "name": "Validate", "description": "Check path rules, size caps, and syntax."},
        {"step": 5, "name": "Approval", "description": "Ask the owner before executing."},
        {"step": 6, "name": "Complete", "description": "Execute only approved allowlisted actions."},
    ]
    with _exec_db() as conn:
        cur = conn.execute(
            "INSERT INTO execution_tasks (title, description, status, plan, created_at) VALUES (?, ?, 'PLANNED', ?, ?)",
            (request.title.strip(), request.description.strip(), json.dumps(plan, ensure_ascii=False), _now()),
        )
        tid = cur.lastrowid
    _exec_audit("TASK_CREATED", details={"task_id": tid})
    return {"success": True, "task_id": tid, "title": request.title.strip(), "status": "PLANNED", "plan": plan}


@app.get("/api/execution/tasks")
async def execution_list_tasks(_actor: str = Depends(require_admin)):
    with _exec_db() as conn:
        rows = conn.execute("SELECT * FROM execution_tasks ORDER BY id DESC LIMIT 100").fetchall()
    return {
        "tasks": [
            {
                "id": r["id"],
                "title": r["title"],
                "description": r["description"],
                "status": r["status"],
                "plan": json.loads(r["plan"] or "[]"),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


@app.post("/api/execution/propose")
async def execution_propose(request: ExecutionProposalRequest, _actor: str = Depends(require_admin)):
    payload = request.model_dump(exclude={"action"}, exclude_none=True)
    _exec_validate(request.action, payload)
    payload_str = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    digest = _exec_sha256(payload_str)
    ts = _now()
    with _exec_db() as conn:
        cur = conn.execute(
            "INSERT INTO execution_proposals (action, payload, payload_sha256, status, created_at, updated_at) VALUES (?, ?, ?, 'PENDING', ?, ?)",
            (request.action, payload_str, digest, ts, ts),
        )
        pid = cur.lastrowid
    _exec_audit("ACTION_PROPOSED", pid, {"action": request.action, "sha256": digest[:16]})
    return {
        "success": True,
        "proposal_id": pid,
        "status": "PENDING",
        "payload_sha256": digest,
        "requires_owner_approval": True,
        "message": "Action saved. Nothing has been executed yet.",
    }


@app.get("/api/execution/proposals")
async def execution_list_proposals(_actor: str = Depends(require_admin)):
    with _exec_db() as conn:
        rows = conn.execute("SELECT * FROM execution_proposals ORDER BY id DESC LIMIT 100").fetchall()
    out = []
    for r in rows:
        p = json.loads(r["payload"] or "{}")
        out.append(
            {
                "id": r["id"],
                "action": r["action"],
                "target": p.get("path") or "(python snippet)",
                "payload_sha256": r["payload_sha256"],
                "status": r["status"],
                "result": json.loads(r["result"]) if r["result"] else None,
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
        )
    return {"proposals": out}


@app.post("/api/execution/proposals/{proposal_id}/decision")
async def execution_decide(
    proposal_id: int,
    request: ExecutionDecisionRequest,
    _actor: str = Depends(require_admin),
):
    decision = request.decision.strip().upper()
    if decision not in ("APPROVE", "REJECT"):
        raise HTTPException(status_code=400, detail="Decision must be APPROVE or REJECT")
    with _exec_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM execution_proposals WHERE id = ?", (proposal_id,)).fetchone()
        if not row:
            conn.rollback()
            raise HTTPException(status_code=404, detail="Proposal not found")
        if row["status"] != "PENDING":
            conn.rollback()
            raise HTTPException(status_code=409, detail="Proposal has already been decided")
        if decision == "REJECT":
            conn.execute(
                "UPDATE execution_proposals SET status='REJECTED', updated_at=? WHERE id=? AND status='PENDING'",
                (_now(), proposal_id),
            )
            conn.commit()
            _exec_audit("ACTION_REJECTED", proposal_id)
            return {"success": True, "status": "REJECTED", "executed": False}
        conn.execute(
            "UPDATE execution_proposals SET status='EXECUTING', updated_at=? WHERE id=? AND status='PENDING'",
            (_now(), proposal_id),
        )
        conn.commit()
        action = row["action"]
        payload_str = row["payload"]
        digest = row["payload_sha256"]

    if digest and _exec_sha256(payload_str) != digest:
        status = "FAILED"
        result = {"success": False, "error": "IntegrityError", "message": "Payload digest mismatch"}
    else:
        try:
            result = _exec_run_allowlisted(action, json.loads(payload_str))
            status = "COMPLETED" if result.get("success") else "FAILED"
        except Exception as exc:
            status = "FAILED"
            result = {"success": False, "error": type(exc).__name__, "message": str(exc)[:300]}

    with _exec_db() as conn:
        conn.execute(
            "UPDATE execution_proposals SET status=?, result=?, updated_at=? WHERE id=?",
            (status, json.dumps(result, ensure_ascii=False), _now(), proposal_id),
        )
    _exec_audit(f"ACTION_{status}", proposal_id, result)
    return {"success": status == "COMPLETED", "status": status, "result": result}


@app.get("/api/execution/files")
async def execution_list_files(_actor: str = Depends(require_admin)):
    files = []
    for path in sorted(EXECUTION_WORKSPACE.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        resolved = path.resolve()
        if not resolved.is_relative_to(EXECUTION_WORKSPACE):
            continue
        files.append({"path": str(resolved.relative_to(EXECUTION_WORKSPACE)), "size": resolved.stat().st_size})
        if len(files) >= 200:
            break
    return {"workspace": str(EXECUTION_WORKSPACE), "files": files}


@app.get("/api/execution/files/read")
async def execution_read_file(
    path: str = _Query(..., min_length=1, max_length=EXEC_MAX_PATH_LENGTH),
    _actor: str = Depends(require_admin),
):
    target = _exec_safe_path(path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    if target.stat().st_size > EXEC_MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="File too large")
    try:
        content = target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=415, detail="File is not UTF-8 text")
    return {"path": path, "content": content, "bytes": target.stat().st_size}


@app.get("/api/execution/audit")
async def execution_get_audit(_actor: str = Depends(require_admin)):
    with _exec_db() as conn:
        rows = conn.execute("SELECT * FROM execution_audit ORDER BY id DESC LIMIT 200").fetchall()
    return {
        "audit": [
            {
                "id": r["id"],
                "event": r["event"],
                "proposal_id": r["proposal_id"],
                "details": json.loads(r["details"] or "{}"),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


EXECUTION_HTML = r"""<!DOCTYPE html>
<html lang="hi"><head><meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>ULTRA ASI Digital Hands</title>
<style>*{box-sizing:border-box}body{background:#080d18;color:#e6eef8;font-family:system-ui,sans-serif;padding:18px;margin:0}.wrap{max-width:720px;margin:auto}h1{color:#fbbf24}.card{background:#0f1b2d;border:1px solid #1e3352;padding:16px;border-radius:16px;margin-top:12px}input,textarea,select,button{width:100%;padding:11px;margin-top:8px;border-radius:10px;border:1px solid #284266;background:#08101c;color:#e6eef8;font-size:14px}button{background:#0284c7;border:0;font-weight:600;min-height:44px}.ok{background:#059669}.bad{background:#b83245}.row{display:flex;gap:8px}.small{color:#94a3b8;font-size:13px}pre{white-space:pre-wrap;background:#060a12;padding:10px;border-radius:10px;overflow-wrap:anywhere}</style>
</head><body><div class="wrap">
<h1>ULTRA ASI · Digital Hands</h1><p class="small">Phase 16.5 · Port 8016 · No Shell · Approval Required</p>
<div class="card"><input id="token" type="password" placeholder="Admin Token"/><button onclick="refreshAll()">Refresh Proposals & Files</button></div>
<div class="card"><select id="action"><option value="create_text_file">create_text_file</option><option value="python_syntax_check">python_syntax_check</option></select>
<input id="fpath" placeholder="hello.py"/><textarea id="body" rows="5" placeholder="print('Hello ULTRA ASI')"></textarea>
<button onclick="propose()">Save Proposal</button></div>
<div class="card"><h3>Proposals</h3><div id="proposals" class="small">Enter token and refresh.</div></div>
<div class="card"><h3>Files</h3><div id="files" class="small">Enter token and refresh.</div><pre id="viewer" style="display:none"></pre></div>
</div><script>
function hdr(x){const h=Object.assign({},x||{});if(token.value.trim())h["X-Admin-Token"]=token.value.trim();return h;}
async function propose(){const a=action.value;const p=a==="create_text_file"?{action:a,path:fpath.value.trim(),content:body.value}:{action:a,code:body.value};const r=await fetch("/api/execution/propose",{method:"POST",headers:hdr({"Content-Type":"application/json"}),body:JSON.stringify(p)});const d=await r.json();alert(r.ok?("Proposal #"+d.proposal_id+" saved"):(d.detail||"Error"));if(r.ok)refreshAll();}
async function decide(id,dec){const r=await fetch("/api/execution/proposals/"+id+"/decision",{method:"POST",headers:hdr({"Content-Type":"application/json"}),body:JSON.stringify({decision:dec})});const d=await r.json();alert(r.ok?("Status: "+d.status):(d.detail||"Error"));refreshAll();}
async function readFile(p){const r=await fetch("/api/execution/files/read?path="+encodeURIComponent(p),{headers:hdr()});const d=await r.json();viewer.style.display="block";viewer.textContent=r.ok?("--- "+d.path+" ---\n"+d.content):(d.detail||"Error");}
async function refreshAll(){const pr=await fetch("/api/execution/proposals",{headers:hdr()});const pd=await pr.json();proposals.innerHTML="";if(!pr.ok){proposals.textContent=pd.detail||"Unauthorized";return;}(pd.proposals||[]).forEach(x=>{const div=document.createElement("div");div.style.marginTop="10px";const head=document.createElement("div");const idB=document.createElement("b");idB.textContent="#"+x.id;const stB=document.createElement("b");stB.textContent=x.status;head.append(idB," "+x.action+" · "+(x.target||"")+" · ",stB);div.append(head);if(x.status==="PENDING"){const row=document.createElement("div");row.className="row";const b1=document.createElement("button");b1.className="ok";b1.textContent="APPROVE";b1.onclick=()=>decide(x.id,"APPROVE");const b2=document.createElement("button");b2.className="bad";b2.textContent="REJECT";b2.onclick=()=>decide(x.id,"REJECT");row.append(b1,b2);div.append(row);}proposals.append(div);});const fr=await fetch("/api/execution/files",{headers:hdr()});const fd=await fr.json();files.innerHTML="";(fd.files||[]).forEach(f=>{const b=document.createElement("button");b.textContent=f.path+" ("+f.size+" B)";b.onclick=()=>readFile(f.path);files.append(b);});}
</script></body></html>"""


@app.get("/execution", response_class=HTMLResponse)
async def execution_page():
    return HTMLResponse(EXECUTION_HTML)


# Phase 16.8: Multi-Agent Intelligence Router
try:
    import sys as _sys
    _root = str(Path(__file__).resolve().parent.parent)
    if _root not in _sys.path:
        _sys.path.insert(0, _root)
    from ultra_asi.agents.multi_agent import router as multi_agent_16_8_router
    app.include_router(multi_agent_16_8_router)
except Exception:
    pass


# System Health & Status Router (/api/system/status)
try:
    from ultra_asi.system_status import router as system_status_router
    app.include_router(system_status_router)
except Exception:
    pass


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8016")))

