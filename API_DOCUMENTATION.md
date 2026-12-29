# ULTRA ASI v1.2.2 — API Documentation

All private endpoints require either `X-Admin-Token: <TOKEN>` or `Authorization: Bearer <TOKEN>`.

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health` | Public | Production health alias |
| GET | `/api/health` | Public | Legacy health endpoint |
| GET | `/api/system/status` | Public | System, DB & module status |
| GET | `/api/voice/status` | Public | Honest voice capability status (`hi-IN`, `en-IN`, `en-US`) |
| GET | `/api/vision/status` | Public | Honest vision capability status (8 MB cap, MIME allowlist) |
| GET | `/api/security/status` | Owner | Emergency STOP, audit count, rate limit status |
| GET | `/api/security/providers` | Owner | Honest `CONFIGURED` / `NOT CONFIGURED` AI provider status |
| POST | `/api/security/emergency-stop` | Owner | Enable/disable persistent Emergency STOP |
| GET | `/api/security/audit-logs` | Owner | Secret-redacted audit logs |
| GET/POST | `/api/backup/export` | Owner | Create timestamped SQLite backup |
| POST | `/api/backup/restore` | Owner | Safe restore with `PRAGMA quick_check` + `.pre_restore.bak` |
| GET/POST | `/api/memory` | Owner | List/save persistent memories |
| GET | `/api/memory/search?q=` | Owner | Search persistent memories |
| DELETE | `/api/memory/{memory_id}` | Owner | Delete a memory entry |
