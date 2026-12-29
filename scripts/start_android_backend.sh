#!/usr/bin/env bash
# ULTRA ASI — Android Local Backend Startup Script
# Binds to 127.0.0.1:8016 for local Android access (Termux / Python)

set -euo pipefail

HOST="${ULTRA_HOST:-127.0.0.1}"
PORT="${PORT:-8016}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT_DIR}"

echo "[ULTRA ASI] Checking Python..."
if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 not found. In Termux run: pkg install python -y"
  exit 1
fi

echo "[ULTRA ASI] Checking required packages..."
python3 - <<'PY'
import importlib, sys
missing = []
for pkg in ("fastapi", "uvicorn", "httpx", "pydantic"):
    try:
        importlib.import_module(pkg)
    except Exception:
        missing.append(pkg)
if missing:
    print("ERROR: Missing packages:", ", ".join(missing))
    print("Run: pip install " + " ".join(missing) + " python-multipart")
    sys.exit(1)
print("[ULTRA ASI] Dependencies OK.")
PY

echo "[ULTRA ASI] Checking if port ${PORT} is already in use..."
if command -v curl >/dev/null 2>&1 && curl -fsS "http://${HOST}:${PORT}/health" >/dev/null 2>&1; then
  echo "[ULTRA ASI] Server is already running and healthy at http://${HOST}:${PORT}"
  exit 0
fi

export ADMIN_TOKEN="${ADMIN_TOKEN:-change-this-to-a-long-random-secret}"
echo "[ULTRA ASI] Starting backend on http://${HOST}:${PORT} ..."
exec python3 -m uvicorn main:app --host "${HOST}" --port "${PORT}"
