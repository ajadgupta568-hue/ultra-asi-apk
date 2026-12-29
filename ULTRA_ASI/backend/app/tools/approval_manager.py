"""ULTRA ASI V1.0 — Explicit Approval Manager (SQLite + Expiry + Audit)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..core.config import APPROVAL_TTL_SECONDS
from ..database.db import get_conn, utc_now


class ApprovalManager:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def request_approval(self, action_description: str, risk_level: str = "MEDIUM") -> dict:
        aid = str(uuid.uuid4())
        now_dt = datetime.now(timezone.utc)
        expires = (now_dt + timedelta(seconds=APPROVAL_TTL_SECONDS)).isoformat()
        with get_conn(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO approvals (id, action_description, risk_level, status, expires_at, created_at)
                VALUES (?, ?, ?, 'PENDING', ?, ?)
                """,
                (aid, action_description, risk_level.upper(), expires, now_dt.isoformat()),
            )
            conn.execute(
                "INSERT INTO audit_logs (id, event, details, created_at) VALUES (?, ?, ?, ?)",
                (str(uuid.uuid4()), "APPROVAL_REQUESTED", f"{aid}: {action_description}", now_dt.isoformat()),
            )
        return {"id": aid, "status": "PENDING", "risk_level": risk_level.upper(), "expires_at": expires}

    def decide(self, approval_id: str, approve: bool, note: str = "") -> dict:
        with get_conn(self.db_path) as conn:
            row = conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
            if not row:
                return {"ok": False, "error": "not_found"}
            if row["status"] != "PENDING":
                return {"ok": False, "error": f"already_{row['status'].lower()}"}
            if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
                conn.execute("UPDATE approvals SET status = 'EXPIRED' WHERE id = ?", (approval_id,))
                return {"ok": False, "error": "expired"}
            new_status = "APPROVED" if approve else "REJECTED"
            conn.execute(
                "UPDATE approvals SET status = ?, decision_note = ? WHERE id = ?",
                (new_status, note, approval_id),
            )
            conn.execute(
                "INSERT INTO audit_logs (id, event, details, created_at) VALUES (?, ?, ?, ?)",
                (str(uuid.uuid4()), f"APPROVAL_{new_status}", f"{approval_id}: {note}", utc_now()),
            )
        return {"ok": True, "id": approval_id, "status": new_status}

    def list_all(self, limit: int = 50) -> list[dict]:
        with get_conn(self.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM approvals ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
