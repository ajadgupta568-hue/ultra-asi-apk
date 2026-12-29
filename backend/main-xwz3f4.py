import os
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from .auth import require_owner_token
from .cloud_brain import router as cloud_brain_router
from .voice_brain import page_router as voice_page_router
from .voice_brain import router as voice_brain_router
from .vision_brain import page_router as vision_page_router
from .vision_brain import router as vision_brain_router
from .hearing_brain import page_router as hearing_page_router
from .hearing_brain import router as hearing_brain_router
from .execution_brain import page_router as execution_page_router
from .execution_brain import router as execution_brain_router
from .database import Base, SessionLocal, engine, get_db
from .models import (
    AgentRecord,
    AuditLogRecord,
    MemoryRecord,
    OwnerSettings,
    PermissionRecord,
    PromptQueueRecord,
    TaskRecord,
)
from .schemas import (
    AgentOut,
    AgentToggleRequest,
    AuditLogOut,
    HealthResponse,
    MemoryCreateRequest,
    MemoryOut,
    PermissionOut,
    PermissionUpdateRequest,
    PromptCreateRequest,
    PromptOut,
    StateSummaryResponse,
    TaskApprovalRequest,
    TaskCreateRequest,
    TaskOut,
)

DEFAULT_AGENTS = [
    ("CEO", "AGT-01", "CEO Agent", "सीईओ एजेंट", True, True),
    ("RESEARCH", "AGT-02", "Research Agent", "रिसर्च एजेंट", True, False),
    ("CODING", "AGT-03", "Coding Agent", "कोडिंग एजेंट", True, True),
    ("BUSINESS", "AGT-04", "Business Agent", "बिज़नेस एजेंट", True, True),
    ("CREATIVE", "AGT-05", "Creative Agent", "क्रिएटिव एजेंट", True, False),
    ("VIDEO", "AGT-06", "Video Agent", "वीडियो एजेंट", True, False),
    ("LEARNING", "AGT-07", "Learning Agent", "लर्निंग एजेंट", True, True),
    ("SECURITY", "AGT-08", "Security Agent", "सिक्योरिटी एजेंट", True, True),
]

DEFAULT_PERMISSIONS = [
    ("UNRESTRICTED_SHELL", False, True),
    ("AUTONOMOUS_FINANCE", False, True),
    ("EXTERNAL_MESSAGES", False, False),
    ("WEB_ANALYSIS", False, False),
    ("ISOLATED_WORKSPACE", True, False),
    ("VOICE_INPUT", True, False),
]


def _append_audit(db: Session, severity: str, actor: str, message_en: str, message_hi: str) -> None:
    db.add(
        AuditLogRecord(
            log_id=str(uuid.uuid4()),
            severity=severity,
            actor=actor,
            message_en=message_en,
            message_hi=message_hi,
        )
    )


def _seed_defaults(db: Session) -> None:
    if not db.get(OwnerSettings, 1):
        db.add(OwnerSettings(id=1, owner_name="Owner", language_code="en", emergency_stop=False))
    for key, enabled, locked in DEFAULT_PERMISSIONS:
        if not db.get(PermissionRecord, key):
            db.add(PermissionRecord(permission_key=key, enabled=enabled, safety_locked=locked))
    for agent_id, code, name_en, name_hi, enabled, req_gate in DEFAULT_AGENTS:
        if not db.get(AgentRecord, agent_id):
            db.add(
                AgentRecord(
                    agent_id=agent_id,
                    code=code,
                    display_name_en=name_en,
                    display_name_hi=name_hi,
                    enabled=enabled,
                    requires_gate=req_gate,
                )
            )
    if db.query(AuditLogRecord).count() == 0:
        _append_audit(
            db,
            "INFO",
            "SYSTEM",
            "Phase 2 FastAPI backend initialized with SQLite database.",
            "SQLite डेटाबेस के साथ चरण 2 FastAPI बैकएंड प्रारंभ।",
        )
    db.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        _seed_defaults(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="ULTRA ASI — Research Platform API (Phase 2)",
    version="0.2.0",
    description=(
        "Owner-controlled AI-agent research platform backend. "
        "Not conscious and not actual ASI. Audit logs are append-only."
    ),
    lifespan=lifespan,
)

origins_env = os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost")
allowed_origins = [origin.strip() for origin in origins_env.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "X-Admin-Token", "Content-Type"],
)
app.include_router(cloud_brain_router)
app.include_router(voice_brain_router)
app.include_router(voice_page_router)
app.include_router(vision_brain_router)
app.include_router(vision_page_router)
app.include_router(hearing_brain_router)
app.include_router(hearing_page_router)
app.include_router(execution_brain_router)
app.include_router(execution_page_router)


def _get_settings(db: Session) -> OwnerSettings:
    settings = db.get(OwnerSettings, 1)
    if not settings:
        _seed_defaults(db)
        settings = db.get(OwnerSettings, 1)
    return settings


@app.get("/api/v1/health", response_model=HealthResponse, tags=["Health"])
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    settings = _get_settings(db)
    return HealthResponse(
        database="ok",
        emergency_stop=settings.emergency_stop,
    )


@app.get("/api/v1/state/summary", response_model=StateSummaryResponse, tags=["State"])
def state_summary(
    _actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    settings = _get_settings(db)
    agents = db.query(AgentRecord).all()
    active_count = 0 if settings.emergency_stop else sum(1 for a in agents if a.enabled)
    return StateSummaryResponse(
        owner_name=settings.owner_name,
        language_code=settings.language_code,
        emergency_stop=settings.emergency_stop,
        active_agents=active_count,
        total_agents=len(agents),
        task_count=db.query(TaskRecord).count(),
        pending_approvals=db.query(TaskRecord).filter(TaskRecord.status == "NEEDS_APPROVAL").count(),
        queued_prompts=db.query(PromptQueueRecord).count(),
        audit_entries=db.query(AuditLogRecord).count(),
    )


@app.post("/api/v1/control/emergency-stop", tags=["Security"])
def emergency_stop(
    actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    settings = _get_settings(db)
    settings.emergency_stop = True
    db.query(AgentRecord).update({AgentRecord.enabled: False})
    _append_audit(
        db,
        "STOP",
        actor,
        "Emergency STOP engaged via FastAPI. All agents paused.",
        "FastAPI द्वारा आपातकालीन STOP लागू। सभी एजेंट पॉज़।",
    )
    db.commit()
    return {"emergency_stop": True}


@app.post("/api/v1/control/resume", tags=["Security"])
def resume_system(
    actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    settings = _get_settings(db)
    settings.emergency_stop = False
    _append_audit(
        db,
        "SECURITY",
        actor,
        "Emergency STOP lock released by owner via FastAPI.",
        "स्वामी द्वारा FastAPI से आपातकालीन STOP लॉक हटाया गया।",
    )
    db.commit()
    return {"emergency_stop": False}


@app.get("/api/v1/permissions", response_model=list[PermissionOut], tags=["Security"])
def list_permissions(
    _actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    return db.query(PermissionRecord).order_by(PermissionRecord.permission_key.asc()).all()


@app.put("/api/v1/permissions/{permission_key}", response_model=PermissionOut, tags=["Security"])
def update_permission(
    permission_key: str,
    payload: PermissionUpdateRequest,
    actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    perm = db.get(PermissionRecord, permission_key)
    if not perm:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Permission not found.")
    if perm.safety_locked and payload.enabled:
        _append_audit(
            db,
            "SECURITY",
            "POLICY",
            f"Blocked attempt to enable safety-locked permission: {permission_key}.",
            f"सुरक्षा-लॉक अनुमति चालू करने का प्रयास अवरुद्ध: {permission_key}।",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This permission is permanently safety-locked OFF.",
        )
    perm.enabled = payload.enabled
    _append_audit(
        db,
        "SECURITY",
        actor,
        f"Permission {permission_key} set to {'ON' if payload.enabled else 'OFF'}.",
        f"अनुमति {permission_key} को {'चालू' if payload.enabled else 'बंद'} किया गया।",
    )
    db.commit()
    db.refresh(perm)
    return perm


@app.post("/api/v1/permissions/revoke-all", tags=["Security"])
def revoke_all_permissions(
    actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    db.query(PermissionRecord).update({PermissionRecord.enabled: False})
    db.query(AgentRecord).update({AgentRecord.enabled: False})
    _append_audit(
        db,
        "SECURITY",
        actor,
        "All toggleable permissions revoked and all agents paused.",
        "सभी अनुमतियाँ रद्द की गईं और सभी एजेंट पॉज़ किए गए।",
    )
    db.commit()
    return {"revoked": True}


@app.get("/api/v1/agents", response_model=list[AgentOut], tags=["Agents"])
def list_agents(
    _actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    return db.query(AgentRecord).order_by(AgentRecord.code.asc()).all()


@app.put("/api/v1/agents/{agent_id}", response_model=AgentOut, tags=["Agents"])
def toggle_agent(
    agent_id: str,
    payload: AgentToggleRequest,
    actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    settings = _get_settings(db)
    if settings.emergency_stop and payload.enabled:
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Emergency STOP is active. Release lock before activating agents.",
        )
    agent = db.get(AgentRecord, agent_id)
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    agent.enabled = payload.enabled
    _append_audit(
        db,
        "INFO",
        actor,
        f"{agent.display_name_en} set to {'active' if payload.enabled else 'paused'}.",
        f"{agent.display_name_hi} को {'सक्रिय' if payload.enabled else 'पॉज़'} किया गया।",
    )
    db.commit()
    db.refresh(agent)
    return agent


@app.get("/api/v1/tasks", response_model=list[TaskOut], tags=["Tasks"])
def list_tasks(
    _actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    return db.query(TaskRecord).order_by(TaskRecord.created_at.desc()).all()


@app.post("/api/v1/tasks", response_model=TaskOut, status_code=status.HTTP_201_CREATED, tags=["Tasks"])
def create_task(
    payload: TaskCreateRequest,
    actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    settings = _get_settings(db)
    if settings.emergency_stop:
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Emergency STOP is active.",
        )
    if not db.get(AgentRecord, payload.agent_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown agent_id.")
    task_status = "NEEDS_APPROVAL" if payload.require_approval else "QUEUED"
    task = TaskRecord(
        task_id=str(uuid.uuid4()),
        title=payload.title.strip(),
        description=payload.description.strip(),
        agent_id=payload.agent_id,
        priority=payload.priority,
        status=task_status,
    )
    db.add(task)
    _append_audit(
        db,
        "APPROVAL" if payload.require_approval else "INFO",
        actor,
        f"Task created for {payload.agent_id}: {task.title} ({task_status}).",
        f"{payload.agent_id} हेतु कार्य बनाया गया: {task.title} ({task_status})।",
    )
    db.commit()
    db.refresh(task)
    return task


@app.post("/api/v1/tasks/{task_id}/approval", response_model=TaskOut, tags=["Tasks"])
def decide_task_approval(
    task_id: str,
    payload: TaskApprovalRequest,
    actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    task = db.get(TaskRecord, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    task.status = "APPROVED" if payload.approved else "REJECTED"
    task.approval_note = payload.note.strip() or (
        "Approved by owner (execution awaits Phase 6)." if payload.approved else "Rejected by owner."
    )
    _append_audit(
        db,
        "APPROVAL",
        actor,
        f"Task \"{task.title}\" {task.status} by owner.",
        f"स्वामी द्वारा कार्य \"{task.title}\" {task.status} किया गया।",
    )
    db.commit()
    db.refresh(task)
    return task


@app.delete("/api/v1/tasks/{task_id}", tags=["Tasks"])
def delete_task(
    task_id: str,
    actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    task = db.get(TaskRecord, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    title = task.title
    db.delete(task)
    _append_audit(
        db,
        "INFO",
        actor,
        f"Removed task draft: \"{title}\".",
        f"कार्य ड्राफ़्ट हटाया गया: \"{title}\"।",
    )
    db.commit()
    return {"deleted": task_id}


@app.get("/api/v1/chat/queue", response_model=list[PromptOut], tags=["Chat Queue"])
def list_queued_prompts(
    _actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    return db.query(PromptQueueRecord).order_by(PromptQueueRecord.created_at.desc()).all()


@app.post("/api/v1/chat/queue", response_model=PromptOut, status_code=status.HTTP_201_CREATED, tags=["Chat Queue"])
def queue_prompt(
    payload: PromptCreateRequest,
    actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    settings = _get_settings(db)
    if settings.emergency_stop:
        raise HTTPException(status_code=status.HTTP_423_LOCKED, detail="Emergency STOP is active.")
    record = PromptQueueRecord(
        prompt_id=str(uuid.uuid4()),
        text=payload.text.strip(),
        language_code=payload.language_code,
        model_slot_id=payload.model_slot_id,
    )
    db.add(record)
    _append_audit(
        db,
        "INFO",
        actor,
        "Prompt queued for Phase 3 model integration.",
        "चरण 3 मॉडल एकीकरण हेतु प्रॉम्प्ट कतार में जोड़ा गया।",
    )
    db.commit()
    db.refresh(record)
    return record


@app.get("/api/v1/memory", response_model=list[MemoryOut], tags=["Memory"])
def list_memory(
    _actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    return db.query(MemoryRecord).order_by(MemoryRecord.created_at.desc()).all()


@app.post("/api/v1/memory", response_model=MemoryOut, status_code=status.HTTP_201_CREATED, tags=["Memory"])
def add_memory(
    payload: MemoryCreateRequest,
    actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    settings = _get_settings(db)
    if settings.emergency_stop:
        raise HTTPException(status_code=status.HTTP_423_LOCKED, detail="Emergency STOP is active.")
    entry = MemoryRecord(
        memory_id=str(uuid.uuid4()),
        content=payload.content.strip(),
        tag=payload.tag.strip().upper(),
    )
    db.add(entry)
    _append_audit(
        db,
        "INFO",
        actor,
        f"Added memory directive ({entry.tag}).",
        f"मेमोरी निर्देश जोड़ा गया ({entry.tag})।",
    )
    db.commit()
    db.refresh(entry)
    return entry


@app.get("/api/v1/audit-logs", response_model=list[AuditLogOut], tags=["Audit Logs"])
def list_audit_logs(
    _actor: str = Depends(require_owner_token),
    db: Session = Depends(get_db),
):
    """Append-only immutable audit log. PUT/PATCH/DELETE endpoints intentionally do not exist."""
    return db.query(AuditLogRecord).order_by(AuditLogRecord.created_at.desc()).all()
