"""ULTRA ASI V1.0 — Persistent Long-Term Memory Manager (SQLite)."""

from __future__ import annotations

import uuid
from pathlib import Path

from ..database.db import get_conn, utc_now

ALLOWED_MEMORY_TYPES = {
    "SHORT_TERM",
    "LONG_TERM",
    "FACTUAL",
    "PREFERENCE",
    "PROJECT",
    "KNOWLEDGE",
}


class MemoryManager:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    def save(self, content: str, memory_type: str = "LONG_TERM", source: str = "user") -> dict:
        mtype = memory_type.upper()
        if mtype not in ALLOWED_MEMORY_TYPES:
            mtype = "LONG_TERM"
        mid = str(uuid.uuid4())
        now = utc_now()
        with get_conn(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO memories (id, memory_type, content, source, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (mid, mtype, content.strip(), source, now),
            )
        return {"id": mid, "memory_type": mtype, "content": content.strip(), "source": source, "created_at": now}

    def list_all(self, limit: int = 50) -> list[dict]:
        with get_conn(self.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM memories ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def search(self, query: str, limit: int = 20) -> list[dict]:
        q = f"%{query.strip()}%"
        with get_conn(self.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM memories WHERE content LIKE ? ORDER BY created_at DESC LIMIT ?",
                (q, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete(self, memory_id: str) -> bool:
        with get_conn(self.db_path) as conn:
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        return cur.rowcount > 0
