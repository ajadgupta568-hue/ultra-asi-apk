"""ULTRA ASI V1.0 — Central Configuration."""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_NAME = "ULTRA ASI"
PROJECT_VERSION = "1.0.0"

DEFAULT_HOST = os.getenv("ULTRA_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.getenv("PORT", "8016"))
DB_PATH = Path(os.getenv("ULTRA_ASI_DB", "ULTRA_ASI/data/ultra_asi_v1.db"))

ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")

# Hybrid AI configuration (env-only; never hardcode secrets)
AI_MODE = os.getenv("AI_MODE", "HYBRID").upper()  # LOCAL | CLOUD | HYBRID
LOCAL_AI_BASE_URL = os.getenv("LOCAL_AI_BASE_URL", "http://127.0.0.1:8080/v1")
LOCAL_AI_MODEL = os.getenv("LOCAL_AI_MODEL", "")
CLOUD_AI_PROVIDER = os.getenv("CLOUD_AI_PROVIDER", "gemini")
CLOUD_MODEL = os.getenv("CLOUD_MODEL", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

APPROVAL_TTL_SECONDS = int(os.getenv("APPROVAL_TTL_SECONDS", "900"))
