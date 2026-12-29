#!/usr/bin/env bash
set -euo pipefail
URL="${1:-http://127.0.0.1:8016}"
echo "[ULTRA ASI] Checking ${URL}/health ..."
curl -fsS "${URL}/health"
echo ""
echo "[ULTRA ASI] Checking ${URL}/api/system/status ..."
curl -fsS "${URL}/api/system/status" || true
echo ""
