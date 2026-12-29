#!/usr/bin/env bash
set -euo pipefail
PORT="${PORT:-8016}"
pkill -f "uvicorn main:app.*--port ${PORT}" 2>/dev/null && echo "[ULTRA ASI] Stopped server on port ${PORT}." || echo "[ULTRA ASI] No server running on port ${PORT}."
