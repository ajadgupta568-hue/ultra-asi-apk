# ULTRA ASI — Android Local Backend Setup (Hindi/Hinglish)

## Root Cause
`main-j2rfaj.py` ke naam mein hyphen (`-`) hone ki wajah se `uvicorn main-j2rfaj:app` kai environments mein valid Python module nahi mana jata. Isse bachne ke liye repo root par ek clean **`main.py`** entry point add kiya gaya hai jo **`backend/main-j2rfaj.py`** ko load karta hai.

## Correct Startup Command (Termux / Android)
```bash
pkg update -y && pkg install python git curl -y
pip install fastapi uvicorn httpx pydantic python-multipart
git clone https://github.com/ajadgupta568-hue/ultra-asi-apk.git
cd ultra-asi-apk
export ADMIN_TOKEN="my-long-secret-token"
bash scripts/start_android_backend.sh
```

Ya directly:
```bash
python3 -m uvicorn main:app --host 127.0.0.1 --port 8016
```

## Health Check
```bash
curl http://127.0.0.1:8016/health
curl http://127.0.0.1:8016/api/system/status
```

## Background mein Kill hone se Rokein
1. Termux notification shade mein **Acquire wakelock** par tap karein.
2. Phone ki **Settings → Apps → Termux → Battery → Unrestricted** set karein.
3. Ab **ULTRA ASI APK** kholkar **Test & Retry** → **Open Dashboard** dabayein.
