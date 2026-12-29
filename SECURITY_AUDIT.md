# ULTRA ASI v1.2.2 — Security Audit

- **Authentication:** Fail-closed `ADMIN_TOKEN` / `OWNER_TOKEN_SECRET` (`503` if unset, `401` if invalid/missing, supports `X-Admin-Token` and `Authorization: Bearer`).
- **Rate Limiting:** Sliding-window `RateLimiter` in `ultra_asi/security.py`.
- **Emergency STOP:** Persistent SQLite state in `ultra_asi_security.db`.
- **Secret Redaction:** `sk-...`, `AIza...`, and `Bearer ...` redacted to `[REDACTED]` in audit logs.
- **Error Handling:** Global middleware adds `X-Request-ID` and returns generic JSON `500` without leaking internal stack traces.
- **Backup Integrity:** `PRAGMA quick_check` validation, path traversal block (`..`, absolute paths), and automatic `.pre_restore.bak` safety copy.
- **Android Network Security:** Scoped `network_security_config.xml` — cleartext HTTP allowed **only** for `127.0.0.1` and `localhost`; HTTPS mandatory for remote hosts.
- **Minimal Permissions:** Only `INTERNET` and `ACCESS_NETWORK_STATE` (no `CAMERA` or `RECORD_AUDIO` requested until native handlers are implemented).
