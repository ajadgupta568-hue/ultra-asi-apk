"""ULTRA ASI v1.2.2 — Authenticated Security, Backup, Providers & Memory Router.

Wires `ultra_asi/security.py`, `ultra_asi/backup.py`, and `ULTRA_ASI` SQLite
MemoryManager into the production `main:app` with fail-closed auth.
"""

from __future__ import annotations

import hmac
import os
import sqlite3
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from . import backup, security

router = APIRouter(tags=["ULTRA ASI v1.2.2 Security & Backup"])

_MAX_PATH_LEN = 180
_BACKUP_ROOT = Path(os.getenv("ULTRA_BACKUP_DIR", "backups")).resolve()
_ALLOWED_DBS = {
    "security": Path(os.getenv("ULTRA_SECURITY_DB", "ultra_asi_security.db")),
    "multi_agent": Path(os.getenv("ULTRA_MULTI_AGENT_DB", "ultra_asi_multi_agent.db")),
    "brain": Path(os.getenv("ULTRA_BRAIN_DB", "ultra_brain_16_1.db")),
    "execution": Path(os.getenv("EXECUTION_DB", "ultra_asi_execution.db")),
}


def require_owner(
    x_admin_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
) -> bool:
    expected = os.getenv("OWNER_TOKEN_SECRET") or os.getenv("ADMIN_TOKEN") or ""
    if not expected:
        raise HTTPException(503, "ADMIN_TOKEN is not configured.")
    token = x_admin_token or ""
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(401, "Unauthorized")
    return True


def _validate_sqlite_file(path: Path) -> bool:
    try:
        with sqlite3.connect(str(path), timeout=5) as conn:
            row = conn.execute("PRAGMA quick_check").fetchone()
            return bool(row and row[0] == "ok")
    except Exception:
        return False


def _safe_backup_path(relative_path: str) -> Path:
    if not relative_path or len(relative_path) > _MAX_PATH_LEN or "\\" in relative_path:
        raise HTTPException(400, "Invalid backup path")
    rel = Path(relative_path)
    if rel.is_absolute() or any(p in ("..", ".") for p in rel.parts):
        raise HTTPException(400, "Path traversal blocked")
    target = (_BACKUP_ROOT / rel).resolve()
    if not target.is_relative_to(_BACKUP_ROOT):
        raise HTTPException(403, "Backup directory escape blocked")
    return target


class StopRequest(BaseModel):
    enabled: bool


class RestoreRequest(BaseModel):
    backup_file: str = Field(min_length=1, max_length=180)
    target_db: str = Field(default="security")


class MemoryItemRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    memory_type: str = "LONG_TERM"
    source: str = "user"


@router.get("/api/security/status")
def security_status(_: bool = Depends(require_owner)):
    return {
        "emergency_stop": security.is_emergency_stop_active(),
        "audit_log_count": len(security.list_audit_logs(200)),
        "rate_limiting": "enabled",
        "secret_redaction": "enabled",
    }


@router.get("/api/security/providers")
def provider_status(_: bool = Depends(require_owner)):
    """Honest AI provider configuration status without exposing any secret values."""
    return {
        "gemini": "CONFIGURED" if os.getenv("GEMINI_API_KEY") else "NOT CONFIGURED",
        "openai": "CONFIGURED" if os.getenv("OPENAI_API_KEY") else "NOT CONFIGURED",
        "local_ai": "CONFIGURED" if os.getenv("LOCAL_AI_MODEL") else "NOT CONFIGURED",
    }


@router.post("/api/security/emergency-stop")
def security_set_stop(req: StopRequest, _: bool = Depends(require_owner)):
    return security.set_emergency_stop(req.enabled)


@router.get("/api/security/audit-logs")
def security_audit_logs(limit: int = 50, _: bool = Depends(require_owner)):
    return {"logs": security.list_audit_logs(limit)}


@router.get("/api/backup/export")
@router.post("/api/backup/export")
def backup_export(_: bool = Depends(require_owner)):
    res = backup.create_backup(list(_ALLOWED_DBS.values()), backup_root=_BACKUP_ROOT)
    security.record_audit("BACKUP_EXPORTED", f"count={res['count']}")
    return res


@router.post("/api/backup/restore")
def backup_restore(req: RestoreRequest, _: bool = Depends(require_owner)):
    if req.target_db not in _ALLOWED_DBS:
        raise HTTPException(400, f"Unknown target_db. Allowed: {sorted(_ALLOWED_DBS)}")
    src = _safe_backup_path(req.backup_file)
    if not src.exists() or not src.is_file():
        raise HTTPException(404, "Backup file not found")
    if not _validate_sqlite_file(src):
        raise HTTPException(400, "Backup file failed SQLite quick_check validation")
    res = backup.restore_backup(src, _ALLOWED_DBS[req.target_db])
    if not res.get("ok"):
        raise HTTPException(400, res.get("error", "restore_failed"))
    security.record_audit("BACKUP_RESTORED", f"target={req.target_db}")
    return res


def _get_memory_manager():
    from ULTRA_ASI.backend.app.database.db import init_db
    from ULTRA_ASI.backend.app.memory.memory_manager import MemoryManager

    init_db()
    return MemoryManager()


@router.get("/api/memory")
def memory_list(limit: int = 50, _: bool = Depends(require_owner)):
    return {"memories": _get_memory_manager().list_all(limit)}


@router.post("/api/memory")
def memory_save(req: MemoryItemRequest, _: bool = Depends(require_owner)):
    return _get_memory_manager().save(req.content, req.memory_type, req.source)


@router.get("/api/memory/search")
def memory_search(q: str, limit: int = 20, _: bool = Depends(require_owner)):
    return {"results": _get_memory_manager().search(q, limit)}


@router.delete("/api/memory/{memory_id}")
def memory_delete(memory_id: str, _: bool = Depends(require_owner)):
    if not _get_memory_manager().delete(memory_id):
        raise HTTPException(404, "Memory not found")
    return {"deleted": True, "id": memory_id}
