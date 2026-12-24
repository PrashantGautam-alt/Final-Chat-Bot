#!/usr/bin/env bash
# Phone test: N emulated Android phones talk to the chatbot at the same time through the real page.
#   ./run.sh 4                          -> 4 phones on the CURRENT public link (read from ../logs/tunnel-status.txt)
#   phones alternate Bengali / Hindi (LANGS=bn,hi); each presses "End & save" and must see "Saved on the server"
#   ./run.sh 2 http://127.0.0.1:7870    -> 2 phones on this server directly
# Uses real Gemini calls (counts against the API quota) and leaves FICTIONAL test recordings in
# interview/out/sessions (their ids are listed in results/<time>/result.json).
set -euo pipefail
cd "$(dirname "$0")"
N="${1:-4}"
URL="${2:-$(sed -n 's/^current_url: *//p' ../logs/tunnel-status.txt)}"
export PATH="/home/llm/opt/node-v22.14.0-linux-x64/bin:/home/llm/whisper-project/bin:$PATH"
export LD_LIBRARY_PATH="$PWD/alsa-stub${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"   # Chromium needs libasound; this box has none
../.venv/bin/python make_phone_audio.py "$N" "${LANGS:-bn,hi}" >/dev/null       # fake microphones (cached voices)
node phones.mjs "$N" "$URL"
