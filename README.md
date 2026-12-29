# ULTRA ASI — Android-First AI Agent Platform

- **Direct Android APK Download:** [ultra-asi.apk](https://github.com/ajadgupta568-hue/ultra-asi-apk/raw/main/ultra-asi.apk)
- **Live Cloud Backend (Cloud Run):** https://ultra-asi-live-651149338652.asia-south1.run.app
- **Backend Source ZIP:** [ultra_asi_files.zip](https://github.com/ajadgupta568-hue/ultra-asi-apk/raw/main/ultra_asi_files.zip)

## Project Structure
- `main.py` — Unified production FastAPI entry point (`uvicorn main:app`)
- `backend/main-j2rfaj.py` — Legacy Phase 16.1–16.5 backend (preserved)
- `ultra_asi/agents/multi_agent.py` — Phase 16.8 Multi-Agent Intelligence (`/api/agents16`)
- `ultra_asi/system_status.py` — System Health & Status (`/api/system/status`)
- `ULTRA_ASI/` — Experimental modular V1.0 architecture (CentralBrain, SQLite memory, 9 agents, hardened auth & CORS)
- `scripts/` — Android/Termux scripts (`start_android_backend.sh`, `stop_android_backend.sh`, `health_check.sh`, `backup_db.sh`)
- `tests/` — Automated backend tests (`test_ultra_asi.py`)
- `.github/workflows/ci.yml` — GitHub Actions CI (syntax checks + pytest)
- `docs/` — Hindi audit, APK validation & setup docs

## Quick Start (Termux / Local)
```bash
pip install -r requirements.txt
export ADMIN_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
bash scripts/start_android_backend.sh
```

## Run Tests
```bash
python3 -m compileall -q main.py ultra_asi ULTRA_ASI tests backend/main-j2rfaj.py
python3 -m pytest -q tests/
```
