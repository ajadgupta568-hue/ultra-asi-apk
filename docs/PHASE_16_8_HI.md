# ULTRA ASI — Phase 16.8: Multi-Agent Intelligence

Google Antigravity Workspace ke liye taiyar Phase 16.8 module.

## File Structure
- `ultra_asi/agents/multi_agent.py` — Master Orchestrator, 8 specialist agents, shared context, offline fallback, CEO synthesis, verification, audit log & approval queue (`/api/agents16`).
- `backend/main-j2rfaj.py` — Main FastAPI app (router registered as `multi_agent_16_8_router`).

## Environment Variables
```env
ADMIN_TOKEN=YOUR_LONG_RANDOM_SECRET
ULTRA_MULTI_AGENT_DB=ultra_asi_multi_agent.db
CLOUD_BRAIN_CHAT_URL=http://127.0.0.1:8016/api/chat
CLOUD_BRAIN_ADMIN_TOKEN=YOUR_LONG_RANDOM_SECRET
MULTI_AGENT_TIMEOUT=60
```

## API Endpoints (`/api/agents16`)
| Endpoint | Auth | Kaam |
|---|---|---|
| `GET /api/agents16/health` | Public | Module status & agent count |
| `GET /api/agents16/registry` | `X-Admin-Token` | 8 specialist agents ki list |
| `POST /api/agents16/run` | `X-Admin-Token` | Multi-agent run + CEO synthesis |
| `GET /api/agents16/runs` | `X-Admin-Token` | Run history |
| `GET /api/agents16/runs/{run_id}` | `X-Admin-Token` | Run details & agent results |
| `POST /api/agents16/shared-context` | `X-Admin-Token` | Shared context save |
| `GET /api/agents16/shared-context` | `X-Admin-Token` | Shared context list |
| `POST /api/agents16/approvals` | `X-Admin-Token` | Approval queue mein action record |
| `GET /api/agents16/approvals` | `X-Admin-Token` | Pending approvals list |
| `GET /api/agents16/audit` | `X-Admin-Token` | Audit log history |

## Known Limitations
- Offline fallback sirf planning template return karta hai, real AI inference nahi.
- Approval queue sirf record karta hai; koi external action auto-execute nahi hota.
