"""ULTRA ASI — Clean FastAPI entry point (main:app).

Loads the standalone FastAPI app from backend/main-j2rfaj.py (avoiding the
hyphenated module name issue with `uvicorn main-j2rfaj:app`).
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
