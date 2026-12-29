"""ULTRA ASI v1.2.2 — Clean Production FastAPI Entry Point (main:app).

Loads the standalone FastAPI app from backend/main-j2rfaj.py and wires:
  - Request ID middleware (X-Request-ID) & safe global error handler (no stack traces)
  - GET /health compatibility alias (preserving GET /api/health)
  - ultra_asi/voice_vision.py (/api/voice/status, /api/vision/status)
  - ultra_asi/security_routes.py (security, Emergency STOP, audit logs, backup/restore, memory, providers)
"""

from __future__ import annotations

import importlib.util
import sys
import uuid
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TARGET = ROOT / "backend" / "main-j2rfaj.py"
spec = importlib.util.spec_from_file_location("ultra_asi_main_backend", str(TARGET))
if spec is None or spec.loader is None:
    raise RuntimeError(f"Could not load backend module at {TARGET}")

module = importlib.util.module_from_spec(spec)
sys.modules["ultra_asi_main_backend"] = module
spec.loader.exec_module(module)

app = module.app


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    request.state.request_id = req_id
    try:
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response
    except Exception:
        return JSONResponse(
            status_code=500,
            content={
                "error": "internal_server_error",
                "message": "An unexpected error occurred.",
                "request_id": req_id,
            },
            headers={"X-Request-ID": req_id},
        )


# Compatibility alias: GET /health alongside existing GET /api/health
existing_paths = {getattr(r, "path", "") for r in app.routes}
if "/health" not in existing_paths:
    @app.get("/health", tags=["Health"])
    async def health_alias():
        return {"status": "ok", "service": "ULTRA ASI", "version": "1.2.2"}

# Register v1.2.2 routers cleanly without duplicating existing prefixes
from ultra_asi.security_routes import router as security_v1_2_2_router
from ultra_asi.voice_vision import router as voice_vision_v1_2_2_router

if "/api/voice/status" not in existing_paths:
    app.include_router(voice_vision_v1_2_2_router)
if "/api/security/status" not in existing_paths:
    app.include_router(security_v1_2_2_router)

from ultra_asi.multimodal import router as multimodal_v1_2_3_router

if "/api/multimodal/status" not in existing_paths:
    app.include_router(multimodal_v1_2_3_router)

from ultra_asi.dashboard_ui import router as dashboard_ui_router

if "/dashboard" not in existing_paths:
    app.include_router(dashboard_ui_router)

from ultra_asi.ai_routes import router as ai_v1_2_4_router

if "/api/ai/diagnostics" not in existing_paths:
    app.include_router(ai_v1_2_4_router)


from fastapi.responses import RedirectResponse, Response

if "/" not in existing_paths:
    @app.get("/", include_in_schema=False)
    async def root_redirect():
        return RedirectResponse(url="/api/dashboard")

if "/favicon.ico" not in existing_paths:
    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon_no_content():
        return Response(status_code=204)
