"""ULTRA ASI v1.2 — Safe SQLite Backup & Restore Utilities."""

from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path


def create_backup(db_paths: list[Path], backup_root: Path = Path("backups")) -> dict:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dest_dir = backup_root / stamp
    dest_dir.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for p in db_paths:
        src = Path(p)
        if src.exists() and src.is_file():
            shutil.copy2(src, dest_dir / src.name)
            copied.append(src.name)
    return {"backup_dir": str(dest_dir), "files": copied, "count": len(copied)}


def restore_backup(backup_file: Path, target_db: Path) -> dict:
    src = Path(backup_file)
    dst = Path(target_db)
    if not src.exists() or not src.is_file():
        return {"ok": False, "error": "backup_not_found"}
    safety_copy = None
    if dst.exists():
        safety_copy = str(dst) + ".pre_restore.bak"
        shutil.copy2(dst, safety_copy)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return {"ok": True, "restored_to": str(dst), "safety_backup": safety_copy}
