"""ULTRA ASI v1.2.4 — Protected Live AI Diagnostics & Test Router.

Provides:
  - GET  /api/ai/diagnostics  (owner-auth, safe flags only — never exposes keys)
  - POST /api/ai/test         (owner-auth, rate-limited, measures real latency)
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import live_ai, security
from .security_routes import require_owner

router = APIRouter(prefix="/api/ai", tags=["Live AI Diagnostics (v1.2.4)"])

_limiter = security.RateLimiter(max_requests=20, window_seconds=60)
_state: dict[str, str | None] = {"last_successful_connection": None}


class AITestRequest(BaseModel):
    prompt: str = Field(default="Reply with OK", min_length=1, max_length=2000)


@router.get("/diagnostics")
def ai_diagnostics(_: bool = Depends(require_owner)):
    diag = live_ai.get_ai_diagnostics()
    diag["last_successful_connection"] = _state["last_successful_connection"]
    diag["emergency_stop"] = security.is_emergency_stop_active()
    return diag


@router.post("/test")
async def ai_test(req: AITestRequest, _: bool = Depends(require_owner)):
    if security.is_emergency_stop_active():
        raise HTTPException(423, "Emergency STOP is active. Resume before testing AI.")
    if not _limiter.allow("ai_test"):
        raise HTTPException(429, "Rate limit exceeded. Wait before retrying.")

    t0 = time.perf_counter()
    res = await live_ai.generate_ai_reply(req.prompt)
    latency_ms = round((time.perf_counter() - t0) * 1000, 2)

    if res.get("ok"):
        _state["last_successful_connection"] = datetime.now(timezone.utc).isoformat()
        security.record_audit("AI_TEST_OK", f"provider={res.get('provider')} latency_ms={latency_ms}")
    else:
        security.record_audit("AI_TEST_FAIL", f"status={res.get('status_code')} latency_ms={latency_ms}")

    return {
        **res,
        "latency_ms": latency_ms,
        "save_to_memory_allowed": live_ai.should_save_to_memory(res),
        "last_successful_connection": _state["last_successful_connection"],
    }
