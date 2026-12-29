"""ULTRA ASI v1.2.3 — Modular Multimodal AI Router (Text + Image + Voice Meta).

Security & Honesty:
  - Fail-closed owner auth via `require_owner` (X-Admin-Token or Bearer)
  - Blocks requests when persistent Emergency STOP is active (HTTP 423)
  - Validates image MIME allowlist (JPEG/PNG/WebP) and 8 MB max size
  - Uses env vars only (GEMINI_API_KEY / OPENAI_API_KEY); never hardcodes secrets
  - Returns honest HTTP 503 when no provider key is configured (zero fake AI replies)
"""

from __future__ import annotations

import os
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from . import security
from .security_routes import require_owner

router = APIRouter(prefix="/api/multimodal", tags=["Multimodal AI (v1.2.3)"])

MAX_IMAGE_BYTES = 8 * 1024 * 1024
ALLOWED_IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp"}


def validate_image_upload(content_type: str | None, size_bytes: int) -> None:
    mime = (content_type or "").lower().strip()
    if mime not in ALLOWED_IMAGE_MIMES:
        raise HTTPException(415, f"Unsupported image MIME type: {mime or 'unknown'}")
    if size_bytes <= 0:
        raise HTTPException(400, "Empty image file")
    if size_bytes > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image exceeds 8 MB maximum size")


def get_active_multimodal_provider() -> str | None:
    if os.getenv("GEMINI_API_KEY"):
        return "gemini"
    if os.getenv("OPENAI_API_KEY"):
        return "openai"
    return None


@router.get("/status")
def multimodal_status():
    provider = get_active_multimodal_provider()
    return {
        "module": "multimodal_ai",
        "version": "1.2.3",
        "configured": provider is not None,
        "provider": provider or "NOT CONFIGURED",
        "max_image_mb": 8,
        "allowed_image_mimes": sorted(ALLOWED_IMAGE_MIMES),
        "emergency_stop": security.is_emergency_stop_active(),
    }


@router.post("/chat")
async def multimodal_chat(
    prompt: str = Form(..., min_length=1, max_length=8000),
    language: str = Form(default="hi-IN"),
    image: Optional[UploadFile] = File(default=None),
    _: bool = Depends(require_owner),
):
    if security.is_emergency_stop_active():
        raise HTTPException(423, "Emergency STOP is active. Resume before running multimodal AI.")

    image_info = None
    if image is not None:
        raw = await image.read()
        validate_image_upload(image.content_type, len(raw))
        image_info = {
            "content_type": image.content_type,
            "bytes": len(raw),
        }

    provider = get_active_multimodal_provider()
    if not provider:
        security.record_audit("MULTIMODAL_NOT_CONFIGURED", f"lang={language} has_image={image_info is not None}")
        raise HTTPException(
            503,
            "No AI provider configured (set GEMINI_API_KEY or OPENAI_API_KEY on backend).",
        )

    security.record_audit("MULTIMODAL_REQUEST", f"provider={provider} lang={language} has_image={image_info is not None}")
    return {
        "provider": provider,
        "language": language,
        "prompt_length": len(prompt),
        "image": image_info,
        "status": "READY_FOR_PROVIDER_CALL",
    }
