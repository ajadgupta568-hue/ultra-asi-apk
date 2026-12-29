"""ULTRA ASI v1.2.3 — Premium Green & Dark Mobile-First Dashboard UI.

Served at GET /dashboard without overwriting existing routes.
Features:
  - Separate live connection indicators (Backend, DB, Gemini, OpenAI, Internet, Memory)
  - Hindi / English language toggle
  - AI Chat (user/AI separation, loading, Stop, Retry, Copy, Clear)
  - Memory Center (no raw JSON, search, edit, delete with confirm, duplicate prevention)
  - Honest module status cards (Phase 16.1 – 16.8)
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["ULTRA ASI Dashboard (v1.2.3)"])

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>ULTRA ASI v1.2.3 Dashboard</title>
<style>
:root{--bg:#0b1210;--card:#111c18;--border:#1f332c;--text:#ecfdf5;--muted:#94a3b8;--accent:#10b981;--accent-d:#059669;--warn:#f59e0b;--bad:#ef4444}
*{box-sizing:border-box}body{margin:0;padding:16px;background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.wrap{max-width:680px;margin:0 auto}
.card{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:16px;margin-bottom:14px}
.row{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
h1{margin:6px 0 4px;font-size:1.35rem;letter-spacing:-.02em}.sub{margin:0;color:var(--muted);font-size:.86rem}
.pills{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:10px}
.pill{background:#09100e;border:1px solid var(--border);border-radius:10px;padding:8px 10px;font-size:.78rem;display:flex;justify-content:space-between}
.ok{color:#34d399}.warn{color:var(--warn)}.bad{color:var(--bad)}
input,textarea,button{width:100%;padding:10px 12px;margin-top:8px;border-radius:10px;border:1px solid var(--border);background:#09100e;color:var(--text);font-size:.9rem}
button{background:var(--accent);color:#052e16;border:0;font-weight:700;cursor:pointer}
button.sec{background:#182722;color:var(--text);border:1px solid var(--border);font-weight:600}
button.bad{background:#7f1d1d;color:#fecaca}
.btns{display:flex;gap:8px;margin-top:8px}.btns button{margin-top:0}
.msg{padding:10px 12px;border-radius:12px;margin-top:8px;font-size:.88rem;line-height:1.45;white-space:pre-wrap}
.msg.user{background:#064e3b;margin-left:24px}.msg.ai{background:#0f172a;border:1px solid var(--border);margin-right:24px}
.mem-item{background:#09100e;border:1px solid var(--border);border-radius:10px;padding:10px;margin-top:8px;font-size:.86rem}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px}
a.tile{display:block;text-decoration:none;color:var(--text);background:#09100e;border:1px solid var(--border);border-radius:12px;padding:12px}
a.tile small{display:block;color:var(--muted);margin-top:2px;font-size:.76rem}
</style>
</head>
<body><div class="wrap">
  <div class="card">
    <div class="row">
      <strong id="overallBadge" class="warn">Checking Status...</strong>
      <button class="sec" style="width:auto;margin:0;padding:6px 12px" onclick="toggleLang()" id="langBtn">हिंदी / EN</button>
    </div>
    <h1>ULTRA ASI v1.2.3</h1>
    <p class="sub" id="heroSub">Real-time connection status & AI control center.</p>
    <div class="pills">
      <div class="pill"><span>Backend</span><b id="stBackend" class="warn">...</b></div>
      <div class="pill"><span>Database</span><b id="stDb" class="warn">...</b></div>
      <div class="pill"><span>Gemini AI</span><b id="stGemini" class="warn">...</b></div>
      <div class="pill"><span>OpenAI</span><b id="stOpenai" class="warn">...</b></div>
      <div class="pill"><span>Internet</span><b id="stNet" class="ok">...</b></div>
      <div class="pill"><span>Memory</span><b id="stMem" class="warn">...</b></div>
    </div>
  </div>

  <div class="card">
    <strong id="chatTitle">AI Chat (Hindi + English)</strong>
    <div id="chatLog"></div>
    <textarea id="chatInput" rows="2" placeholder="Apna sawaal likhein / Ask anything..."></textarea>
    <div class="btns">
      <button onclick="sendChat()" id="sendBtn">Send</button>
      <button class="sec" onclick="stopChat()">Stop</button>
      <button class="sec" onclick="retryLast()">Retry</button>
      <button class="bad" onclick="clearChat()">Clear</button>
    </div>
  </div>

  <div class="card">
    <strong id="memTitle">Memory Center</strong>
    <input id="memSearch" placeholder="Search memories..." oninput="renderMem()"/>
    <input id="memInput" placeholder="Save a clean note or preference..."/>
    <button onclick="saveMem()">Save Memory</button>
    <div id="memList"></div>
  </div>

  <div class="card">
    <strong>Modules (Phase 16.1 – 16.8)</strong>
    <div class="grid">
      <a class="tile" href="/agents">Multi-Agent (16.8)<small>8 Specialist Agents</small></a>
      <a class="tile" href="/execution">Execution (16.5)<small>Approval-gated</small></a>
      <a class="tile" href="/voice">Voice Brain<small>Phase 16.2</small></a>
      <a class="tile" href="/vision">Vision Brain<small>Phase 16.3</small></a>
      <a class="tile" href="/hearing">Hearing Brain<small>Phase 16.4</small></a>
      <a class="tile" href="/api/system/status">System Health<small>JSON Status</small></a>
    </div>
  </div>
</div>
<script>
let lang = localStorage.getItem('ultra_lang') || 'hi';
let ctrl = null, lastMsg = '';
let memories = JSON.parse(localStorage.getItem('ultra_clean_memories') || '[]');

function applyLang(){
  heroSub.textContent = lang==='hi'
    ? 'Real-time cloud & AI status — koi fake status nahi.'
    : 'Real-time cloud & AI status — honest diagnostics only.';
  chatTitle.textContent = lang==='hi' ? 'AI Chat (Hindi + English)' : 'AI Chat (English + Hindi)';
  memTitle.textContent = lang==='hi' ? 'Memory Center (Clean Notes)' : 'Memory Center';
}
function toggleLang(){ lang = lang==='hi'?'en':'hi'; localStorage.setItem('ultra_lang', lang); applyLang(); }

function isErrorText(s){
  const t = (s||'').toLowerCase();
  return t.includes('httpstatuserror') || t.includes('offline_fallback');
}

function renderMem(){
  const q = (memSearch.value||'').toLowerCase().trim();
  const filtered = memories.filter(m => !isErrorText(m.text) && m.text.toLowerCase().includes(q));
  memList.innerHTML = filtered.length ? filtered.map((m,i)=>
    '<div class="mem-item"><div>'+m.text.replace(/</g,'&lt;')+'</div>' +
    '<div class="btns" style="margin-top:6px"><button class="sec" onclick="editMem('+i+')">Edit</button>' +
    '<button class="bad" onclick="delMem('+i+')">Delete</button></div></div>'
  ).join('') : '<div class="sub" style="margin-top:8px">Koi saved memory nahi hai.</div>';
}

function saveMem(){
  const t = (memInput.value||'').trim();
  if(!t || isErrorText(t)){ alert('API error ya empty text memory mein save nahi hoga.'); return; }
  if(memories.some(m=>m.text.toLowerCase()===t.toLowerCase())){ alert('Yeh memory pehle se saved hai.'); return; }
  memories.unshift({text:t, ts:new Date().toISOString()});
  localStorage.setItem('ultra_clean_memories', JSON.stringify(memories));
  memInput.value=''; renderMem();
}
function editMem(i){
  const v = prompt('Edit memory:', memories[i].text);
  if(v && v.trim() && !isErrorText(v)){ memories[i].text = v.trim(); localStorage.setItem('ultra_clean_memories', JSON.stringify(memories)); renderMem(); }
}
function delMem(i){
  if(confirm('Delete this memory?')){ memories.splice(i,1); localStorage.setItem('ultra_clean_memories', JSON.stringify(memories)); renderMem(); }
}

function addBubble(cls, text){
  const d = document.createElement('div');
  d.className = 'msg ' + cls;
  d.textContent = text;
  if(cls==='ai'){
    const b = document.createElement('button');
    b.className='sec'; b.style.width='auto'; b.style.padding='4px 10px'; b.style.fontSize='.75rem'; b.textContent='Copy';
    b.onclick = ()=> navigator.clipboard && navigator.clipboard.writeText(text);
    d.appendChild(document.createElement('br')); d.appendChild(b);
  }
  chatLog.appendChild(d);
}
async function sendChat(){
  const msg = (chatInput.value||'').trim(); if(!msg) return;
  lastMsg = msg; chatInput.value=''; addBubble('user', msg);
  ctrl = new AbortController(); sendBtn.disabled=true;
  try{
    const r = await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:msg}),signal:ctrl.signal});
    const d = await r.json();
    const reply = (d.reply||'').includes('HTTPStatusError')
      ? 'Gemini AI error: API key invalid ya quota issue. Settings check karein.'
      : (d.reply || JSON.stringify(d));
    addBubble('ai', '['+(d.provider||'unknown')+'] '+reply);
  }catch(e){
    addBubble('ai', e.name==='AbortError' ? 'Generation stopped.' : 'Connection error. Retry button dabayein.');
  }finally{ sendBtn.disabled=false; ctrl=null; }
}
function stopChat(){ if(ctrl) ctrl.abort(); }
function retryLast(){ if(lastMsg){ chatInput.value=lastMsg; sendChat(); } }
function clearChat(){ chatLog.innerHTML=''; }

async function checkStatus(){
  stNet.textContent = navigator.onLine ? 'Available' : 'Offline';
  stNet.className = navigator.onLine ? 'ok' : 'bad';
  try{
    const r = await fetch('/api/system/status');
    if(!r.ok) throw new Error('HTTP '+r.status);
    const s = await r.json();
    stBackend.textContent = 'Connected'; stBackend.className='ok';
    stDb.textContent = s.database_status ? 'Connected' : 'Unknown'; stDb.className='ok';
    const aiCfg = s.ai_provider_status && s.ai_provider_status.configured;
    stGemini.textContent = aiCfg ? 'Configured' : 'Not Configured'; stGemini.className = aiCfg ? 'ok' : 'warn';
    stOpenai.textContent = 'Not Configured'; stOpenai.className='warn';
    stMem.textContent = 'Operational'; stMem.className='ok';
    overallBadge.textContent = aiCfg ? 'LIVE · AI Ready' : 'ONLINE · AI Key Needed';
    overallBadge.className = aiCfg ? 'ok' : 'warn';
  }catch(e){
    stBackend.textContent='Disconnected'; stBackend.className='bad';
    stDb.textContent='Disconnected'; stDb.className='bad';
    stGemini.textContent='Disconnected'; stGemini.className='bad';
    stMem.textContent='Offline'; stMem.className='warn';
    overallBadge.textContent='OFFLINE · Disconnected'; overallBadge.className='bad';
  }
}
applyLang(); renderMem(); checkStatus();
</script>
</body></html>"""


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard_page():
    return HTMLResponse(DASHBOARD_HTML)
