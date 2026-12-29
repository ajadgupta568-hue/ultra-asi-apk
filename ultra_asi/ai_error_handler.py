"""ULTRA ASI v1.2.3 — Structured AI Provider Error Handler (Hinglish).

Maps HTTP 400/401/403/404/429/500/503 and network errors into clear, safe
Hinglish messages without exposing raw HTTPStatusError or API secrets.
"""

from __future__ import annotations

import json


_ERROR_MESSAGES_HI = {
    400: "Request format galat hai (HTTP 400). Prompt ya model parameter check karein.",
    401: "API key invalid ya expire ho gayi hai (HTTP 401). Nayi AIza... / sk-... key set karein.",
    403: "API key ko permission nahi hai ya region/API disabled hai (HTTP 403).",
    404: "Selected AI model ya endpoint nahi mila (HTTP 404). Model name verify karein.",
    429: "Rate limit ya quota khatam ho gaya hai (HTTP 429). Kuch der baad retry karein.",
    500: "AI provider server par temporary error hai (HTTP 500). Dobara koshish karein.",
    503: "AI service abhi unavailable hai (HTTP 503). Kuch seconds baad retry karein.",
}


def format_provider_error(status_code: int | None = None, provider: str = "AI Provider") -> dict:
    """Return a clean user-safe error payload (never raw stack traces or keys)."""
    if status_code in _ERROR_MESSAGES_HI:
        msg = f"{provider}: {_ERROR_MESSAGES_HI[status_code]}"
    elif status_code is None:
        msg = f"{provider}: Network timeout ya connection error. Internet/backend check karein."
    else:
        msg = f"{provider}: Temporary error (HTTP {status_code}). Dobara try karein."
    return {
        "ok": False,
        "provider": "offline_fallback",
        "status_code": status_code,
        "message": msg,
    }


def is_api_error_text(content: str) -> bool:
    """Detect raw JSON API error dumps so they are never saved into Memory Center."""
    text = (content or "").strip()
    if not text:
        return True
    lowered = text.lower()
    if "httpstatuserror" in lowered or "offline_fallback" in lowered:
        return True
    if text.startswith("{") and text.endswith("}"):
        try:
            obj = json.loads(text)
            if isinstance(obj, dict) and ("error" in obj or "provider" in obj and obj.get("provider") == "offline_fallback"):
                return True
        except Exception:
            pass
    return False
