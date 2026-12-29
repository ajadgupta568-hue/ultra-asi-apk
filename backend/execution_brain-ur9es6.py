"""ULTRA ASI — Phase 16.5: Digital Hands & Execution Brain Router.

Strictly allowlisted, owner-approval-gated execution inside an isolated
workspace directory:
  - create_text_file (no overwrite, no symlinks, no traversal, <=512 KB, UTF-8)
  - python_syntax_check (ast.parse ONLY — never executes arbitrary Python code)

No shell access, no payments, no external messaging, no file deletion.
Protected by fail-closed `_require_brain_token` + Emergency STOP check +
SHA-256 payload digest verification + atomic conditional status claim.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.orm import Session

from .cloud_brain import _ensure_not_stopped, _require_brain_token
from .database import get_db
from .models import ExecutionAuditRecord, ExecutionProposalRecord, ExecutionTaskRecord

router = APIRouter(prefix="/api/v1/execution", tags=["Execution Brain (Phase 16.5)"])
page_router = APIRouter(tags=["Execution Brain UI (Phase 16.5)"])

EXECUTION_VERSION = "16.5"
MAX_FILE_BYTES = 512 * 1024
MAX_PATH_LENGTH = 180
ALLOWED_EXTENSIONS = {".py", ".md", ".txt", ".json", ".csv"}
ALLOWED_ACTIONS = {"create_text_file", "python_syntax_check"}


def _workspace_root() -> Path:
    root = Path(os.getenv("ULTRA_WORKSPACE", "ultra_workspace")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _audit(db: Session, event: str, proposal_id: Optional[int] = None, details: Optional[dict] = None) -> None:
    db.add(
        ExecutionAuditRecord(
            event=event,
            proposal_id=proposal_id,
            details_json=json.dumps(details or {}, ensure_ascii=False),
            created_at=_utcnow(),
        )
    )


def safe_workspace_path(relative_path: str) -> Path:
    if not relative_path or not isinstance(relative_path, str):
        raise HTTPException(status_code=400, detail="File path required")
    if len(relative_path) > MAX_PATH_LENGTH:
        raise HTTPException(status_code=400, detail="Path too long")
    if "\\" in relative_path or "\x00" in relative_path:
        raise HTTPException(status_code=400, detail="Invalid path")
    rel = Path(relative_path)
    if rel.is_absolute():
        raise HTTPException(status_code=400, detail="Absolute paths are forbidden")
    if not rel.parts or any(part in ("..", ".", "") for part in rel.parts):
        raise HTTPException(status_code=400, detail="Path traversal blocked")
    if rel.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="File extension not allowed")
    ws = _workspace_root()
    target = (ws / rel).resolve()
    if not target.is_relative_to(ws) or target == ws:
        raise HTTPException(status_code=403, detail="Workspace escape blocked")
    cursor = ws
    for part in rel.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise HTTPException(status_code=403, detail="Symlinks are forbidden")
    return target


class ExecutionTaskRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)


class ExecutionProposalRequest(BaseModel):
    action: str
    path: Optional[str] = None
    content: Optional[str] = None
    code: Optional[str] = None


class ExecutionDecisionRequest(BaseModel):
    decision: str


def _validate_action(action: str, payload: dict) -> None:
    if action not in ALLOWED_ACTIONS:
        raise HTTPException(status_code=400, detail="Action is not in the approved allowlist")
    if action == "create_text_file":
        path = payload.get("path")
        content = payload.get("content")
        if not isinstance(content, str):
            raise HTTPException(status_code=400, detail="File content must be text")
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="File exceeds 512 KB maximum size")
        safe_workspace_path(path or "")
    elif action == "python_syntax_check":
        code = payload.get("code")
        if not isinstance(code, str) or not code.strip():
            raise HTTPException(status_code=400, detail="Python code is required")
        if len(code.encode("utf-8")) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="Code exceeds 512 KB maximum size")


def _execute_approved_action(action: str, payload: dict) -> dict:
    _validate_action(action, payload)
    if action == "create_text_file":
        ws = _workspace_root()
        target = safe_workspace_path(payload["path"])
        if target.exists():
            raise RuntimeError("File already exists; overwrite is disabled")
        target.parent.mkdir(parents=True, exist_ok=True)
        # Re-verify after creating parent directories.
        target = safe_workspace_path(payload["path"])
        if target.exists():
            raise RuntimeError("File already exists; overwrite is disabled")
        with open(target, "x", encoding="utf-8") as fh:
            fh.write(payload["content"])
        return {
            "success": True,
            "action": action,
            "path": str(target.relative_to(ws)),
            "bytes": target.stat().st_size,
        }
    if action == "python_syntax_check":
        try:
            # Parse only — never execute arbitrary Python code.
            ast.parse(payload["code"], filename="<ultra_asi_candidate>")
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
    raise HTTPException(status_code=400, detail="Unsupported action")


def _build_task_plan() -> list[dict]:
    return [
        {"step": 1, "name": "Understand", "description": "Understand the requested objective."},
        {"step": 2, "name": "Plan", "description": "Break the objective into smaller safe steps."},
        {"step": 3, "name": "Prepare", "description": "Prepare the required files or code drafts."},
        {"step": 4, "name": "Validate", "description": "Check path rules, size caps, and syntax."},
        {"step": 5, "name": "Approval", "description": "Ask the owner before executing."},
        {"step": 6, "name": "Complete", "description": "Execute only approved allowlisted actions."},
    ]


@router.get("/health")
async def execution_health():
    return {
        "module": "ULTRA ASI Digital Hands",
        "version": EXECUTION_VERSION,
        "status": "ready",
        "workspace": str(_workspace_root()),
        "allowed_actions": sorted(ALLOWED_ACTIONS),
        "allowed_extensions": sorted(ALLOWED_EXTENSIONS),
        "max_file_bytes": MAX_FILE_BYTES,
        "shell_access": False,
        "arbitrary_code_execution": False,
        "approval_required": True,
        "file_overwrite": False,
    }


@router.post("/tasks")
async def execution_create_task(
    request: ExecutionTaskRequest,
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    _ensure_not_stopped(db)
    plan = _build_task_plan()
    row = ExecutionTaskRecord(
        title=request.title.strip(),
        description=request.description.strip(),
        status="PLANNED",
        plan_json=json.dumps(plan, ensure_ascii=False),
        created_at=_utcnow(),
    )
    db.add(row)
    db.flush()
    _audit(db, "TASK_CREATED", details={"task_id": row.id, "title": row.title[:80]})
    db.commit()
    return {
        "success": True,
        "task_id": row.id,
        "title": row.title,
        "status": row.status,
        "plan": plan,
    }


@router.get("/tasks")
async def execution_list_tasks(
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    rows = db.query(ExecutionTaskRecord).order_by(ExecutionTaskRecord.id.desc()).limit(100).all()
    return {
        "tasks": [
            {
                "id": r.id,
                "title": r.title,
                "description": r.description,
                "status": r.status,
                "plan": json.loads(r.plan_json or "[]"),
                "created_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in rows
        ]
    }


@router.post("/propose")
async def execution_propose(
    request: ExecutionProposalRequest,
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    _ensure_not_stopped(db)
    payload = request.model_dump(exclude={"action"}, exclude_none=True)
    _validate_action(request.action, payload)
    payload_str = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    now = _utcnow()
    row = ExecutionProposalRecord(
        action=request.action,
        payload_json=payload_str,
        payload_sha256=_sha256_text(payload_str),
        status="PENDING",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    _audit(db, "ACTION_PROPOSED", row.id, {"action": request.action, "sha256": row.payload_sha256[:16]})
    db.commit()
    return {
        "success": True,
        "proposal_id": row.id,
        "status": "PENDING",
        "payload_sha256": row.payload_sha256,
        "requires_owner_approval": True,
        "message": "Action saved. Nothing has been executed yet.",
    }


@router.get("/proposals")
async def execution_list_proposals(
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    rows = db.query(ExecutionProposalRecord).order_by(ExecutionProposalRecord.id.desc()).limit(100).all()
    items = []
    for r in rows:
        payload = json.loads(r.payload_json or "{}")
        items.append(
            {
                "id": r.id,
                "action": r.action,
                "target": payload.get("path") or "(python snippet)",
                "payload_sha256": r.payload_sha256,
                "status": r.status,
                "result": json.loads(r.result_json) if r.result_json else None,
                "created_at": r.created_at.isoformat() if r.created_at else "",
                "updated_at": r.updated_at.isoformat() if r.updated_at else "",
            }
        )
    return {"proposals": items}


@router.post("/proposals/{proposal_id}/decision")
async def execution_decide(
    proposal_id: int,
    request: ExecutionDecisionRequest,
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    decision = request.decision.strip().upper()
    if decision not in ("APPROVE", "REJECT"):
        raise HTTPException(status_code=400, detail="Decision must be APPROVE or REJECT")
    if decision == "APPROVE":
        _ensure_not_stopped(db)

    row = db.get(ExecutionProposalRecord, proposal_id)
    if not row:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if row.status != "PENDING":
        raise HTTPException(status_code=409, detail="Proposal has already been decided")

    if decision == "REJECT":
        res = db.execute(
            update(ExecutionProposalRecord)
            .where(ExecutionProposalRecord.id == proposal_id, ExecutionProposalRecord.status == "PENDING")
            .values(status="REJECTED", updated_at=_utcnow())
        )
        if res.rowcount != 1:
            db.rollback()
            raise HTTPException(status_code=409, detail="Proposal has already been decided")
        _audit(db, "ACTION_REJECTED", proposal_id)
        db.commit()
        return {"success": True, "status": "REJECTED", "executed": False}

    # Atomic conditional claim before execution.
    res = db.execute(
        update(ExecutionProposalRecord)
        .where(ExecutionProposalRecord.id == proposal_id, ExecutionProposalRecord.status == "PENDING")
        .values(status="EXECUTING", updated_at=_utcnow())
    )
    if res.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Proposal has already been decided")
    db.commit()

    # Re-read and verify payload SHA-256 digest before running.
    row = db.get(ExecutionProposalRecord, proposal_id)
    if not row or _sha256_text(row.payload_json) != row.payload_sha256:
        status = "FAILED"
        result = {"success": False, "error": "IntegrityError", "message": "Payload digest mismatch"}
    else:
        try:
            payload = json.loads(row.payload_json)
            result = _execute_approved_action(row.action, payload)
            status = "COMPLETED" if result.get("success") else "FAILED"
        except Exception as exc:
            status = "FAILED"
            result = {"success": False, "error": type(exc).__name__, "message": str(exc)[:300]}

    db.execute(
        update(ExecutionProposalRecord)
        .where(ExecutionProposalRecord.id == proposal_id)
        .values(status=status, result_json=json.dumps(result, ensure_ascii=False), updated_at=_utcnow())
    )
    _audit(db, f"ACTION_{status}", proposal_id, result)
    db.commit()
    return {"success": status == "COMPLETED", "status": status, "result": result}


@router.get("/files")
async def execution_list_files(_actor: str = Depends(_require_brain_token)):
    ws = _workspace_root()
    files = []
    for path in sorted(ws.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        resolved = path.resolve()
        if not resolved.is_relative_to(ws):
            continue
        files.append({"path": str(resolved.relative_to(ws)), "size": resolved.stat().st_size})
        if len(files) >= 200:
            break
    return {"workspace": str(ws), "files": files}


@router.get("/files/read")
async def execution_read_file(
    path: str = Query(..., min_length=1, max_length=MAX_PATH_LENGTH),
    _actor: str = Depends(_require_brain_token),
):
    target = safe_workspace_path(path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    if target.stat().st_size > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="File too large")
    try:
        content = target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=415, detail="File is not UTF-8 text")
    return {"path": path, "content": content, "bytes": target.stat().st_size}


@router.get("/audit")
async def execution_get_audit(
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    rows = db.query(ExecutionAuditRecord).order_by(ExecutionAuditRecord.id.desc()).limit(200).all()
    return {
        "audit": [
            {
                "id": r.id,
                "event": r.event,
                "proposal_id": r.proposal_id,
                "details": json.loads(r.details_json or "{}"),
                "created_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in rows
        ]
    }


EXECUTION_HTML = r"""<!DOCTYPE html>
<html lang="hi"><head><meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>ULTRA ASI — Phase 16.5 Digital Hands</title>
<style>*{box-sizing:border-box}body{background:#080d18;color:#e6eef8;font-family:system-ui,sans-serif;padding:18px;margin:0}.wrap{max-width:720px;margin:auto}h1{color:#fbbf24;margin:4px 0}.card{background:#0f1b2d;border:1px solid #1e3352;padding:16px;border-radius:16px;margin-top:12px}input,textarea,select,button{width:100%;padding:11px;margin-top:8px;border-radius:10px;border:1px solid #284266;background:#08101c;color:#e6eef8;font-size:14px}button{background:#0284c7;border:0;font-weight:600;min-height:44px;cursor:pointer}.ok{background:#059669}.bad{background:#b83245}.row{display:flex;gap:8px}.small{color:#94a3b8;font-size:13px}pre{white-space:pre-wrap;background:#060a12;padding:10px;border-radius:10px;overflow-wrap:anywhere}</style>
</head><body><div class="wrap">
<h1>ULTRA ASI · Digital Hands</h1><p class="small">Phase 16.5 · Approval-Gated Workspace · No Shell · No Arbitrary Code Execution</p>
<div class="card"><label class="small">Admin Token (page memory only)</label><input id="token" type="password" placeholder="Enter X-Admin-Token"/>
<button onclick="refreshAll()">Refresh Proposals & Files</button></div>
<div class="card"><h3>Propose Safe Action</h3>
<select id="action"><option value="create_text_file">create_text_file (.py/.md/.txt/.json/.csv)</option><option value="python_syntax_check">python_syntax_check (AST only)</option></select>
<input id="fpath" placeholder="hello.py (relative path)"/>
<textarea id="body" rows="5" placeholder="print('Hello ULTRA ASI')"></textarea>
<button onclick="propose()">Save Proposal (Needs Approval)</button></div>
<div class="card"><h3>Proposals</h3><div id="proposals" class="small">Enter token and refresh.</div></div>
<div class="card"><h3>Workspace Files</h3><div id="files" class="small">Enter token and refresh.</div><pre id="viewer" style="display:none"></pre></div>
</div><script>
const BASE = location.pathname === "/execution" ? "/api/v1/execution" : "/api/execution";
function hdr(extra){const h=Object.assign({},extra||{});if(token.value.trim())h["X-Admin-Token"]=token.value.trim();return h;}
async function propose(){
  const a=action.value;
  const p=a==="create_text_file"?{action:a,path:fpath.value.trim(),content:body.value}:{action:a,code:body.value};
  const r=await fetch(BASE+"/propose",{method:"POST",headers:hdr({"Content-Type":"application/json"}),body:JSON.stringify(p)});
  const d=await r.json(); alert(r.ok?("Proposal #"+d.proposal_id+" saved (PENDING)"):(d.detail||"Error")); if(r.ok) refreshAll();
}
async function decide(id,dec){
  const r=await fetch(BASE+"/proposals/"+id+"/decision",{method:"POST",headers:hdr({"Content-Type":"application/json"}),body:JSON.stringify({decision:dec})});
  const d=await r.json(); alert(r.ok?("Status: "+d.status):(d.detail||"Error")); refreshAll();
}
async function readFile(p){
  const r=await fetch(BASE+"/files/read?path="+encodeURIComponent(p),{headers:hdr()});
  const d=await r.json(); viewer.style.display="block"; viewer.textContent=r.ok?("--- "+d.path+" ---\n"+d.content):(d.detail||"Error");
}
async function refreshAll(){
  const pr=await fetch(BASE+"/proposals",{headers:hdr()}); const pd=await pr.json();
  proposals.innerHTML=""; if(!pr.ok){proposals.textContent=pd.detail||"Unauthorized";return;}
  (pd.proposals||[]).forEach(x=>{const div=document.createElement("div");div.style.marginTop="10px";const head=document.createElement("div");const idB=document.createElement("b");idB.textContent="#"+x.id;const stB=document.createElement("b");stB.textContent=x.status;head.append(idB," "+x.action+" · "+(x.target||"")+" · ",stB);div.append(head);if(x.status==="PENDING"){const row=document.createElement("div");row.className="row";const b1=document.createElement("button");b1.className="ok";b1.textContent="APPROVE";b1.onclick=()=>decide(x.id,"APPROVE");const b2=document.createElement("button");b2.className="bad";b2.textContent="REJECT";b2.onclick=()=>decide(x.id,"REJECT");row.append(b1,b2);div.append(row);}proposals.append(div);});
  const fr=await fetch(BASE+"/files",{headers:hdr()}); const fd=await fr.json();
  files.innerHTML=""; (fd.files||[]).forEach(f=>{const b=document.createElement("button");b.textContent=f.path+" ("+f.size+" B)";b.onclick=()=>readFile(f.path);files.append(b);});
}
</script></body></html>"""


@page_router.get("/execution", response_class=HTMLResponse)
async def execution_page():
    return HTMLResponse(EXECUTION_HTML)
