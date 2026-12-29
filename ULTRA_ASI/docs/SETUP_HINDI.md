# ULTRA ASI V1.0 — Hindi Setup Guide

## Architecture
- `ULTRA_ASI/backend/app/core/config.py` — Config & env vars
- `ULTRA_ASI/backend/app/database/db.py` — SQLite schema (10 tables)
- `ULTRA_ASI/backend/app/intelligence/provider_manager.py` — Local + Cloud Hybrid AI
- `ULTRA_ASI/backend/app/memory/memory_manager.py` — Persistent long-term memory
- `ULTRA_ASI/backend/app/agents/agent_registry.py` — 9 specialist agents
- `ULTRA_ASI/backend/app/tools/approval_manager.py` — Approval workflow + expiry + audit log
- `ULTRA_ASI/backend/app/brain/central_brain.py` — `CentralBrain` orchestrator
- `ULTRA_ASI/backend/app/main.py` — FastAPI server

## Run Commands
```bash
pip install fastapi uvicorn httpx pydantic python-multipart
export ADMIN_TOKEN="my-long-secret"
python3 -m uvicorn ULTRA_ASI.backend.app.main:app --host 127.0.0.1 --port 8016
```

## Health Check
```bash
curl http://127.0.0.1:8016/health
curl http://127.0.0.1:8016/api/system/status
```
