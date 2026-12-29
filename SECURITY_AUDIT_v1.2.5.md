# ULTRA ASI v1.2.5 — Security Audit Report

- **Branch:** `ultra-asi-v1.2.5-security` (baseline `2794873`)
- **`main` Modified:** No
- **Production Cloud Run Modified / Deployed:** No
- **Signing-Key Continuity:** Preserved (`CN=ULTRA ASI, O=Local, C=IN`)

## Android WebView Hardening (`MainActivity.java`)
- Strict `Uri.getScheme()` + `Uri.getHost()` allowlist validation (prevents prefix-spoofing URLs).
- Allowed remote origin: `https://ultra-asi-live-651149338652.asia-south1.run.app` (HTTPS only).
- Allowed local dev: `http://127.0.0.1`, `http://localhost`, and `file:///android_asset/`.
- Disabled: `setAllowFileAccess(false)`, `setAllowContentAccess(false)`, `setAllowFileAccessFromFileURLs(false)`, `setAllowUniversalAccessFromFileURLs(false)`, `setGeolocationEnabled(false)`, `setSaveFormData(false)`, `MIXED_CONTENT_NEVER_ALLOW`.
- `AppWebChromeClient.onPermissionRequest()` denies unexpected resources and requires explicit Android runtime permission (`RECORD_AUDIO` / `CAMERA`) from validated origins only.
- `onDestroy()` cleans up WebView (`stopLoading()`, `loadUrl("about:blank")`, `destroy()`).
- `AndroidManifest.xml`: `allowBackup="false"`, scoped `network_security_config.xml`, `versionCode=9`, `versionName=1.2.5`, `targetSdkVersion=36` (Android 16).

## Backend Security
- Fail-closed owner auth (`ADMIN_TOKEN` / `OWNER_TOKEN_SECRET`).
- Sliding-window rate limiter, persistent SQLite Emergency STOP, secret-redacting audit logs.
- `X-Request-ID` middleware and safe JSON `500` handler (no stack traces).
- Backup/restore path traversal block + `PRAGMA quick_check` + `.pre_restore.bak` safety copy.
- No API keys embedded in APK or committed to GitHub.
