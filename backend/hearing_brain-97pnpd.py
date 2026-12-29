"""ULTRA ASI — Phase 16.4: Hearing Brain Router (Unified FastAPI Backend).

Multi-provider Speech-to-Text (OpenAI-compatible / Gemini) with strict
in-memory audio handling (no permanent audio storage), 20 MB cap, MIME
allowlist, fail-closed auth (`OWNER_TOKEN_SECRET` or `ADMIN_TOKEN`), and
honest HTTP 503 failover. `/ask` reuses Phase 16.1 Cloud Brain history.
"""

from __future__ import annotations

import base64
import os
import time
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from .cloud_brain import (
    BrainChatRequest,
    _ensure_not_stopped,
    _record_provider_log,
    _require_brain_token,
    cloud_brain_chat,
)
from .database import get_db

router = APIRouter(prefix="/api/v1/hearing", tags=["Hearing Brain (Phase 16.4)"])
page_router = APIRouter(tags=["Hearing Brain UI (Phase 16.4)"])

HEARING_VERSION = "16.4"
HEARING_MAX_BYTES = 20 * 1024 * 1024

HEARING_MIME_TYPES = {
    "audio/mpeg",
    "audio/mp3",
    "audio/wav",
    "audio/x-wav",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/webm",
    "audio/ogg",
    "audio/flac",
    "audio/aac",
}

_EXT_TO_MIME = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
}


def _hearing_provider_order() -> list[str]:
    raw = os.getenv("HEARING_PROVIDER_ORDER", "openai,gemini")
    out: list[str] = []
    seen: set[str] = set()
    for item in raw.split(","):
        p = item.strip().lower()
        if p == "openai_compatible":
            p = "openai"
        if p in ("openai", "gemini") and p not in seen:
            seen.add(p)
            out.append(p)
    return out or ["openai", "gemini"]


def _hearing_timeout() -> float:
    try:
        return max(10.0, min(240.0, float(os.getenv("HEARING_TIMEOUT", "120"))))
    except ValueError:
        return 120.0


def _resolve_audio_mime(upload: UploadFile) -> tuple[str, str]:
    filename = os.path.basename(upload.filename or "recording.wav") or "recording.wav"
    mime = (upload.content_type or "").split(";")[0].strip().lower()
    if mime in HEARING_MIME_TYPES:
        return filename, mime
    ext = os.path.splitext(filename)[1].lower()
    inferred = _EXT_TO_MIME.get(ext)
    if inferred and (not mime or mime == "application/octet-stream"):
        return filename, inferred
    raise HTTPException(
        status_code=415,
        detail="Unsupported audio format. Use MP3, WAV, M4A, MP4, WebM, OGG, FLAC or AAC.",
    )


async def _hearing_openai_transcribe(
    audio_data: bytes,
    filename: str,
    mime: str,
    language: str,
) -> tuple[str, str]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not configured")
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    model = os.getenv("HEARING_OPENAI_MODEL", "gpt-4o-mini-transcribe").strip()
    data: dict[str, str] = {"model": model}
    if language in ("hi", "en"):
        data["language"] = language
    async with httpx.AsyncClient(timeout=_hearing_timeout()) as client:
        resp = await client.post(
            f"{base_url}/audio/transcriptions",
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": (filename, audio_data, mime)},
            data=data,
        )
        resp.raise_for_status()
        result = resp.json()
    transcript = str(result.get("text") or "").strip()
    if not transcript:
        raise RuntimeError("OpenAI returned empty transcript")
    return model, transcript


async def _hearing_gemini_transcribe(
    audio_data: bytes,
    mime: str,
    language: str,
) -> tuple[str, str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not configured")
    model = os.getenv(
        "HEARING_GEMINI_MODEL",
        os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
    ).strip()
    encoded = base64.b64encode(audio_data).decode("ascii")
    language_name = (
        "Hindi" if language == "hi" else "English" if language == "en" else "the spoken language"
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": (
                            "Transcribe the spoken audio accurately. "
                            f"Preserve {language_name}. Return only the transcript."
                        )
                    },
                    {"inline_data": {"mime_type": mime, "data": encoded}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 4096},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    async with httpx.AsyncClient(timeout=_hearing_timeout()) as client:
        resp = await client.post(
            url,
            headers={"x-goog-api-key": api_key},
            json=payload,
        )
        resp.raise_for_status()
        result = resp.json()
    candidates = result.get("candidates") or []
    parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
    transcript = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
    if not transcript:
        raise RuntimeError("Gemini returned empty transcript")
    return model, transcript


async def _transcribe_with_router(
    db: Session,
    audio_data: bytes,
    filename: str,
    mime: str,
    language: str,
) -> dict:
    errors: list[dict[str, str]] = []
    for idx, provider_name in enumerate(_hearing_provider_order()):
        p_start = time.perf_counter()
        try:
            if provider_name == "openai":
                model_used, transcript = await _hearing_openai_transcribe(
                    audio_data, filename, mime, language
                )
            elif provider_name == "gemini":
                model_used, transcript = await _hearing_gemini_transcribe(
                    audio_data, mime, language
                )
            else:
                continue
            latency_ms = max(1, int((time.perf_counter() - p_start) * 1000))
            _record_provider_log(db, f"hearing:{provider_name}", model_used, "SUCCESS", latency_ms)
            db.commit()
            return {
                "success": True,
                "provider": provider_name,
                "model": model_used,
                "used_fallback": idx > 0,
                "latency_ms": latency_ms,
                "transcript": transcript,
                "mime_type": mime,
                "audio_bytes": len(audio_data),
                "stored_permanently": False,
                "version": HEARING_VERSION,
            }
        except Exception as exc:
            latency_ms = max(1, int((time.perf_counter() - p_start) * 1000))
            err_kind = type(exc).__name__
            _record_provider_log(db, f"hearing:{provider_name}", "", "ERROR", latency_ms, err_kind)
            errors.append({"provider": provider_name, "error": err_kind})
    db.commit()
    raise HTTPException(
        status_code=503,
        detail={
            "message": "No configured speech transcription provider succeeded",
            "provider_errors": errors,
        },
    )


async def _read_validated_audio(audio: UploadFile) -> tuple[bytes, str, str]:
    filename, mime = _resolve_audio_mime(audio)
    audio_data = await audio.read(HEARING_MAX_BYTES + 1)
    if not audio_data:
        raise HTTPException(status_code=400, detail="Empty audio file")
    if len(audio_data) > HEARING_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Audio maximum size is 20 MB")
    return audio_data, filename, mime


@router.get("/health")
async def hearing_health():
    return {
        "module": "ULTRA ASI Hearing Brain",
        "version": HEARING_VERSION,
        "status": "ready",
        "providers": _hearing_provider_order(),
        "max_audio_size_mb": 20,
        "supported_formats": ["MP3", "WAV", "M4A", "MP4", "WebM", "OGG", "FLAC", "AAC"],
        "permanent_audio_storage": False,
    }


@router.post("/transcribe")
async def hearing_transcribe_api(
    audio: UploadFile = File(...),
    language: str = Form("auto"),
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    _ensure_not_stopped(db)
    if language not in ("auto", "hi", "en"):
        raise HTTPException(status_code=400, detail="Language must be auto, hi or en")
    audio_data, filename, mime = await _read_validated_audio(audio)
    return await _transcribe_with_router(db, audio_data, filename, mime, language)


@router.post("/ask")
async def hearing_ask_api(
    audio: UploadFile = File(...),
    language: str = Form("auto"),
    conversation_id: Optional[str] = Form(None),
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    _ensure_not_stopped(db)
    if language not in ("auto", "hi", "en"):
        raise HTTPException(status_code=400, detail="Language must be auto, hi or en")
    audio_data, filename, mime = await _read_validated_audio(audio)
    st_result = await _transcribe_with_router(db, audio_data, filename, mime, language)
    transcript = st_result["transcript"]

    clean_conv_id = (conversation_id or "").strip() or None
    brain_req = BrainChatRequest(
        message=transcript,
        conversation_id=clean_conv_id,
        task_kind="voice_turn",
    )
    brain_resp = await cloud_brain_chat(payload=brain_req, _actor=_actor, db=db)
    return {
        "success": True,
        "transcript": transcript,
        "transcription_provider": st_result["provider"],
        "transcription_model": st_result["model"],
        "audio_bytes": st_result["audio_bytes"],
        "latency_ms": st_result["latency_ms"],
        "stored_permanently": False,
        "brain_response": brain_resp.model_dump(),
        "version": HEARING_VERSION,
    }


HEARING_HTML = r"""<!DOCTYPE html>
<html lang="hi"><head><meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>ULTRA ASI — Phase 16.4 Hearing Brain</title>
<style>*{box-sizing:border-box}body{background:#080d18;color:#e6eef8;font-family:system-ui,sans-serif;padding:18px;margin:0}.wrap{max-width:650px;margin:auto}h1{color:#48d7bb;margin:4px 0}.card{background:#0f1b2d;border:1px solid #1e3352;padding:16px;border-radius:16px;margin-top:12px}input,select,button{width:100%;padding:12px;margin-top:8px;border-radius:10px;border:1px solid #284266;background:#08101c;color:#e6eef8;font-size:15px}button{background:#0284c7;border:0;font-weight:600;min-height:46px;cursor:pointer}button:disabled{opacity:.5}.stop{background:#b83245}.answer{white-space:pre-wrap;line-height:1.55;overflow-wrap:anywhere}.small{color:#94a3b8;font-size:13px}</style>
</head><body><div class="wrap">
<h1>ULTRA ASI · Hearing Brain</h1><p class="small">Phase 16.4 · MP3/WAV/M4A/WebM/OGG/FLAC ≤ 20 MB · In-Memory Only</p>
<div class="card"><label class="small">Admin Token (page memory only)</label><input id="token" type="password" placeholder="Enter X-Admin-Token"/>
<label class="small" style="display:block;margin-top:10px">Conversation ID (optional, continues Phase 16.1 history)</label><input id="convId" type="text" placeholder="cv-xxxxxxxxxxxx"/></div>
<div class="card"><label class="small">Audio Language</label><select id="language"><option value="auto">Automatic</option><option value="hi">Hindi</option><option value="en">English</option></select>
<input type="file" id="audio" accept="audio/*"/>
<button id="btnTrans" onclick="sendAudio(false)">आवाज को Text में बदलें</button>
<button id="btnAsk" onclick="sendAudio(true)">आवाज सुनकर AI से जवाब लें</button>
<p class="small">20 MB तक की Audio File चुनें। फ़ाइल सर्वर पर स्थायी रूप से सेव नहीं होती।</p></div>
<div class="card"><div id="status" class="small">Ready</div><hr style="border-color:#1e3352"/><div id="answer" class="answer">Audio चुनकर शुरू करें।</div></div>
</div><script>
const BASE = location.pathname === "/hearing" ? "/api/v1/hearing" : "/api/hearing";
async function sendAudio(askBrain){
  const f=audio.files[0]; if(!f){alert("पहले Audio File चुनें");return;}
  if(f.size>20*1024*1024){alert("Audio maximum size 20 MB");return;}
  btnTrans.disabled=true; btnAsk.disabled=true; status.textContent="Audio processing..."; answer.textContent="";
  const fd=new FormData(); fd.append("audio",f); fd.append("language",language.value);
  if(askBrain && convId.value.trim()) fd.append("conversation_id",convId.value.trim());
  const h=token.value.trim()?{"X-Admin-Token":token.value.trim()}:{};
  try{
    const r=await fetch(BASE+(askBrain?"/ask":"/transcribe"),{method:"POST",headers:h,body:fd});
    const d=await r.json();
    if(!r.ok) throw new Error(d.detail?.message||d.detail||"Request failed");
    status.textContent="Success · "+(d.transcription_provider||d.provider)+" ("+(d.latency_ms||0)+"ms)";
    let out="Transcript:\n"+d.transcript;
    if(d.brain_response){
      if(d.brain_response.conversation_id) convId.value=d.brain_response.conversation_id;
      out+="\n\nAI Response ("+(d.brain_response.provider_used||"")+"):\n"+(d.brain_response.reply||JSON.stringify(d.brain_response,null,2));
    }
    answer.textContent=out;
  }catch(e){status.textContent="Error";answer.textContent=e.message;}
  finally{btnTrans.disabled=false;btnAsk.disabled=false;}
}
</script></body></html>"""


@page_router.get("/hearing", response_class=HTMLResponse)
async def hearing_page():
    return HTMLResponse(HEARING_HTML)
