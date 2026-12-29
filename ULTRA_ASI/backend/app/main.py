"""ULTRA ASI V1.0 — FastAPI Backend Entry Point."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .agents.agent_registry import list_agents
from .brain.central_brain import CentralBrain
from .core.config import PROJECT_NAME, PROJECT_VERSION
from .database.db import get_conn, init_db, utc_now

init_db()
brain = CentralBrain()

app = FastAPI(title=PROJECT_NAME, version=PROJECT_VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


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
    return {"status": "ok", "service": PROJECT_NAME, "version": PROJECT_VERSION, "timestamp": utc_now()}


@app.get("/api/system/status")
def system_status():
    return {
        "backend_status": "online",
        "version": PROJECT_VERSION,
        "providers": brain.providers.get_available_providers(),
        "selected_provider": brain.providers.select_best_provider(),
        "agents_count": len(list_agents()),
        "timestamp": utc_now(),
    }


@app.get("/api/brain/status")
def brain_status():
    return {
        "providers": brain.providers.get_available_providers(),
        "active_provider": brain.providers.select_best_provider(),
        "permission_mode": "APPROVAL_REQUIRED",
    }


@app.post("/api/chat")
def chat(req: ChatRequest):
    return brain.process_message(req.message, req.conversation_id)


@app.get("/api/chat/history")
def chat_history(limit: int = 50):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM messages ORDER BY created_at DESC LIMIT ?", (min(limit, 200),)
        ).fetchall()
    return {"messages": [dict(r) for r in rows]}


@app.get("/api/memory")
def memory_list(limit: int = 50):
    return {"memories": brain.memory.list_all(limit)}


@app.post("/api/memory")
def memory_save(req: MemoryRequest):
    return brain.memory.save(req.content, req.memory_type, req.source)


@app.get("/api/memory/search")
def memory_search(q: str, limit: int = 20):
    return {"results": brain.memory.search(q, limit)}


@app.delete("/api/memory/{memory_id}")
def memory_delete(memory_id: str):
    if not brain.memory.delete(memory_id):
        raise HTTPException(404, "Memory not found")
    return {"deleted": True, "id": memory_id}


@app.get("/api/agents")
def agents_list():
    return {"agents": list_agents()}


@app.get("/api/approvals")
def approvals_list():
    return {"approvals": brain.approvals.list_all()}


@app.post("/api/approvals/{approval_id}/approve")
def approvals_approve(approval_id: str, req: ApprovalDecision):
    res = brain.approvals.decide(approval_id, approve=True, note=req.note)
    if not res.get("ok"):
        raise HTTPException(400, res.get("error", "cannot_approve"))
    return res


@app.post("/api/approvals/{approval_id}/reject")
def approvals_reject(approval_id: str, req: ApprovalDecision):
    res = brain.approvals.decide(approval_id, approve=False, note=req.note)
    if not res.get("ok"):
        raise HTTPException(400, res.get("error", "cannot_reject"))
    return res
