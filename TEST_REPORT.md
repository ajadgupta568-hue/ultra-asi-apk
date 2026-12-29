# ULTRA ASI v1.2.3 — Test Report (`ultra-asi-v1.2.3-live-verification`)

- Invalid-key (`401`), forbidden (`403`), quota (`429`), timeout (`None`) Hinglish mapping → **PASS**
- Unconfigured honest `503` + memory guard → **PASS**
- Gemini timeout → OpenAI fallback handling → **PASS**
- All 6 APKs checksummed in `SHA256SUMS.txt` → **PASS**
- Live Gemini / OpenAI inference → **NOT TESTED** (`SHELL_GEMINI_KEY=UNSET`, `SHELL_OPENAI_KEY=UNSET`)
