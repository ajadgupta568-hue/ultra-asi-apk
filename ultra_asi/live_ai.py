"""ULTRA ASI v1.2.3 — Live AI Provider Layer (Gemini + OpenAI Fallback).

Security & Honesty:
  - Reads credentials strictly from environment variables (GEMINI_API_KEY, OPENAI_API_KEY).
  - Never hardcodes, logs, or returns API key values.
  - Uses Hinglish error mapping from `ultra_asi.ai_error_handler`.
  - Returns honest `offline_fallback` payloads when unconfigured or failing.
"""

from __future__ import annotations

import os
from typing import Any

import httpx

from .ai_error_handler import format_provider_error, is_api_error_text

SUPPORTED_GEMINI_MODELS = [
    "gemini-2.0-flash",
    "gemini-1.5-flash",
    "gemini-1.5-pro",
]


def get_ai_diagnostics() -> dict[str, Any]:
    """Return safe diagnostics without exposing any secret values."""
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    openai_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    return {
        "gemini": {
            "configured": bool(gemini_key),
            "valid_aiza_prefix": gemini_key.startswith("AIza") if gemini_key else False,
            "model": gemini_model,
            "supported_models": SUPPORTED_GEMINI_MODELS,
        },
        "openai": {
            "configured": bool(openai_key),
            "valid_sk_prefix": openai_key.startswith("sk-") if openai_key else False,
            "model": openai_model,
        },
        "mode": "cloud" if (gemini_key or openai_key) else "offline_fallback",
    }


def should_save_to_memory(reply_payload: dict[str, Any]) -> bool:
    """Ensure failed API responses never pollute persistent memory."""
    if not reply_payload.get("ok"):
        return False
    if reply_payload.get("provider") == "offline_fallback":
        return False
    return not is_api_error_text(str(reply_payload.get("reply", "")))


async def generate_ai_reply(message: str, timeout: float = 30.0) -> dict[str, Any]:
    """Attempt Gemini first, then OpenAI fallback, else return honest Hinglish error."""
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    last_error: dict[str, Any] | None = None

    if gemini_key:
        model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                r = await client.post(
                    url,
                    params={"key": gemini_key},
                    json={"contents": [{"parts": [{"text": message}]}]},
                )
                if r.status_code >= 400:
                    last_error = format_provider_error(r.status_code, "Gemini")
                else:
                    data = r.json()
                    text = data["candidates"][0]["content"]["parts"][0]["text"]
                    return {"ok": True, "provider": f"gemini:{model}", "reply": text}
        except httpx.TimeoutException:
            last_error = format_provider_error(None, "Gemini")
        except Exception:
            last_error = format_provider_error(None, "Gemini")

    if openai_key:
        model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                r = await client.post(
                    f"{base}/chat/completions",
                    headers={"Authorization": f"Bearer {openai_key}"},
                    json={"model": model, "messages": [{"role": "user", "content": message}]},
                )
                if r.status_code >= 400:
                    last_error = format_provider_error(r.status_code, "OpenAI")
                else:
                    data = r.json()
                    text = data["choices"][0]["message"]["content"]
                    return {"ok": True, "provider": f"openai:{model}", "reply": text}
        except httpx.TimeoutException:
            last_error = format_provider_error(None, "OpenAI")
        except Exception:
            last_error = format_provider_error(None, "OpenAI")

    if last_error:
        return {
            "ok": False,
            "provider": "offline_fallback",
            "status_code": last_error["status_code"],
            "reply": last_error["message"],
        }

    return {
        "ok": False,
        "provider": "offline_fallback",
        "status_code": 503,
        "reply": "AI Provider configured nahi hai. Backend par valid GEMINI_API_KEY (AIza...) ya OPENAI_API_KEY set karein.",
    }
