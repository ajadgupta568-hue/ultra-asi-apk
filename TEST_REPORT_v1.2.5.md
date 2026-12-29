# ULTRA ASI v1.2.5 — Test Report

- `python3 -m compileall -q main.py ultra_asi ULTRA_ASI tests backend/main-j2rfaj.py` → **PASS**
- `bash -n scripts/*.sh` → **PASS**
- OpenAPI route verification (`main:app`, 54 paths) → **PASS**
- Automated regression test suite (`tests/test_ultra_asi.py`, 5/5) → **PASS**
- APK build & signature verification (`ultra-asi-v1.2.5.apk`, `versionCode=9`, `versionName=1.2.5`, `targetSdkVersion=36`) → **PASS**
- **NOT TESTED:** Physical Android device install / runtime mic-camera prompts (`adb` unavailable in remote VM) and live Gemini/OpenAI inference (`GEMINI_API_KEY`/`OPENAI_API_KEY` unset in shell).
