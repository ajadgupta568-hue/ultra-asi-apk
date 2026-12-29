"""Automated tests for ULTRA ASI (V1.0 core + Phase 16.8 + system status)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from fastapi import HTTPException

from ULTRA_ASI.backend.app.agents.agent_registry import list_agents
from ULTRA_ASI.backend.app.brain.central_brain import CentralBrain
from ULTRA_ASI.backend.app.database.db import init_db
from ULTRA_ASI.backend.app.main import health, require_admin
from ultra_asi.agents import multi_agent as ma
from ultra_asi.system_status import system_status


def test_health_and_system_status():
    assert health()["status"] == "ok"
    s = system_status()
    assert s["backend_status"] == "online"
    assert "phase_16_8_multi_agent" in s["active_modules"]


def test_fail_closed_auth(monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("OWNER_TOKEN_SECRET", raising=False)
    try:
        require_admin("any", None)
        raise AssertionError("Expected 503 when ADMIN_TOKEN is unset")
    except HTTPException as exc:
        assert exc.status_code == 503

    monkeypatch.setenv("ADMIN_TOKEN", "strong-test-secret-token-12345")
    try:
        require_admin("wrong", None)
        raise AssertionError("Expected 401 for wrong token")
    except HTTPException as exc:
        assert exc.status_code == 401

    assert require_admin("strong-test-secret-token-12345", None) is True
    assert require_admin(None, "Bearer strong-test-secret-token-12345") is True


def test_central_brain_memory_and_approvals(tmp_path: Path):
    db_file = tmp_path / "test_v1.db"
    init_db(db_file)
    brain = CentralBrain(db_path=db_file)

    assert len(list_agents()) == 9

    mem = brain.memory.save("Hindi English hybrid brain", "PROJECT")
    assert len(brain.memory.search("hybrid")) == 1
    assert brain.memory.delete(mem["id"]) is True

    r_chat = brain.process_message("Python FastAPI kaise seekhein?")
    assert r_chat["agent_id"] == "coding"
    assert r_chat["intent"] == "QUESTION"

    r_sens = brain.process_message("Please delete old files now")
    assert r_sens["intent"] == "SENSITIVE_ACTION"
    aid = r_sens["approval"]["id"]
    dec = brain.approvals.decide(aid, approve=False, note="Test reject")
    assert dec["ok"] is True and dec["status"] == "REJECTED"


def test_phase_16_8_multi_agent_offline(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_ma.db"
    monkeypatch.setattr(ma, "DB_PATH", str(db_file))
    ma.init_db()
    monkeypatch.setenv("ADMIN_TOKEN", "strong-test-secret-token-12345")

    h = ma.multi_agent_health()
    assert h["phase"] == "16.8" and h["registered_agents"] == 8

    sc = ma.add_shared_context(ma.SharedContextRequest(agent_id="all", content="Android-first"), True)
    assert sc["status"] == "SAVED"

    res = asyncio.run(
        ma.start_multi_agent_run(
            ma.RunRequest(
                task="Plan Android dashboard security",
                context="FastAPI + SQLite",
                agents=["research", "coding", "security"],
            ),
            True,
        )
    )
    assert res["execution_mode"] == "OFFLINE"
    assert res["verification"]["passed"] is True
    assert len(res["agents"]) == 3


def test_v1_2_security_backup_and_voice_vision(tmp_path: Path):
    from ultra_asi import backup, security, voice_vision

    # Rate limiter
    rl = security.RateLimiter(max_requests=2, window_seconds=60)
    assert rl.allow("client1") is True
    assert rl.allow("client1") is True
    assert rl.allow("client1") is False

    # Emergency STOP & audit secret redaction
    sec_db = tmp_path / "sec.db"
    security.init_security_db(sec_db)
    assert security.is_emergency_stop_active(sec_db) is False
    security.set_emergency_stop(True, sec_db)
    assert security.is_emergency_stop_active(sec_db) is True
    entry = security.record_audit("KEY_TEST", "token Bearer abcdefghijklmnop", db_path=sec_db)
    assert "[REDACTED]" in entry["details"]
    assert len(security.list_audit_logs(10, sec_db)) >= 2

    # Backup & restore with pre-restore safety copy
    bk = backup.create_backup([sec_db], backup_root=tmp_path / "bks")
    assert bk["count"] == 1
    restored = backup.restore_backup(Path(bk["backup_dir"]) / sec_db.name, sec_db)
    assert restored["ok"] is True and restored["safety_backup"] is not None

    # Voice & vision honest status
    vs = voice_vision.voice_status()
    assert "hi-IN" in vs["languages"] and vs["requires_mic_permission"] is True
    vis = voice_vision.vision_status()
    assert vis["max_image_mb"] == 8 and vis["requires_camera_or_file_permission"] is True
