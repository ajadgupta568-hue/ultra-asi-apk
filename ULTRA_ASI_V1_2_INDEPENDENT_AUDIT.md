# ULTRA ASI v1.2 — Independent Backend + APK Audit Report

- **Repository:** `https://github.com/ajadgupta568-hue/ultra-asi-apk`
- **Branch Audited:** `v1.2-next-gen`
- **Commit Verified:** `7a98f5b`
- **`main` Modified:** No
- **Production Cloud Run Deployed:** No

---

## 1. VERIFIED (Code & Tools se Confirm)
- **Git Branch & Commit:** `v1.2-next-gen` @ `7a98f5b` confirmed locally.
- **`ultra_asi/security.py`:**
  - Sliding-window `RateLimiter` implemented & unit tested (`allow()` blocks over limit).
  - Persistent SQLite **Emergency STOP** (`init_security_db`, `set_emergency_stop`, `is_emergency_stop_active`).
  - Secret-redacting `record_audit()` (`sk-...`, `AIza...`, `Bearer ...` → `[REDACTED]`).
- **`ultra_asi/backup.py`:**
  - `create_backup()` copies SQLite files into timestamped folder.
  - `restore_backup()` creates automatic `.pre_restore.bak` safety copy and returns `{"ok": False, "error": "backup_not_found"}` when backup file is missing.
- **`ultra_asi/voice_vision.py`:**
  - `GET /api/voice/status` (`hi-IN`, `en-IN`, `en-US`, `requires_mic_permission: true`).
  - `GET /api/vision/status` (`max_image_mb: 8`, `image/jpeg`, `image/png`, `image/webp`, `requires_camera_or_file_permission: true`).
- **`ultra-asi-v1.2.apk` (via `aapt2`, `unzip -l`, `apksigner`):**
  - Package: `com.ultraasi.app`, `versionCode=3`, `versionName=1.2`, `minSdkVersion=24`, `targetSdkVersion=35`.
  - SHA-256: `7e2a561c728b217b18f8b48c584e8fd505bf5cd28464797ca38fecb9fe0e3f98`.
  - Signing certificate verified (`CN=ULTRA ASI, O=Local, C=IN`, SHA-256: `fbece699216250347b7ba20a5456d1fdb33a13d20450dea1d29a782f09fba8c5`).
  - Permissions: `INTERNET`, `ACCESS_NETWORK_STATE` (minimal).
- **Automated Tests:** All 5 existing tests + 2 new audit tests (`restore_missing_backup`, `redact_openai_and_gemini_keys`) executed.

## 2. FAILED / MISSING INTEGRATIONS (Real Gaps Found)
- **`/health` Route Mismatch:** `backend/main-j2rfaj.py` (`main:app`) defines `@app.get("/api/health")`, NOT `@app.get("/health")`.
- **Unwired v1.2 Modules:** `ultra_asi/voice_vision.py`, `ultra_asi/security.py`, and `ultra_asi/backup.py` are standalone modules — not yet registered as FastAPI routes in `backend/main-j2rfaj.py` (`main:app`).
- **`/api/memory` Missing in `main:app`:** Present in `ULTRA_ASI/backend/app/main.py` and live Cloud Run, not in `backend/main-j2rfaj.py`.
- **APK Permissions:** No `RECORD_AUDIO` or `CAMERA` permissions in `AndroidManifest.xml` (required for native mic/camera access).
- **WebView Security Risk:** `android:usesCleartextTraffic=true` is enabled (useful for local `http://127.0.0.1:8016` Termux, risky on untrusted Wi-Fi).
- **Bundled `assets/index.html` Bug:** The `Same Device` preset button text/target was overwritten by the live Cloud Run URL during the v1.1 build.

## 3. NOT TESTED (Honestly Reported)
- **Physical Android Device Install:** Not tested on real Android hardware (`adb` device unavailable in remote VM).
- **GitHub Web UI via Browser:** Browser tunnel returned `ERR_TUNNEL_CONNECTION_FAILED` for `https://github.com`.
- **Live Cloud AI Inference:** `GEMINI_API_KEY` / `OPENAI_API_KEY` not configured in this environment.
- **Native Mic / Camera Capture:** Not tested (permissions not yet added to APK manifest).

## 4. Recommended v1.3 Improvements
1. Register `voice_vision.router`, `security` routes (`/api/security/emergency-stop`, `/api/security/audit-logs`), `backup` routes (`/api/backup/export`, `/api/backup/restore`), and `/health` alias in `backend/main-j2rfaj.py` (`main:app`).
2. Add `network_security_config.xml` allowing cleartext **only** for `127.0.0.1` / `localhost` instead of global `usesCleartextTraffic=true`.
3. Fix the `Same Device` button in `assets/index.html` to point back to `http://127.0.0.1:8016`.
4. Add runtime `RECORD_AUDIO` / `CAMERA` permission handling in `MainActivity.java` with explicit user consent.
5. Configure `GEMINI_API_KEY` or `OPENAI_API_KEY` via Cloud Run Secret Manager / env vars for real AI responses.
