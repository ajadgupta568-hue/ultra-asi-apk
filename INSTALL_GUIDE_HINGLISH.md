# ULTRA ASI v1.2.2 — Install Guide (Hinglish)

## 1. Android APK Install Karein
- Download: `ultra-asi-v1.2.2.apk` (Android 7.0+ se Android 16 / API 36 compatible).
- Phone mein open karke install karein (`Install unknown apps` allow karein agar prompt aaye).
- App khulte hi live HTTPS Cloud Run backend se connect hota hai.

## 2. Local Backend (Termux / PC)
```bash
git clone -b v1.2.2-upgrade https://github.com/ajadgupta568-hue/ultra-asi-apk.git
cd ultra-asi-apk
pip install -r requirements.txt
export ADMIN_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
bash scripts/start_android_backend.sh
```

## 3. AI Provider Configure Karein (Optional)
- `export GEMINI_API_KEY="AIza..."` (Google AI Studio)
- `export OPENAI_API_KEY="sk-..."`
- Bina key ke backend honestly `NOT CONFIGURED` / `offline_fallback` dikhata hai.
