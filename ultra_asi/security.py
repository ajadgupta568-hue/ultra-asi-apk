"""ULTRA ASI v1.2 — Security, Rate Limiting, Emergency STOP & Audit Logs.

Provides:
  - Sliding-window RateLimiter (per client/key)
  - Persistent SQLite Emergency STOP state
  - Secret-redacting AuditLog recorder
"""

from __future__ import annotations

import os
import re
import sqlite3
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Deque

SECURITY_DB = Path(os.getenv("ULTRA_SECURITY_DB", "ultra_asi_security.db"))

_SECRET_PATTERN = re.compile(
    r"(sk-[A-Za-z0-9_-]{12,}|AIza[0-9A-Za-z_-]{20,}|Bearer\s+[A-Za-z0-9._-]+)",
    re.IGNORECASE,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def redact_secrets(text: str) -> str:
    """Redact common API keys and Bearer tokens before writing logs."""
    return _SECRET_PATTERN.sub("[REDACTED]", text or "")


class RateLimiter:
    """Simple sliding-window in-memory rate limiter."""

    def __init__(self, max_requests: int = 60, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, Deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        q = self._hits[key]
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= self.max_requests:
            return False
        q.append(now)
        return True


def init_security_db(db_path: Path | None = None) -> None:
    target = Path(db_path or SECURITY_DB)
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(target), timeout=20) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS security_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS security_audit (
                id TEXT PRIMARY KEY,
                event TEXT NOT NULL,
                details TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute(
            "INSERT OR IGNORE INTO security_state (key, value, updated_at) VALUES ('emergency_stop', '0', ?)",
            (_now(),),
        )


def set_emergency_stop(enabled: bool, db_path: Path | None = None) -> dict:
    init_security_db(db_path)
    target = Path(db_path or SECURITY_DB)
    now = _now()
    with sqlite3.connect(str(target), timeout=20) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO security_state (key, value, updated_at) VALUES ('emergency_stop', ?, ?)",
            ("1" if enabled else "0", now),
        )
    record_audit("EMERGENCY_STOP_SET", f"enabled={enabled}", db_path=db_path)
    return {"emergency_stop": enabled, "updated_at": now}


def is_emergency_stop_active(db_path: Path | None = None) -> bool:
    init_security_db(db_path)
    target = Path(db_path or SECURITY_DB)
    with sqlite3.connect(str(target), timeout=20) as conn:
        row = conn.execute(
            "SELECT value FROM security_state WHERE key = 'emergency_stop'"
        ).fetchone()
    return bool(row and row[0] == "1")


def record_audit(event: str, details: str = "", db_path: Path | None = None) -> dict:
    init_security_db(db_path)
    target = Path(db_path or SECURITY_DB)
    aid = str(uuid.uuid4())
    safe_details = redact_secrets(details)[:2000]
    now = _now()
    with sqlite3.connect(str(target), timeout=20) as conn:
        conn.execute(
            "INSERT INTO security_audit (id, event, details, created_at) VALUES (?, ?, ?, ?)",
            (aid, event, safe_details, now),
        )
    return {"id": aid, "event": event, "details": safe_details, "created_at": now}


def list_audit_logs(limit: int = 50, db_path: Path | None = None) -> list[dict]:
    init_security_db(db_path)
    target = Path(db_path or SECURITY_DB)
    with sqlite3.connect(str(target), timeout=20) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM security_audit ORDER BY created_at DESC LIMIT ?", (min(limit, 200),)
        ).fetchall()
    return [dict(r) for r in rows]
