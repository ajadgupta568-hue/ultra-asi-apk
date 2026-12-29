# ULTRA ASI v1.2.3 — Install Guide (Hinglish)

## Android APK Install
1. Download: `https://github.com/ajadgupta568-hue/ultra-asi-apk/raw/ultra-asi-v1.2.3/ultra-asi-v1.2.3.apk`
2. SHA-256 verify karein: `520842394f0719588cd3de6a6d6617fec7ea49059b15eba022aa83a9f6b5cfd4`
3. Phone mein APK open karke install karein (`Install unknown apps` allow karein agar prompt aaye).
4. Compatible with Android 7.0+ se **Android 16 (API 36)** tak.

## Local Backend (Optional)
```bash
git clone -b ultra-asi-v1.2.3 https://github.com/ajadgupta568-hue/ultra-asi-apk.git
cd ultra-asi-apk
pip install -r requirements.txt
export ADMIN_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
bash scripts/start_android_backend.sh
```
