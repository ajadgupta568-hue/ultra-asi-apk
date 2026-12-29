"""ULTRA ASI — Phase 16.3: Vision Brain Router (Unified FastAPI Backend).

Multi-provider image/screenshot understanding with strict in-memory processing
(no permanent image storage on server), magic-byte validation (JPEG/PNG/WebP,
max 8 MB), fail-closed auth (`OWNER_TOKEN_SECRET` or `ADMIN_TOKEN`), and honest
HTTP 503 failover (zero mock replies, no leaked secrets/raw provider errors).
"""

from __future__ import annotations

import base64
import os
import time

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from .cloud_brain import _ensure_not_stopped, _record_provider_log, _require_brain_token
from .database import get_db

router = APIRouter(prefix="/api/v1/vision", tags=["Vision Brain (Phase 16.3)"])
page_router = APIRouter(tags=["Vision Brain UI (Phase 16.3)"])

VISION_VERSION = "16.3"
VISION_MAX_BYTES = 8 * 1024 * 1024


def _vision_provider_order() -> list[str]:
    raw = os.getenv("VISION_PROVIDER_ORDER", "gemini,openai,ollama")
    out: list[str] = []
    seen: set[str] = set()
    for item in raw.split(","):
        p = item.strip().lower()
        if p == "openai_compatible":
            p = "openai"
        if p in ("gemini", "openai", "ollama") and p not in seen:
            seen.add(p)
            out.append(p)
    return out or ["gemini", "openai", "ollama"]


def _vision_timeout() -> float:
    try:
        return max(5.0, min(180.0, float(os.getenv("VISION_TIMEOUT", "90"))))
    except ValueError:
        return 90.0


def detect_vision_image_mime(data: bytes) -> str:
    if not data:
        raise HTTPException(status_code=400, detail="Empty image")
    if len(data) > VISION_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Image maximum size is 8 MB")
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise HTTPException(status_code=415, detail="Only JPEG, PNG and WebP images are supported")


async def _vision_gemini(prompt: str, image_data: bytes, mime: str) -> tuple[str, str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not configured")
    model = os.getenv("GEMINI_VISION_MODEL", os.getenv("GEMINI_MODEL", "gemini-2.5-flash")).strip()
    encoded = base64.b64encode(image_data).decode("ascii")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime, "data": encoded}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 2048},
    }
    async with httpx.AsyncClient(timeout=_vision_timeout()) as client:
        resp = await client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
        resp.raise_for_status()
        result = resp.json()
    candidates = result.get("candidates") or []
    parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
    answer = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
    if not answer:
        raise RuntimeError("Gemini returned empty vision response")
    return model, answer


async def _vision_openai(prompt: str, image_data: bytes, mime: str) -> tuple[str, str]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_VISION_MODEL", os.getenv("OPENAI_MODEL", "")).strip()
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not configured")
    if not model:
        raise RuntimeError("OPENAI_VISION_MODEL not configured")
    encoded = base64.b64encode(image_data).decode("ascii")
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}},
                ],
            }
        ],
        "max_tokens": 2048,
        "temperature": 0.3,
    }
    async with httpx.AsyncClient(timeout=_vision_timeout()) as client:
        resp = await client.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
        )
        resp.raise_for_status()
        result = resp.json()
    choices = result.get("choices") or []
    content = ((choices[0].get("message") or {}).get("content", "")) if choices else ""
    if isinstance(content, list):
        content = "\n".join(item.get("text", "") for item in content if isinstance(item, dict))
    answer = str(content).strip()
    if not answer:
        raise RuntimeError("OpenAI returned empty vision response")
    return model, answer


async def _vision_ollama(prompt: str, image_data: bytes, mime: str) -> tuple[str, str]:
    base_url = os.getenv("OLLAMA_URL", os.getenv("OLLAMA_BASE_URL", "")).strip().rstrip("/")
    if not base_url:
        raise RuntimeError("OLLAMA_URL not configured")
    model = os.getenv("OLLAMA_VISION_MODEL", os.getenv("OLLAMA_MODEL", "llava")).strip()
    encoded = base64.b64encode(image_data).decode("ascii")
    payload = {
        "model": model,
        "stream": False,
        "messages": [{"role": "user", "content": prompt, "images": [encoded]}],
    }
    async with httpx.AsyncClient(timeout=_vision_timeout()) as client:
        resp = await client.post(f"{base_url}/api/chat", json=payload)
        resp.raise_for_status()
        answer = ((resp.json().get("message") or {}).get("content") or "").strip()
    if not answer:
        raise RuntimeError("Ollama returned empty vision response")
    return model, answer


@router.get("/health")
async def vision_health():
    return {
        "module": "ULTRA ASI Vision Brain",
        "version": VISION_VERSION,
        "status": "ready",
        "providers": _vision_provider_order(),
        "max_image_size_mb": 8,
        "supported_formats": ["JPEG", "PNG", "WebP"],
        "permanent_image_storage": False,
    }


@router.post("/analyze")
async def vision_analyze(
    image: UploadFile = File(...),
    question: str = Form("Describe this image in detail in Hindi."),
    language: str = Form("hi"),
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    _ensure_not_stopped(db)
    clean_q = question.strip() or "Describe this image."
    if len(clean_q) > 3000:
        raise HTTPException(status_code=400, detail="Question maximum length is 3000 characters")

    # Image stays strictly in memory for this single request.
    image_data = await image.read(VISION_MAX_BYTES + 1)
    mime = detect_vision_image_mime(image_data)

    lang_instruction = (
        "Answer in clear English. Mention uncertainty when something is unclear."
        if language == "en"
        else "उत्तर सरल और स्पष्ट हिंदी में दीजिए। जो चीज स्पष्ट नहीं है उसके अनुमान को तथ्य की तरह मत बताइए।"
    )
    prompt = (
        "You are ULTRA ASI Vision Brain. Analyze the supplied image carefully. "
        "Describe visible objects, text, scene and useful details. "
        "Do not claim hidden information, identify a person, or infer sensitive personal traits."
        f"\n\nUser question: {clean_q}\n\nLanguage instruction: {lang_instruction}"
    )

    adapters = {
        "gemini": _vision_gemini,
        "openai": _vision_openai,
        "ollama": _vision_ollama,
    }
    errors: list[dict[str, str]] = []
    for idx, provider_name in enumerate(_vision_provider_order()):
        fn = adapters.get(provider_name)
        if fn is None:
            continue
        p_start = time.perf_counter()
        try:
            model_used, answer = await fn(prompt, image_data, mime)
            latency_ms = max(1, int((time.perf_counter() - p_start) * 1000))
            _record_provider_log(db, f"vision:{provider_name}", model_used, "SUCCESS", latency_ms)
            db.commit()
            return {
                "success": True,
                "mime_type": mime,
                "image_bytes": len(image_data),
                "stored_permanently": False,
                "provider": provider_name,
                "model": model_used,
                "used_fallback": idx > 0,
                "latency_ms": latency_ms,
                "answer": answer,
                "version": VISION_VERSION,
            }
        except Exception as exc:
            latency_ms = max(1, int((time.perf_counter() - p_start) * 1000))
            err_kind = type(exc).__name__
            _record_provider_log(db, f"vision:{provider_name}", "", "ERROR", latency_ms, err_kind)
            errors.append({"provider": provider_name, "error": err_kind})

    db.commit()
    raise HTTPException(
        status_code=503,
        detail={"message": "No configured vision provider succeeded", "provider_errors": errors},
    )


VISION_HTML = r"""<!DOCTYPE html>
<html lang="hi"><head><meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>ULTRA ASI — Phase 16.3 Vision Brain</title>
<style>*{box-sizing:border-box}body{margin:0;padding:18px;background:#08101c;color:#e6eef8;font-family:system-ui,sans-serif}.wrap{max-width:660px;margin:auto}h1{color:#38bdf8;margin:4px 0}.card{background:#0f1b2d;border:1px solid #1e3352;padding:16px;border-radius:16px;margin-top:12px}input,textarea,select,button{width:100%;padding:12px;margin-top:8px;border-radius:10px;border:1px solid #284266;background:#08101c;color:#e6eef8;font-size:15px}button{background:#0284c7;border:0;font-weight:600;min-height:46px}button:disabled{opacity:.5}.preview{width:100%;max-height:320px;object-fit:contain;margin-top:12px;border-radius:10px;display:none;background:#040810}.answer{white-space:pre-wrap;line-height:1.55;overflow-wrap:anywhere}.small{color:#94a3b8;font-size:13px}</style>
</head><body><div class="wrap">
<h1>ULTRA ASI · Vision Brain</h1><p class="small">Phase 16.3 · JPEG/PNG/WebP ≤ 8 MB · In-Memory Only (No Permanent Storage)</p>
<div class="card"><label class="small">Admin Token (page memory only)</label><input id="token" type="password" placeholder="Enter X-Admin-Token"/></div>
<div class="card"><input id="image" type="file" accept="image/jpeg,image/png,image/webp" capture="environment"/>
<img id="preview" class="preview"/><select id="language"><option value="hi">Hindi</option><option value="en">English</option></select>
<textarea id="question" rows="3" placeholder="इस फोटो में क्या दिखाई दे रहा है?"></textarea>
<button id="analyze" onclick="analyzeImage()">फोटो का विश्लेषण करें</button></div>
<div class="card"><div id="status" class="small">Ready</div><div id="answer" class="answer">फोटो चुनकर विश्लेषण शुरू करें।</div></div>
</div><script>
const API_URL = location.pathname === "/vision" ? "/api/v1/vision/analyze" : "/api/vision/analyze";
image.addEventListener("change",()=>{const f=image.files[0];if(!f)return;if(f.size>8*1024*1024){alert("Max 8 MB");image.value="";preview.style.display="none";return;}if(!["image/jpeg","image/png","image/webp"].includes(f.type)){alert("JPEG, PNG or WebP only");image.value="";preview.style.display="none";return;}preview.src=URL.createObjectURL(f);preview.style.display="block";});
async function analyzeImage(){const f=image.files[0];if(!f){alert("पहले फोटो चुनें");return;}analyze.disabled=true;status.textContent="Analyzing...";answer.textContent="";const fd=new FormData();fd.append("image",f);fd.append("question",question.value);fd.append("language",language.value);const h=token.value.trim()?{"X-Admin-Token":token.value.trim()}:{};try{const r=await fetch(API_URL,{method:"POST",headers:h,body:fd});const d=await r.json();if(!r.ok)throw new Error(d.detail?.message||d.detail||"Vision request failed");status.textContent="Success · "+d.provider+(d.model?":"+d.model:"")+" ("+(d.latency_ms||0)+"ms)";answer.textContent=d.answer;}catch(e){status.textContent="Error";answer.textContent=e.message;}finally{analyze.disabled=false;}}
</script></body></html>"""


@page_router.get("/vision", response_class=HTMLResponse)
async def vision_page():
    return HTMLResponse(VISION_HTML)
