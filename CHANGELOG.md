# Changelog — ULTRA ASI

## v1.2.2 (`v1.2.2-upgrade`)
- Added `X-Request-ID` middleware and safe global JSON error handler (no internal stack traces) in `main.py`.
- Added `GET /api/backup/export` alongside `POST /api/backup/export`.
- Added `GET /api/security/providers` returning honest `CONFIGURED` / `NOT CONFIGURED` status (zero secrets exposed).
- Built `ultra-asi-v1.2.2.apk` (`versionCode=5`, `targetSdkVersion=36` / Android 16) with scoped `network_security_config.xml` (cleartext only for `127.0.0.1` / `localhost`).
- Preserved `ultra-asi-v1.2.apk` and `ultra-asi-v1.2.1.apk`.

## v1.2.1 (`v1.2-next-gen`)
- Integrated `/health`, `voice_vision.py`, `security_routes.py`, backup/restore with `PRAGMA quick_check`, and `/api/memory` into `main:app`.
- Fixed `Same Device` button in `assets/index.html`.
- Built `ultra-asi-v1.2.1.apk` (`versionCode=4`, `targetSdkVersion=35`).
