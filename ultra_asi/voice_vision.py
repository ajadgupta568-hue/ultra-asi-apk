"""ULTRA ASI v1.2 — Honest Voice & Vision Capability Status Router."""

from __future__ import annotations

import os

from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["Voice & Vision Status (v1.2)"])


@router.get("/voice/status")
def voice_status():
    openai_ok = bool(os.getenv("OPENAI_API_KEY"))
    gemini_ok = bool(os.getenv("GEMINI_API_KEY"))
    return {
        "module": "voice_assistant",
        "version": "1.2",
        "languages": ["hi-IN", "en-IN", "en-US"],
        "browser_web_speech_supported": True,
        "cloud_stt_configured": openai_ok or gemini_ok,
        "requires_mic_permission": True,
    }


@router.get("/vision/status")
def vision_status():
    openai_ok = bool(os.getenv("OPENAI_API_KEY"))
    gemini_ok = bool(os.getenv("GEMINI_API_KEY"))
    return {
        "module": "vision_understanding",
        "version": "1.2",
        "cloud_vision_configured": openai_ok or gemini_ok,
        "max_image_mb": 8,
        "allowed_formats": ["image/jpeg", "image/png", "image/webp"],
        "requires_camera_or_file_permission": True,
    }
