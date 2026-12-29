"""ULTRA ASI Phase 16.2 — Voice Brain Router (Unified FastAPI Backend).

Adds persistent voice settings (SQLite brain_settings table), voice-to-Cloud-Brain
chat sharing Phase 16.1 conversation history, and a mobile dark HTML dashboard
served at /voice. Honest HTTP 503 if no Cloud Brain provider is configured.
"""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .cloud_brain import BrainChatRequest, _require_brain_token, _utcnow, cloud_brain_chat
from .database import get_db
from .models import BrainSettingRecord

router = APIRouter(prefix="/api/v1/voice", tags=["Voice Brain (Phase 16.2)"])
page_router = APIRouter(tags=["Voice Brain UI (Phase 16.2)"])

VOICE_VERSION = "16.2"
SETTINGS_KEY = "voice_brain_settings"

DEFAULT_VOICE_SETTINGS = {
    "language": "hi-IN",
    "speech_rate": 1.0,
    "speech_pitch": 1.0,
    "voice_enabled": True,
    "auto_speak": True,
}

VOICE_SYSTEM_PROMPT = (
    "You are ULTRA ASI Voice Assistant. Understand the user's language "
    "(Hindi Devanagari or English). Reply naturally and concisely (2-4 short "
    "sentences, no markdown symbols) for spoken conversation. Never claim "
    "consciousness, actual ASI, or external actions without verified tool execution."
)


class VoiceSettingsRequest(BaseModel):
    language: str = Field(default="hi-IN", pattern="^(hi-IN|en-IN|en-US)$")
    speech_rate: float = Field(default=1.0, ge=0.5, le=2.0)
    speech_pitch: float = Field(default=1.0, ge=0.5, le=2.0)
    voice_enabled: bool = True
    auto_speak: bool = True


class VoiceChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    conversation_id: Optional[str] = None
    language: str = Field(default="hi-IN", pattern="^(hi-IN|en-IN|en-US)$")
    auto_speak: bool = True


def _load_voice_settings(db: Session) -> dict:
    row = db.get(BrainSettingRecord, SETTINGS_KEY)
    if not row or not row.value:
        return dict(DEFAULT_VOICE_SETTINGS)
    try:
        data = json.loads(row.value)
        merged = dict(DEFAULT_VOICE_SETTINGS)
        for key in DEFAULT_VOICE_SETTINGS:
            if key in data:
                merged[key] = data[key]
        return merged
    except (ValueError, TypeError):
        return dict(DEFAULT_VOICE_SETTINGS)


def _save_voice_settings(db: Session, payload: VoiceSettingsRequest) -> dict:
    data = payload.model_dump()
    row = db.get(BrainSettingRecord, SETTINGS_KEY)
    if row:
        row.value = json.dumps(data)
        row.updated_at = _utcnow()
    else:
        db.add(
            BrainSettingRecord(
                key=SETTINGS_KEY,
                value=json.dumps(data),
                updated_at=_utcnow(),
            )
        )
    db.commit()
    return data


@router.get("/health")
def voice_health():
    return {
        "module": "ULTRA ASI Voice Brain",
        "version": VOICE_VERSION,
        "status": "ready",
        "speech_recognition": "browser-dependent",
        "text_to_speech": "browser-dependent",
        "microphone_permission": "required",
        "cloud_brain": "Phase 16.1",
    }


@router.get("/settings")
def get_voice_settings(db: Session = Depends(get_db)):
    return _load_voice_settings(db)


@router.post("/settings")
def update_voice_settings(
    request: VoiceSettingsRequest,
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    saved = _save_voice_settings(db, request)
    return {"updated": True, "settings": saved}


@router.post("/chat")
async def voice_chat(
    request: VoiceChatRequest,
    _actor: str = Depends(_require_brain_token),
    db: Session = Depends(get_db),
):
    clean_text = request.text.strip()
    if not clean_text:
        raise HTTPException(status_code=400, detail="Voice text is empty.")

    chat_req = BrainChatRequest(
        message=clean_text,
        conversation_id=request.conversation_id,
        system_prompt=VOICE_SYSTEM_PROMPT,
        max_tokens=1200,
    )
    result = await cloud_brain_chat(payload=chat_req, _actor=_actor, db=db)
    return {
        "success": True,
        "input_text": clean_text,
        "language": request.language,
        "conversation_id": result.conversation_id,
        "answer": result.reply,
        "reply": result.reply,
        "provider": result.provider_used,
        "model": result.model_used,
        "used_fallback": result.used_fallback,
        "latency_ms": result.latency_ms,
        "auto_speak": request.auto_speak,
    }


VOICE_BRAIN_HTML = r"""<!DOCTYPE html>
<html lang="hi">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1.0"/>
<title>ULTRA ASI — Phase 16.2 Voice Brain</title>
<style>
  *{box-sizing:border-box}
  body{margin:0 auto;padding:18px;background:#08101c;color:#e6eef8;font-family:system-ui,-apple-system,sans-serif;max-width:720px}
  h1{text-align:center;color:#38bdf8;margin:4px 0}
  .sub{text-align:center;color:#94a3b8;font-size:0.9rem;margin:0 0 14px}
  .card{background:#0f1b2d;border:1px solid #1e3352;padding:16px;border-radius:16px;margin:12px 0}
  label{display:block;font-size:0.85rem;color:#cbd5e1;margin-top:8px}
  button,select,input,textarea{width:100%;padding:12px;margin-top:6px;border-radius:10px;border:1px solid #284266;background:#08101c;color:#e6eef8;font-size:15px}
  button{background:#0284c7;border:none;font-weight:600;cursor:pointer;min-height:46px}
  .mic{background:#0f766e}
  .stop{background:#be123c}
  .sec{background:#1e3352}
  textarea{min-height:92px}
  #status{color:#34d399;text-align:center;padding:8px;font-size:0.9rem}
  #answer{white-space:pre-wrap;line-height:1.55;background:#08101c;border:1px solid #1e3352;border-radius:10px;padding:12px;min-height:56px}
  .wave{height:64px;display:flex;align-items:center;justify-content:center;gap:6px}
  .bar{width:7px;height:14px;background:#38bdf8;border-radius:10px}
  .active .bar{animation:wave .65s infinite alternate}
  .bar:nth-child(2){animation-delay:.1s}.bar:nth-child(3){animation-delay:.2s}
  .bar:nth-child(4){animation-delay:.3s}.bar:nth-child(5){animation-delay:.4s}
  @keyframes wave{from{height:12px}to{height:56px}}
</style>
</head>
<body>
<h1>ULTRA ASI</h1>
<p class="sub">Phase 16.2 · Voice Brain (Connected to Cloud Brain 16.1)</p>
<div class="card">
  <label>Owner / Admin Token (kept in browser memory only)</label>
  <input id="token" type="password" placeholder="Enter X-Admin-Token"/>
  <label>Voice Language</label>
  <select id="language">
    <option value="hi-IN">Hindi (India)</option>
    <option value="en-IN">English (India)</option>
    <option value="en-US">English (US)</option>
  </select>
  <label>Speech Rate: <span id="rateVal">1.0</span>x</label>
  <input id="rate" type="range" min="0.5" max="2.0" step="0.1" value="1.0" oninput="rateVal.textContent=this.value"/>
  <label>Speech Pitch: <span id="pitchVal">1.0</span>x</label>
  <input id="pitch" type="range" min="0.5" max="2.0" step="0.1" value="1.0" oninput="pitchVal.textContent=this.value"/>
  <div class="wave" id="wave"><div class="bar"></div><div class="bar"></div><div class="bar"></div><div class="bar"></div><div class="bar"></div></div>
  <div id="status">Ready</div>
  <button class="mic" onclick="startListening()">START LISTENING</button>
  <button class="stop" onclick="stopEverything()">STOP</button>
  <button class="sec" onclick="saveSettings()">Save Voice Settings to Server</button>
</div>
<div class="card">
  <label>Your Message (say "Stop" / "रुको" to halt voice)</label>
  <textarea id="input" placeholder="Speak or type here..."></textarea>
  <button onclick="sendMessage()">SEND TO ULTRA ASI</button>
</div>
<div class="card">
  <label>ULTRA ASI Reply</label>
  <div id="answer">Waiting for your message...</div>
  <button class="sec" onclick="speakAnswer()">SPEAK AGAIN</button>
  <button class="stop" onclick="stopSpeaking()">STOP SPEAKING</button>
</div>
<script>
const API_BASE = location.pathname === "/voice" ? "/api/v1/voice" : "/api/voice";
let recognition=null, lastAnswer="", stopped=false, conversationId=null;
const stopWords=["stop","ruko","band karo","रुको","बंद करो","चुप हो जाओ","माइक बंद"];
function headers(){return {"Content-Type":"application/json","X-Admin-Token":token.value.trim()};}
function setStatus(t){document.getElementById("status").textContent=t;}
function isStop(t){const l=t.trim().toLowerCase();return stopWords.some(w=>l===w||l.startsWith(w+" "));}
async function saveSettings(){
  try{
    const r=await fetch(API_BASE+"/settings",{method:"POST",headers:headers(),body:JSON.stringify({
      language:language.value,speech_rate:parseFloat(rate.value),speech_pitch:parseFloat(pitch.value),
      voice_enabled:true,auto_speak:true
    })});
    const d=await r.json();
    if(!r.ok) throw new Error(d.detail||JSON.stringify(d));
    setStatus("Voice settings saved to SQLite.");
  }catch(e){setStatus("Error: "+e.message);}
}
function startListening(){
  stopped=false;
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!SR){setStatus("Browser speech recognition not supported here.");return;}
  if(recognition){try{recognition.stop()}catch(e){}}
  recognition=new SR();
  recognition.lang=language.value;
  recognition.continuous=false;
  recognition.interimResults=true;
  recognition.onstart=()=>{wave.classList.add("active");setStatus("Listening...");};
  recognition.onresult=(ev)=>{
    let txt="";
    for(let i=ev.resultIndex;i<ev.results.length;i++){txt+=ev.results[i][0].transcript;}
    input.value=txt.trim();
    if(ev.results[ev.results.length-1].isFinal && isStop(txt)){stopEverything();}
  };
  recognition.onerror=(e)=>setStatus("Mic error: "+e.error);
  recognition.onend=()=>{wave.classList.remove("active");if(!stopped) setStatus("Listening finished.");};
  try{recognition.start();}catch(e){setStatus("Mic start failed: "+e.message);}
}
async function sendMessage(){
  const msg=input.value.trim();
  if(!msg){setStatus("Speak or type a message first.");return;}
  if(isStop(msg)){stopEverything();return;}
  stopped=false;
  setStatus("Thinking...");
  answer.textContent="Routing via Cloud Brain 16.1...";
  try{
    const r=await fetch(API_BASE+"/chat",{method:"POST",headers:headers(),body:JSON.stringify({
      text:msg,conversation_id:conversationId,language:language.value,auto_speak:true
    })});
    const d=await r.json();
    if(!r.ok) throw new Error(d.detail||JSON.stringify(d));
    conversationId=d.conversation_id;
    lastAnswer=d.answer||d.reply||"";
    answer.textContent=lastAnswer;
    setStatus("Reply from "+(d.provider||"Cloud Brain")+" ("+(d.latency_ms||0)+"ms)");
    if(d.auto_speak) speakAnswer();
  }catch(e){
    answer.textContent="Error: "+e.message;
    setStatus("Cloud Brain unavailable.");
  }
}
function speakAnswer(){
  if(stopped||!lastAnswer) return;
  if(!("speechSynthesis" in window)){setStatus("TTS unsupported in this browser.");return;}
  speechSynthesis.cancel();
  const u=new SpeechSynthesisUtterance(lastAnswer);
  u.lang=language.value;
  u.rate=parseFloat(rate.value)||1.0;
  u.pitch=parseFloat(pitch.value)||1.0;
  u.onstart=()=>setStatus("Speaking...");
  u.onend=()=>setStatus("Speech finished.");
  speechSynthesis.speak(u);
}
function stopSpeaking(){speechSynthesis.cancel();setStatus("Speech stopped.");}
function stopEverything(){
  stopped=true;
  if(recognition){try{recognition.stop()}catch(e){}}
  if("speechSynthesis" in window) speechSynthesis.cancel();
  wave.classList.remove("active");
  setStatus("VOICE STOPPED");
}
</script>
</body>
</html>"""


@page_router.get("/voice", response_class=HTMLResponse)
def voice_page():
    return VOICE_BRAIN_HTML
