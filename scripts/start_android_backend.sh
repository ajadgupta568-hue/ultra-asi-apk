#!/usr/bin/env bash
# ULTRA ASI — Hardened Android Local Backend Startup Script
# Refuses to start with a missing/weak ADMIN_TOKEN.

set -euo pipefail

HOST="${ULTRA_HOST:-127.0.0.1}"
PORT="${PORT:-8016}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT_DIR}"

if [ -z "${ADMIN_TOKEN:-}" ] || [ "${ADMIN_TOKEN}" = "change-this-to-a-long-random-secret" ] || [ "${#ADMIN_TOKEN}" -lt 16 ]; then
  echo "ERROR: ADMIN_TOKEN is missing or too weak (minimum 16 characters)."
  echo "Generate a secure token and export it first:"
  echo '  export ADMIN_TOKEN="$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")"'
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 not found. In Termux run: pkg install python -y"
  exit 1
fi

python3 - <<'PY'
import importlib, sqlite3, sys
missing = []
for pkg in ("fastapi", "uvicorn", "httpx", "pydantic"):
    try:
        importlib.import_module(pkg)
    except Exception:
        missing.append(pkg)
if missing:
    print("ERROR: Missing packages:", ", ".join(missing))
    print("Run: pip install -r requirements.txt")
    sys.exit(1)
print("[ULTRA ASI] Python, SQLite3 & dependencies OK.")
PY

if command -v curl >/dev/null 2>&1 && curl -fsS "http://${HOST}:${PORT}/health" >/dev/null 2>&1; then
  echo "[ULTRA ASI] Server is already running and healthy at http://${HOST}:${PORT}"
  exit 0
fi

echo "[ULTRA ASI] Starting production backend (main:app) on http://${HOST}:${PORT} ..."
exec python3 -m uvicorn main:app --host "${HOST}" --port "${PORT}"
