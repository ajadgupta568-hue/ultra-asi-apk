#!/usr/bin/env bash
set -euo pipefail
STAMP="$(date -u +%Y%m%d_%H%M%S)"
BACKUP_DIR="backups/${STAMP}"
mkdir -p "${BACKUP_DIR}"
COUNT=0
for db in *.db ULTRA_ASI/data/*.db; do
  if [ -f "$db" ]; then
    cp "$db" "${BACKUP_DIR}/"
    COUNT=$((COUNT + 1))
  fi
done
echo "[ULTRA ASI] Backed up ${COUNT} database(s) to ${BACKUP_DIR}"
