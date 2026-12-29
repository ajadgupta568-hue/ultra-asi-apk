# ULTRA ASI — Repository Repair Audit (Hindi)

## Kya Issues Mile
1. **Committed Python cache files (`__pycache__/*.pyc`):** Repo mein `.pyc` files tracked thin aur `.gitignore` missing tha.
2. **Weak default `ADMIN_TOKEN`:** `scripts/start_android_backend.sh` mein weak default token tha.
3. **Unauthenticated experimental routes & CORS wildcard:** `ULTRA_ASI/backend/app/main.py` mein private endpoints par auth missing tha aur `allow_origins=["*"]` tha.
4. **Missing root `requirements.txt` & `.env.example`:** Dependency install aur safe env config missing tha.
5. **Duplicate entry points:** Production entry point root `main.py` (`backend/main-j2rfaj.py`) hai, aur `ULTRA_ASI/backend/app/main.py` ko experimental label kiya gaya hai.

## Kya Fix Kiya Gaya
- `.gitignore`, `requirements.txt`, aur `.env.example` add kiye gaye.
- Sabhi tracked `__pycache__/*.pyc` files git se remove kiye gaye (`git rm --cached`).
- `scripts/start_android_backend.sh` ko harden kiya gaya (ab missing/weak `ADMIN_TOKEN` par startup fail hota hai).
- `ULTRA_ASI/backend/app/main.py` mein fail-closed `ADMIN_TOKEN` auth (`X-Admin-Token` + `Authorization: Bearer`) aur strict `CORS_ORIGINS` allowlist add ki gayi. Sirf `/health` public hai.
- `ultra-asi.apk` ko `aapt2` aur `apksigner` se verify karke `docs/APK_VALIDATION.md` mein report save ki gayi.
- Separate branch `repair/audit-and-hardening` par commit kiya gaya (`main` untouched).
