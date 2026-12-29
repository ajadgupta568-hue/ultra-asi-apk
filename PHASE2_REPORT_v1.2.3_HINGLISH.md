# ULTRA ASI v1.2.3 (Phase 2) — Hinglish Report

## Verified Changes (`ultra-asi-v1.2.3`)
- **`ultra_asi/multimodal.py`:** `GET /api/multimodal/status` aur `POST /api/multimodal/chat` (fail-closed auth, Emergency STOP `423`, image MIME allowlist `JPEG/PNG/WebP`, 8 MB limit, honest `503` when no AI key is configured). Registered in root **`main.py`** (**51 total OpenAPI paths**).
- **`ultra-asi-v1.2.3-mm.apk`:**
  - `RECORD_AUDIO` aur `CAMERA` permissions added (`android:required="false"` hardware features).
  - `AppWebChromeClient.onPermissionRequest()` origin allowlist check + Android runtime permission prompt (`onRequestPermissionsResult()`).
  - Package: `com.ultraasi.app`, `versionCode=7`, `versionName=1.2.3-mm`, `targetSdkVersion=36` (Android 16).
  - `apksigner verify` → **Passed**.
  - **SHA-256:** `2d4eaf5f76e5e35b76a7d0519eed616112f17077f4577e44432c4496e1fe8eba`
- **All 4 Previous APKs Preserved:** `v1.2`, `v1.2.1`, `v1.2.2`, `v1.2.3`.

## NOT TESTED (Honestly Reported)
- **Physical Android device mic/camera runtime prompt:** `adb` device remote VM par available nahi hai.
- **Live Gemini / OpenAI multimodal call:** Valid `AIza...` / `sk-...` key abhi configure karni baki hai.
- **Production Cloud Run deploy:** Intentionally NOT executed.
