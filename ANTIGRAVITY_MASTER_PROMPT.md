# ULTRA ASI — Antigravity Agent Master Prompt

You are working on **ULTRA ASI**, a modular FastAPI + SQLite AI Agent Operating System with a mobile-first web dashboard.

## Rules for Every Phase
1. Keep all modules cleanly separated inside `backend/`.
2. Enforce fail-closed auth (`ADMIN_TOKEN` or `OWNER_TOKEN_SECRET`), owner approval before sensitive actions, audit logs, and an emergency STOP control.
3. Never hardcode secrets or execute arbitrary shell commands without explicit allowlisting and owner approval.
4. Verify every Python file with `python3 -m py_compile` before committing.
5. Update `README.md` with exact run and test commands after each phase.
