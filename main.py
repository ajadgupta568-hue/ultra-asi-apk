"""ULTRA ASI — Clean Production FastAPI Entry Point (main:app).

Loads the standalone FastAPI app from backend/main-j2rfaj.py and wires:
  - GET /health compatibility alias (preserving GET /api/health)
  - ultra_asi/voice_vision.py (/api/voice/status, /api/vision/status)
  - ultra_asi/security_routes.py (security, Emergency STOP, audit logs, backup/restore, memory)
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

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

# Compatibility alias: GET /health alongside existing GET /api/health
existing_paths = {getattr(r, "path", "") for r in app.routes}
if "/health" not in existing_paths:
    @app.get("/health", tags=["Health"])
    async def health_alias():
        return {"status": "ok", "service": "ULTRA ASI", "version": "1.2.1"}

# Register v1.2.1 routers cleanly without duplicating existing prefixes
from ultra_asi.security_routes import router as security_v1_2_1_router
from ultra_asi.voice_vision import router as voice_vision_v1_2_1_router

if "/api/voice/status" not in existing_paths:
    app.include_router(voice_vision_v1_2_1_router)
if "/api/security/status" not in existing_paths:
    app.include_router(security_v1_2_1_router)
