# ULTRA ASI v1.2.3 — Security Audit Report (Hinglish)

## Android & WebView Hardening
- **`MainActivity.java`:**
  - `setAllowFileAccess(false)` aur `setAllowContentAccess(false)` enabled.
  - `MIXED_CONTENT_NEVER_ALLOW` enabled.
  - `shouldOverrideUrlLoading()` se URL navigation sirf `file:///android_asset/`, live Cloud Run HTTPS origin, aur `127.0.0.1` / `localhost` tak limited hai.
  - `onDestroy()` mein WebView cleanup (`stopLoading()`, `loadUrl("about:blank")`, `destroy()`) add kiya gaya memory leak rokne ke liye.
- **`AndroidManifest.xml`:**
  - `android:allowBackup="false"` set kiya gaya.
  - Scoped `network_security_config.xml` (cleartext sirf `127.0.0.1` / `localhost`; remote HTTPS mandatory).
  - Minimal permissions: sirf `INTERNET` aur `ACCESS_NETWORK_STATE`.
  - No hardcoded API keys or secrets inside APK.

## Backend Security
- Fail-closed owner auth (`ADMIN_TOKEN` / `OWNER_TOKEN_SECRET`), `X-Admin-Token` + `Authorization: Bearer`.
- `X-Request-ID` middleware aur safe global JSON `500` error handler (no stack traces).
- Sliding-window rate limiter, persistent SQLite Emergency STOP, aur secret-redacting audit logs.
- Backup/restore path traversal protection, `PRAGMA quick_check`, aur `.pre_restore.bak` safety copy.

## Honest Limitation Note
Security 100% guarantee nahi ki ja sakti. Debug signing key local development ke liye use hui hai; Play Store / public release ke liye alag release keystore use karein.
