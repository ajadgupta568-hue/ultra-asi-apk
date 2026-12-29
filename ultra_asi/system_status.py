"""ULTRA ASI — System Health & Status Monitoring Router.

Provides:
  - GET /api/system/status — Backend, DB, AI provider, latency, and active modules
"""

from __future__ import annotations

import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(prefix="/api/system", tags=["System Health & Status"])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _check_sqlite(db_path: str) -> str:
    p = Path(db_path)
    if not p.exists():
        return "not_initialized"
    try:
        with sqlite3.connect(str(p), timeout=3) as conn:
            conn.execute("SELECT 1").fetchone()
        return "ok"
    except Exception as exc:
        return f"error:{type(exc).__name__}"


@router.get("/status")
def system_status():
    t0 = time.perf_counter()

    brain_db = os.getenv("ULTRA_BRAIN_DB", "ultra_brain_16_1.db")
    exec_db = os.getenv("EXECUTION_DB", "ultra_asi_execution.db")
    multi_agent_db = os.getenv("ULTRA_MULTI_AGENT_DB", "ultra_asi_multi_agent.db")

    ai_providers = {
        "openai": bool(os.getenv("OPENAI_API_KEY")),
        "gemini": bool(os.getenv("GEMINI_API_KEY")),
        "anthropic": bool(os.getenv("ANTHROPIC_API_KEY")),
        "cloud_brain_url": bool(os.getenv("CLOUD_BRAIN_CHAT_URL")),
    }
    any_ai = any(ai_providers.values())

    active_modules = [
        "phase_16_1_cloud_brain",
        "phase_16_2_voice_brain",
        "phase_16_3_vision_brain",
        "phase_16_4_hearing_brain",
        "phase_16_5_execution_brain",
        "phase_16_8_multi_agent",
    ]

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    return {
        "backend_status": "online",
        "database_status": {
            "cloud_brain_db": _check_sqlite(brain_db),
            "execution_db": _check_sqlite(exec_db),
            "multi_agent_db": _check_sqlite(multi_agent_db),
        },
        "ai_provider_status": {
            "configured": any_ai,
            "providers": ai_providers,
            "mode": "cloud" if any_ai else "offline_fallback",
        },
        "api_response_time_ms": elapsed_ms,
        "last_checked_at": _now_iso(),
        "active_modules": active_modules,
    }
