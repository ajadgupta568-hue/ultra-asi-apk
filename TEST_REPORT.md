# ULTRA ASI v1.2.4 — Test Report

- **Unit test PASS:** `compileall`, OpenAPI routes (54 paths), `/api/ai/diagnostics`, `/api/ai/test` (unconfigured honest `503`), existing 5 regression suites (`5/5`).
- **Simulated test PASS:** Gemini timeout → OpenAI fallback error handling + memory guard.
- **Live inference:** **NOT TESTED** (`SHELL_GEMINI_KEY=UNSET`, `SHELL_OPENAI_KEY=UNSET`).
- **APK verification:** `ultra-asi-v1.2.4.apk` (`versionCode=8`, `versionName=1.2.4`, `targetSdkVersion=36`), `apksigner verify` **PASS**, SHA-256 `c1f7a6aa1fdb8d62ec8ee63a2d2be79c3f638756f4ede0dd350f0b05eb5b70bf`.
- **Physical device install:** **NOT TESTED** (`adb` unavailable in remote VM).
