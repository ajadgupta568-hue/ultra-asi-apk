"""ULTRA ASI V1.0 — Central AI Brain Orchestrator."""

from __future__ import annotations

import uuid
from pathlib import Path

from ..agents.agent_registry import select_agent_for_text
from ..database.db import get_conn, utc_now
from ..intelligence.provider_manager import ProviderManager
from ..memory.memory_manager import MemoryManager
from ..tools.approval_manager import ApprovalManager

SENSITIVE_KEYWORDS = ("delete", "remove", "purchase", "pay", "shell", "rm ", "send message", "publish")


class CentralBrain:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path
        self.providers = ProviderManager()
        self.memory = MemoryManager(db_path=db_path)
        self.approvals = ApprovalManager(db_path=db_path)

    def understand_intent(self, text: str) -> str:
        t = text.lower()
        if any(k in t for k in SENSITIVE_KEYWORDS):
            return "SENSITIVE_ACTION"
        if "?" in text or any(k in t for k in ("what", "how", "why", "kya", "kaise")):
            return "QUESTION"
        return "TASK"

    def create_plan(self, text: str, agent_id: str) -> list[str]:
        return [
            f"Analyze request ({agent_id})",
            "Load relevant memory context",
            "Check permission & approval gate",
            "Prepare structured response",
        ]

    def process_message(self, message: str, conversation_id: str | None = None) -> dict:
        cid = conversation_id or str(uuid.uuid4())
        intent = self.understand_intent(message)
        agent_id = select_agent_for_text(message)
        provider = self.providers.select_best_provider()
        context_hits = self.memory.search(message[:40], limit=5)
        plan = self.create_plan(message, agent_id)

        approval = None
        if intent == "SENSITIVE_ACTION":
            approval = self.approvals.request_approval(message[:200], risk_level="HIGH")
            reply = (
                f"Yeh sensitive action hai — Approval Required (ID: {approval['id']}). "
                "Aapki explicit permission ke bina execute nahi kiya jayega."
            )
        elif provider == "unavailable":
            reply = (
                f"[{agent_id.upper()} AGENT · OFFLINE] Plan ready hai ({len(plan)} steps). "
                "Live AI jawab ke liye GEMINI_API_KEY / OPENAI_API_KEY ya Local AI server configure karein."
            )
        else:
            reply = f"[{agent_id.upper()} AGENT · {provider.upper()}] Request routed and planned ({len(plan)} steps)."

        now = utc_now()
        with get_conn(self.db_path) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO conversations (id, title, created_at) VALUES (?, ?, ?)",
                (cid, message[:60], now),
            )
            conn.execute(
                """
                INSERT INTO messages (id, conversation_id, role, content, provider, agent_id, created_at)
                VALUES (?, ?, 'user', ?, 'user', ?, ?)
                """,
                (str(uuid.uuid4()), cid, message, agent_id, now),
            )
            conn.execute(
                """
                INSERT INTO messages (id, conversation_id, role, content, provider, agent_id, created_at)
                VALUES (?, ?, 'assistant', ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), cid, reply, provider, agent_id, now),
            )

        return {
            "conversation_id": cid,
            "intent": intent,
            "agent_id": agent_id,
            "provider": provider,
            "memory_matches": len(context_hits),
            "plan": plan,
            "approval": approval,
            "reply": reply,
        }
