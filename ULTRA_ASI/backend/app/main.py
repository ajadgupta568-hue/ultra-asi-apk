"""ULTRA ASI V1.0 — Experimental Modular FastAPI Backend (Hardened).

NOTE: Production entry point is root `main.py` (`uvicorn main:app`).
This module enforces fail-closed ADMIN_TOKEN auth on all private routes
and a strict CORS allowlist. Only `/health` is publicly accessible.
"""

from __future__ import annotations

import hmac
import os
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .agents.agent_registry import list_agents
from .brain.central_brain import CentralBrain
from .core.config import PROJECT_NAME, PROJECT_VERSION
from .database.db import get_conn, init_db, utc_now

init_db()
brain = CentralBrain()

cors_origins = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS", "http://127.0.0.1:8016,http://localhost:8016"
    ).split(",")
    if o.strip()
]

app = FastAPI(title=f"{PROJECT_NAME} (Experimental V1.0)", version=PROJECT_VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Admin-Token"],
)


def require_admin(
    x_admin_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
) -> bool:
    expected = os.getenv("OWNER_TOKEN_SECRET") or os.getenv("ADMIN_TOKEN") or ""
    if not expected:
        raise HTTPException(503, "ADMIN_TOKEN is not configured on the server.")
    token = x_admin_token or ""
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(401, "Unauthorized")
    return True


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None


class MemoryRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    memory_type: str = "LONG_TERM"
    source: str = "user"


class ApprovalDecision(BaseModel):
    note: str = ""


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": PROJECT_NAME,
        "version": PROJECT_VERSION,
        "timestamp": utc_now(),
    }


@app.get("/api/system/status")
def system_status(_: bool = Depends(require_admin)):
    return {
        "backend_status": "online",
        "version": PROJECT_VERSION,
        "providers": brain.providers.get_available_providers(),
        "selected_provider": brain.providers.select_best_provider(),
        "agents_count": len(list_agents()),
        "timestamp": utc_now(),
    }


@app.get("/api/brain/status")
def brain_status(_: bool = Depends(require_admin)):
    return {
        "providers": brain.providers.get_available_providers(),
        "active_provider": brain.providers.select_best_provider(),
        "permission_mode": "APPROVAL_REQUIRED",
    }


@app.post("/api/chat")
def chat(req: ChatRequest, _: bool = Depends(require_admin)):
    return brain.process_message(req.message, req.conversation_id)


@app.get("/api/chat/history")
def chat_history(limit: int = 50, _: bool = Depends(require_admin)):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM messages ORDER BY created_at DESC LIMIT ?", (min(limit, 200),)
        ).fetchall()
    return {"messages": [dict(r) for r in rows]}


@app.get("/api/memory")
def memory_list(limit: int = 50, _: bool = Depends(require_admin)):
    return {"memories": brain.memory.list_all(limit)}


@app.post("/api/memory")
def memory_save(req: MemoryRequest, _: bool = Depends(require_admin)):
    return brain.memory.save(req.content, req.memory_type, req.source)


@app.get("/api/memory/search")
def memory_search(q: str, limit: int = 20, _: bool = Depends(require_admin)):
    return {"results": brain.memory.search(q, limit)}


@app.delete("/api/memory/{memory_id}")
def memory_delete(memory_id: str, _: bool = Depends(require_admin)):
    if not brain.memory.delete(memory_id):
        raise HTTPException(404, "Memory not found")
    return {"deleted": True, "id": memory_id}


@app.get("/api/agents")
def agents_list(_: bool = Depends(require_admin)):
    return {"agents": list_agents()}


@app.get("/api/approvals")
def approvals_list(_: bool = Depends(require_admin)):
    return {"approvals": brain.approvals.list_all()}


@app.post("/api/approvals/{approval_id}/approve")
def approvals_approve(approval_id: str, req: ApprovalDecision, _: bool = Depends(require_admin)):
    res = brain.approvals.decide(approval_id, approve=True, note=req.note)
    if not res.get("ok"):
        raise HTTPException(400, res.get("error", "cannot_approve"))
    return res


@app.post("/api/approvals/{approval_id}/reject")
def approvals_reject(approval_id: str, req: ApprovalDecision, _: bool = Depends(require_admin)):
    res = brain.approvals.decide(approval_id, approve=False, note=req.note)
    if not res.get("ok"):
        raise HTTPException(400, res.get("error", "cannot_reject"))
    return res
