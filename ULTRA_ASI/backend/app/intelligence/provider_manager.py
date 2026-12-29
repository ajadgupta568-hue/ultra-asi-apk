"""ULTRA ASI V1.0 — Hybrid AI Provider Manager (Local + Cloud)."""

from __future__ import annotations

import os
from typing import Any


class ProviderManager:
    def get_available_providers(self) -> dict[str, Any]:
        local_url = os.getenv("LOCAL_AI_BASE_URL", "http://127.0.0.1:8080/v1")
        local_model = os.getenv("LOCAL_AI_MODEL", "")
        gemini_key = bool(os.getenv("GEMINI_API_KEY", ""))
        openai_key = bool(os.getenv("OPENAI_API_KEY", ""))
        return {
            "local": {
                "configured": bool(local_url and local_model),
                "base_url": local_url,
                "model": local_model or None,
            },
            "cloud": {
                "configured": gemini_key or openai_key,
                "gemini": gemini_key,
                "openai": openai_key,
                "provider": os.getenv("CLOUD_AI_PROVIDER", "gemini"),
            },
        }

    def select_best_provider(self, mode: str | None = None) -> str:
        chosen = (mode or os.getenv("AI_MODE", "HYBRID")).upper()
        info = self.get_available_providers()
        if chosen == "LOCAL":
            return "local" if info["local"]["configured"] else "unavailable"
        if chosen == "CLOUD":
            return "cloud" if info["cloud"]["configured"] else "unavailable"
        if info["cloud"]["configured"]:
            return "cloud"
        if info["local"]["configured"]:
            return "local"
        return "unavailable"
