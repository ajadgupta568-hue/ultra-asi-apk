"""Phase 16.1 Cloud Brain + Multi-Provider AI Router (FastAPI + SQLAlchemy SQLite).

Implements free-first, owner-controlled provider routing with persistent
conversations, message history, provider health/latency logging, stats,
mobile dashboard UI, and honest HTTP 503 failover (no fake/mock replies).

Providers supported (configured strictly via server environment variables):
  - ollama            : OLLAMA_BASE_URL, OLLAMA_MODEL
  - gemini            : GEMINI_API_KEY, GEMINI_FAST_MODEL, GEMINI_PRIMARY_MODEL
  - openai_compatible : OPENAI_BASE_URL, OPENAI_API_KEY, OPENAI_MODEL (alias: "openai")

Authentication:
  - Accepts either `Authorization: Bearer <token>` or `X-Admin-Token: <token>`
  - Compared in constant time against OWNER_TOKEN_SECRET or ADMIN_TOKEN env var.
  - Fails closed (HTTP 503) if no server secret is configured.
"""

from __future__ import annotations

import hmac
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .database import get_db
from .models import (
    AuditLogRecord,
    BrainConversationRecord,
    BrainMessageRecord,
    BrainProviderLogRecord,
    OwnerSettings,
)

router = APIRouter(prefix="/api/v1/cloud-brain", tags=["Cloud Brain (Phase 16.1)"])

TaskKind = Literal["fast_chat", "deep_reasoning", "coding", "structured_json", "vision"]
ProviderId = Literal["auto", "ollama", "openai_compatible", "openai", "gemini"]

DEFAULT_SYSTEM_PROMPT = (
    "You are ULTRA ASI assistant. Be honest, never claim consciousness or "
    "actual ASI, never pretend external actions were executed, and match the "
    "owner's language (Hindi Devanagari or English)."
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _request_timeout() -> float:
    raw = os.getenv("AI_TIMEOUT", "30").strip()
    try:
        return max(3.0, min(120.0, float(raw)))
    except ValueError:
        return 30.0


def _max_history() -> int:
    raw = os.getenv("MAX_HISTORY", "12").strip()
    try:
        return max(2, min(40, int(raw)))
    except ValueError:
        return 12


def _normalize_provider(name: str) -> str:
    clean = name.strip().lower()
    if clean == "openai":
        return "openai_compatible"
    return clean


def _provider_order_env() -> list[str]:
    raw = os.getenv("PROVIDER_ORDER", "ollama,gemini,openai_compatible")
    items = [_normalize_provider(p) for p in raw.split(",") if p.strip()]
    valid = [p for p in items if p in ("ollama", "gemini", "openai_compatible")]
    # Preserve order without duplicates
    seen: set[str] = set()
    ordered: list[str] = []
    for p in valid:
        if p not in seen:
            seen.add(p)
            ordered.append(p)
    return ordered or ["ollama", "gemini", "openai_compatible"]


def _require_brain_token(
    authorization: str | None = Header(default=None),
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> str:
    configured = (
        os.getenv("OWNER_TOKEN_SECRET", "").strip()
        or os.getenv("ADMIN_TOKEN", "").strip()
    )
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OWNER_TOKEN_SECRET or ADMIN_TOKEN is not configured on the server.",
        )

    provided = ""
    if x_admin_token:
        provided = x_admin_token.strip()
    elif authorization and authorization.startswith("Bearer "):
        provided = authorization.removeprefix("Bearer ").strip()

    if not provided:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing owner/admin token (Authorization: Bearer or X-Admin-Token).",
        )
    if not hmac.compare_digest(provided, configured):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid owner/admin token.",
        )
    return "OWNER"


def _ollama_url() -> str:
    return os.getenv("OLLAMA_BASE_URL", "").strip().rstrip("/")


def _ollama_model() -> str:
    return os.getenv("OLLAMA_MODEL", "llama3.2").strip()


def _openai_url() -> str:
    return os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")


def _openai_key() -> str:
    return os.getenv("OPENAI_API_KEY", "").strip()


def _openai_model() -> str:
    return os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()


def _gemini_key() -> str:
    return os.getenv("GEMINI_API_KEY", "").strip()


def _gemini_model(task_kind: TaskKind = "deep_reasoning") -> str:
    if task_kind == "fast_chat":
        return os.getenv("GEMINI_FAST_MODEL", "gemini-3.5-flash-lite").strip()
    return os.getenv("GEMINI_PRIMARY_MODEL", "gemini-4-hydrogen").strip()


def _allow_cloud_ai() -> bool:
    return os.getenv("ALLOW_CLOUD_AI", "true").strip().lower() == "true"


def _ensure_not_stopped(db: Session) -> None:
    settings = db.get(OwnerSettings, 1)
    if settings and settings.emergency_stop:
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Emergency STOP is active. Release lock before routing AI requests.",
        )


def _record_provider_log(
    db: Session,
    provider: str,
    model: str,
    call_status: str,
    latency_ms: int,
    error: str = "",
) -> None:
    db.add(
        BrainProviderLogRecord(
            id=f"pl-{uuid.uuid4().hex[:12]}",
            provider=provider,
            model=model[:80],
            status=call_status[:24],
            latency_ms=max(0, int(latency_ms)),
            error=(error or "")[:600],
            created_at=_utcnow(),
        )
    )


class ProviderStatus(BaseModel):
    provider: str
    configured: bool
    cost_tier: str
    model: str
    note: str


class RouteRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=12000)
    task_kind: TaskKind = "fast_chat"
    preferred_provider: ProviderId = "auto"
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1200, ge=50, le=8000)
    system_prompt: str = Field(default=DEFAULT_SYSTEM_PROMPT, max_length=4000)


class RouteResponse(BaseModel):
    provider_used: str
    model_used: str
    used_fallback: bool
    attempted_providers: list[str]
    latency_ms: int
    reply: str
    external_action_executed: bool = False


class ConversationCreateRequest(BaseModel):
    title: str = Field(default="New Conversation", min_length=1, max_length=160)
    system_prompt: str = Field(default="", max_length=4000)


class ConversationSummary(BaseModel):
    id: str
    title: str
    message_count: int
    updated_at: str


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    provider: str
    model: str
    latency_ms: int
    created_at: str


class ConversationDetail(BaseModel):
    id: str
    title: str
    system_prompt: str
    created_at: str
    updated_at: str
    messages: list[MessageOut]


class BrainChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    conversation_id: str | None = None
    system_prompt: str = Field(default="", max_length=4000)
    preferred_provider: ProviderId = "auto"
    task_kind: TaskKind = "fast_chat"
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1200, ge=50, le=8000)


class BrainChatResponse(BaseModel):
    conversation_id: str
    provider_used: str
    model_used: str
    used_fallback: bool
    attempted_providers: list[str]
    latency_ms: int
    reply: str
    external_action_executed: bool = False


class ProviderLogOut(BaseModel):
    id: str
    provider: str
    model: str
    status: str
    latency_ms: int
    error: str
    created_at: str


class BrainStatsOut(BaseModel):
    conversations: int
    messages: int
    provider_calls: int
    success_calls: int
    failed_calls: int
    avg_latency_ms: int
    configured_providers: int
    provider_order: list[str]
    timeout_seconds: float
    max_history: int


def list_provider_statuses() -> list[ProviderStatus]:
    cloud_allowed = _allow_cloud_ai()
    return [
        ProviderStatus(
            provider="ollama",
            configured=bool(_ollama_url()),
            cost_tier="FREE_SELF_HOSTED",
            model=_ollama_model(),
            note="Set OLLAMA_BASE_URL on server for local/free inference.",
        ),
        ProviderStatus(
            provider="gemini",
            configured=cloud_allowed and bool(_gemini_key()),
            cost_tier="CLOUD_API",
            model=_gemini_model("deep_reasoning"),
            note="Requires GEMINI_API_KEY on server (Android app uses Firebase AI Logic with no key).",
        ),
        ProviderStatus(
            provider="openai_compatible",
            configured=cloud_allowed and bool(_openai_key()),
            cost_tier="CONFIGURED_API",
            model=_openai_model(),
            note="Requires OPENAI_API_KEY on server and ALLOW_CLOUD_AI=true.",
        ),
    ]


def select_provider_order(task_kind: TaskKind, preferred: ProviderId) -> list[str]:
    norm = _normalize_provider(preferred)
    if norm != "auto":
        return [norm]
    base_order = _provider_order_env()
    if task_kind in ("deep_reasoning", "coding", "vision"):
        return base_order
    return base_order


async def _call_ollama(
    messages: list[dict[str, str]],
    temperature: float,
    max_tokens: int,
) -> tuple[str, str]:
    base_url = _ollama_url()
    if not base_url:
        raise RuntimeError("OLLAMA_BASE_URL not configured.")
    model = _ollama_model()
    payload = {
        "model": model,
        "stream": False,
        "messages": messages,
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens,
        },
    }
    async with httpx.AsyncClient(timeout=_request_timeout()) as client:
        resp = await client.post(f"{base_url}/api/chat", json=payload)
        resp.raise_for_status()
        data = resp.json()
        text = ((data.get("message") or {}).get("content") or "").strip()
        if not text:
            raise RuntimeError("Ollama returned empty reply.")
        return model, text


async def _call_openai_compatible(
    messages: list[dict[str, str]],
    temperature: float,
    max_tokens: int,
) -> tuple[str, str]:
    api_key = _openai_key()
    if not api_key or not _allow_cloud_ai():
        raise RuntimeError("OpenAI-compatible adapter is disabled or missing OPENAI_API_KEY.")
    model = _openai_model()
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    async with httpx.AsyncClient(timeout=_request_timeout()) as client:
        resp = await client.post(f"{_openai_url()}/chat/completions", headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or []
        text = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
        if not text:
            raise RuntimeError("OpenAI-compatible provider returned empty reply.")
        return model, text


async def _call_gemini_rest(
    system_prompt: str,
    history: list[dict[str, str]],
    task_kind: TaskKind,
    temperature: float,
    max_tokens: int,
) -> tuple[str, str]:
    api_key = _gemini_key()
    if not api_key or not _allow_cloud_ai():
        raise RuntimeError("Gemini REST adapter is disabled or missing GEMINI_API_KEY.")
    model = _gemini_model(task_kind)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    contents = []
    for m in history:
        role = "model" if m["role"] == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": m["content"]}]})
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        },
    }
    async with httpx.AsyncClient(timeout=_request_timeout()) as client:
        resp = await client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        text = "".join(part.get("text", "") for part in parts).strip()
        if not text:
            raise RuntimeError("Gemini adapter returned empty reply.")
        return model, text


async def _dispatch_with_failover(
    db: Session,
    system_prompt: str,
    history: list[dict[str, str]],
    task_kind: TaskKind,
    preferred_provider: ProviderId,
    temperature: float,
    max_tokens: int,
) -> tuple[str, str, bool, list[str], int, str]:
    order = select_provider_order(task_kind, preferred_provider)
    attempted: list[str] = []
    errors: list[str] = []
    overall_start = time.perf_counter()
    full_messages = [{"role": "system", "content": system_prompt}, *history]

    for idx, provider in enumerate(order):
        attempted.append(provider)
        p_start = time.perf_counter()
        target_model = (
            _ollama_model()
            if provider == "ollama"
            else _openai_model()
            if provider == "openai_compatible"
            else _gemini_model(task_kind)
        )
        try:
            if provider == "ollama":
                model_used, reply = await _call_ollama(full_messages, temperature, max_tokens)
            elif provider == "openai_compatible":
                model_used, reply = await _call_openai_compatible(full_messages, temperature, max_tokens)
            elif provider == "gemini":
                model_used, reply = await _call_gemini_rest(
                    system_prompt, history, task_kind, temperature, max_tokens
                )
            else:
                continue

            p_ms = max(1, int((time.perf_counter() - p_start) * 1000))
            total_ms = max(1, int((time.perf_counter() - overall_start) * 1000))
            _record_provider_log(db, provider, model_used, "SUCCESS", p_ms)
            db.add(
                AuditLogRecord(
                    log_id=f"cb-{uuid.uuid4().hex[:12]}",
                    severity="INFO",
                    actor="CLOUD_BRAIN",
                    message_en=f"Routed {task_kind} via {provider}:{model_used} in {total_ms}ms.",
                    message_hi=f"{task_kind} को {provider}:{model_used} द्वारा {total_ms}ms में पूरा किया गया।",
                )
            )
            return provider, model_used, idx > 0, attempted, total_ms, reply
        except Exception as exc:
            p_ms = max(1, int((time.perf_counter() - p_start) * 1000))
            err_text = str(exc)[:300]
            errors.append(f"{provider}: {err_text}")
            _record_provider_log(db, provider, target_model, "ERROR", p_ms, err_text)

    db.commit()
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="No configured AI provider succeeded. " + " | ".join(errors[:4]),
    )


@router.get("/providers", response_model=list[ProviderStatus])
def get_providers(_actor: str = Depends(_require_brain_token)):
    return list_provider_statuses()


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(
    limit: int = Query(default=30, ge=1, le=100),
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(BrainConversationRecord)
        .order_by(BrainConversationRecord.updated_at.desc())
        .limit(limit)
        .all()
    )
    out: list[ConversationSummary] = []
    for row in rows:
        count = (
            db.query(func.count(BrainMessageRecord.id))
            .filter(BrainMessageRecord.conversation_id == row.id)
            .scalar()
            or 0
        )
        out.append(
            ConversationSummary(
                id=row.id,
                title=row.title,
                message_count=int(count),
                updated_at=row.updated_at.isoformat() if row.updated_at else "",
            )
        )
    return out


@router.post("/conversations", response_model=ConversationSummary, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreateRequest,
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    now = _utcnow()
    conv = BrainConversationRecord(
        id=f"cv-{uuid.uuid4().hex[:12]}",
        title=payload.title.strip(),
        system_prompt=payload.system_prompt.strip(),
        created_at=now,
        updated_at=now,
    )
    db.add(conv)
    db.commit()
    return ConversationSummary(
        id=conv.id,
        title=conv.title,
        message_count=0,
        updated_at=now.isoformat(),
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: str,
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    conv = db.get(BrainConversationRecord, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    msgs = (
        db.query(BrainMessageRecord)
        .filter(BrainMessageRecord.conversation_id == conversation_id)
        .order_by(BrainMessageRecord.created_at.asc())
        .all()
    )
    return ConversationDetail(
        id=conv.id,
        title=conv.title,
        system_prompt=conv.system_prompt,
        created_at=conv.created_at.isoformat() if conv.created_at else "",
        updated_at=conv.updated_at.isoformat() if conv.updated_at else "",
        messages=[
            MessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                provider=m.provider,
                model=m.model,
                latency_ms=m.latency_ms,
                created_at=m.created_at.isoformat() if m.created_at else "",
            )
            for m in msgs
        ],
    )


@router.delete("/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    conv = db.get(BrainConversationRecord, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    db.query(BrainMessageRecord).filter(
        BrainMessageRecord.conversation_id == conversation_id
    ).delete()
    db.delete(conv)
    db.commit()
    return {"deleted": conversation_id}


@router.post("/chat", response_model=BrainChatResponse)
async def cloud_brain_chat(
    payload: BrainChatRequest,
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    _ensure_not_stopped(db)
    now = _utcnow()
    conv: BrainConversationRecord | None = None
    if payload.conversation_id:
        conv = db.get(BrainConversationRecord, payload.conversation_id)
    if conv is None:
        conv = BrainConversationRecord(
            id=f"cv-{uuid.uuid4().hex[:12]}",
            title=payload.message.strip()[:72] or "New Conversation",
            system_prompt=payload.system_prompt.strip(),
            created_at=now,
            updated_at=now,
        )
        db.add(conv)
        db.flush()

    system_prompt = (
        payload.system_prompt.strip()
        or conv.system_prompt.strip()
        or DEFAULT_SYSTEM_PROMPT
    )

    user_msg = BrainMessageRecord(
        id=f"msg-{uuid.uuid4().hex[:12]}",
        conversation_id=conv.id,
        role="user",
        content=payload.message.strip(),
        created_at=now,
    )
    db.add(user_msg)
    conv.updated_at = now
    db.commit()

    recent = (
        db.query(BrainMessageRecord)
        .filter(BrainMessageRecord.conversation_id == conv.id)
        .order_by(BrainMessageRecord.created_at.desc())
        .limit(_max_history())
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in reversed(recent)]

    provider_used, model_used, used_fallback, attempted, latency_ms, reply = (
        await _dispatch_with_failover(
            db=db,
            system_prompt=system_prompt,
            history=history,
            task_kind=payload.task_kind,
            preferred_provider=payload.preferred_provider,
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
        )
    )

    db.add(
        BrainMessageRecord(
            id=f"msg-{uuid.uuid4().hex[:12]}",
            conversation_id=conv.id,
            role="assistant",
            content=reply,
            provider=provider_used,
            model=model_used,
            latency_ms=latency_ms,
            created_at=_utcnow(),
        )
    )
    conv.updated_at = _utcnow()
    db.commit()

    return BrainChatResponse(
        conversation_id=conv.id,
        provider_used=provider_used,
        model_used=model_used,
        used_fallback=used_fallback,
        attempted_providers=attempted,
        latency_ms=latency_ms,
        reply=reply,
    )


@router.post("/route", response_model=RouteResponse)
async def route_prompt(
    payload: RouteRequest,
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    _ensure_not_stopped(db)
    history = [{"role": "user", "content": payload.prompt}]
    provider_used, model_used, used_fallback, attempted, latency_ms, reply = (
        await _dispatch_with_failover(
            db=db,
            system_prompt=payload.system_prompt or DEFAULT_SYSTEM_PROMPT,
            history=history,
            task_kind=payload.task_kind,
            preferred_provider=payload.preferred_provider,
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
        )
    )
    db.commit()
    return RouteResponse(
        provider_used=provider_used,
        model_used=model_used,
        used_fallback=used_fallback,
        attempted_providers=attempted,
        latency_ms=latency_ms,
        reply=reply,
    )


@router.get("/provider-logs", response_model=list[ProviderLogOut])
def get_provider_logs(
    limit: int = Query(default=30, ge=1, le=100),
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(BrainProviderLogRecord)
        .order_by(BrainProviderLogRecord.created_at.desc())
        .limit(limit)
        .all()
    )
    return [
        ProviderLogOut(
            id=r.id,
            provider=r.provider,
            model=r.model,
            status=r.status,
            latency_ms=r.latency_ms,
            error=r.error,
            created_at=r.created_at.isoformat() if r.created_at else "",
        )
        for r in rows
    ]


@router.get("/stats", response_model=BrainStatsOut)
def get_stats(
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    conversations = db.query(func.count(BrainConversationRecord.id)).scalar() or 0
    messages = db.query(func.count(BrainMessageRecord.id)).scalar() or 0
    provider_calls = db.query(func.count(BrainProviderLogRecord.id)).scalar() or 0
    success_calls = (
        db.query(func.count(BrainProviderLogRecord.id))
        .filter(BrainProviderLogRecord.status == "SUCCESS")
        .scalar()
        or 0
    )
    failed_calls = (
        db.query(func.count(BrainProviderLogRecord.id))
        .filter(BrainProviderLogRecord.status == "ERROR")
        .scalar()
        or 0
    )
    avg_latency = (
        db.query(func.avg(BrainProviderLogRecord.latency_ms))
        .filter(BrainProviderLogRecord.status == "SUCCESS")
        .scalar()
        or 0
    )
    statuses = list_provider_statuses()
    return BrainStatsOut(
        conversations=int(conversations),
        messages=int(messages),
        provider_calls=int(provider_calls),
        success_calls=int(success_calls),
        failed_calls=int(failed_calls),
        avg_latency_ms=int(avg_latency),
        configured_providers=sum(1 for p in statuses if p.configured),
        provider_order=_provider_order_env(),
        timeout_seconds=_request_timeout(),
        max_history=_max_history(),
    )


@router.get("/dashboard", response_class=HTMLResponse)
def brain_dashboard():
    """Mobile-friendly dark dashboard UI. Token is entered in browser memory only."""
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>ULTRA ASI — Phase 16.1 Cloud Brain</title>
<style>
  body{margin:0;background:#08101c;color:#e6eef8;font-family:system-ui,-apple-system,sans-serif;padding:16px}
  .wrap{max-width:760px;margin:0 auto}
  .card{background:#0f1b2d;border:1px solid #1e3352;border-radius:14px;padding:14px;margin-bottom:12px}
  h1{font-size:1.25rem;margin:0 0 6px;color:#38bdf8}
  h2{font-size:0.95rem;margin:0 0 8px;color:#fbbf24}
  .muted{color:#94a3b8;font-size:0.85rem}
  input,select,textarea,button{width:100%;box-sizing:border-box;border-radius:10px;border:1px solid #284266;background:#08101c;color:#e6eef8;padding:10px;margin-top:6px;font-size:0.95rem}
  button{background:#0284c7;border:none;font-weight:600;cursor:pointer;margin-top:10px;min-height:44px}
  .grid{display:grid;grid-template-columns:repeat(2,1fr);gap:8px}
  .stat{background:#08101c;border:1px solid #1e3352;border-radius:10px;padding:10px;text-align:center}
  .stat b{display:block;font-size:1.2rem;color:#34d399}
  pre{white-space:pre-wrap;word-break:break-word;background:#08101c;border-radius:10px;padding:10px;font-size:0.82rem;border:1px solid #1e3352;margin:8px 0 0}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <h1>ULTRA ASI · Phase 16.1 Cloud Brain</h1>
    <div class="muted">Multi-provider free-first router (Ollama / Gemini / OpenAI-compatible). Honest HTTP 503 if no provider responds.</div>
    <input id="tok" type="password" placeholder="Enter X-Admin-Token (kept in page memory only)"/>
    <button onclick="refresh()">Sync Providers, Stats &amp; Logs</button>
  </div>
  <div class="card">
    <h2>Live Stats</h2>
    <div class="grid" id="stats"><div class="muted">Enter token and tap Sync.</div></div>
  </div>
  <div class="card">
    <h2>Quick Router Test</h2>
    <select id="prov">
      <option value="auto">Auto (Free-First Failover)</option>
      <option value="ollama">Ollama</option>
      <option value="gemini">Gemini</option>
      <option value="openai_compatible">OpenAI-compatible</option>
    </select>
    <textarea id="msg" rows="3" placeholder="Ask Cloud Brain in Hindi or English..."></textarea>
    <button onclick="sendChat()">Send to Cloud Brain</button>
    <pre id="reply">No test sent yet.</pre>
  </div>
  <div class="card">
    <h2>Providers &amp; Recent Logs</h2>
    <pre id="logs">Waiting for sync...</pre>
  </div>
</div>
<script>
const BASE = "/api/v1/cloud-brain";
function hdrs(){
  const t = document.getElementById("tok").value.trim();
  const h = {"Content-Type":"application/json"};
  if(t) h["X-Admin-Token"] = t;
  return h;
}
function esc(s){
  return String(s??"").replace(/[&<>"']/g, c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;","'":"&#39;"}[c]));
}
async function refresh(){
  const statsEl = document.getElementById("stats");
  const logsEl = document.getElementById("logs");
  try{
    const [sr, pr, lr] = await Promise.all([
      fetch(BASE + "/stats", {headers: hdrs()}),
      fetch(BASE + "/providers", {headers: hdrs()}),
      fetch(BASE + "/provider-logs?limit=15", {headers: hdrs()})
    ]);
    if(!sr.ok) throw new Error("HTTP " + sr.status + ": " + await sr.text());
    const s = await sr.json();
    const p = pr.ok ? await pr.json() : [];
    const l = lr.ok ? await lr.json() : [];
    statsEl.innerHTML =
      `<div class="stat"><b>${s.conversations}</b><span class="muted">Conversations</span></div>`+
      `<div class="stat"><b>${s.messages}</b><span class="muted">Messages</span></div>`+
      `<div class="stat"><b>${s.provider_calls}</b><span class="muted">Provider Calls</span></div>`+
      `<div class="stat"><b>${s.avg_latency_ms}ms</b><span class="muted">Avg Latency</span></div>`;
    logsEl.textContent = "PROVIDERS:\\n" + JSON.stringify(p, null, 2) + "\\n\\nLOGS:\\n" + JSON.stringify(l, null, 2);
  }catch(e){
    statsEl.innerHTML = `<div class="muted">${esc(e.message)}</div>`;
    logsEl.textContent = e.message;
  }
}
async function sendChat(){
  const out = document.getElementById("reply");
  out.textContent = "Routing...";
  try{
    const r = await fetch(BASE + "/chat", {
      method: "POST",
      headers: hdrs(),
      body: JSON.stringify({
        message: document.getElementById("msg").value,
        preferred_provider: document.getElementById("prov").value
      })
    });
    const text = await r.text();
    out.textContent = r.ok ? text : ("HTTP " + r.status + ": " + text);
    refresh();
  }catch(e){
    out.textContent = e.message;
  }
}
</script>
</body>
</html>"""
