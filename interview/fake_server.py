"""Test helper: the real web app with the fake Gemini and a temporary recordings folder (for ui_test.mjs).
   PORT=7881 [CHATBOT_LOCATION=1 CHATBOT_CUSTOM=1] python -m interview.fake_server      prints OUT=<folder>"""
import json, os, re

import uvicorn

from interview import admin, fixed_questions, storage, web
from interview.fake_gemini import Sandbox


FAILS = {"n": 0}
ASK = int(os.environ.get("TEST_HOW_MANY", "5"))          # the page tests speak at real speed: 5 questions, not 20 (test_fixed.py asks all 20)
_load, _free = fixed_questions.load, storage._free_mb
storage._free_mb = lambda d: float((web.SESSIONS_DIR.parent / "free_mb").read_text()) if (web.SESSIONS_DIR.parent / "free_mb").exists() else _free(d)      # a page test can "fill" the disk
fixed_questions.load = lambda path=None: {**_load(path), "how_many": ASK}


def answer(contents):
    m = re.search(r"QUESTIONS \(JSON list\): (\[.*\])\n", contents) if isinstance(contents, str) else None
    if m:                                                # custom_live.py: translation + easier version; trouble words are kept
        FAILS["n"] += "PREPAREFAIL" in contents
        if "PREPAREFAIL" in contents and FAILS["n"] <= 6:
            return {}
        bn = "spoken Bengali" in contents
        return {"questions": [{"text": f"{'এটা বাংলায় লেখা প্রশ্ন নম্বর' if bn else 'यह हिन्दी में लिखा सवाल नंबर'} {i + 1} {' '.join(re.findall('STALL[A-Z]+', q))}?".replace(" ?", "?"),
                               "easy": f"{'সহজ কথায় প্রশ্ন নম্বর' if bn else 'आसान शब्दों में सवाल नंबर'} {i + 1}?"} for i, q in enumerate(json.loads(m.group(1)))]}
    if isinstance(contents, list):
        return {"text": "I run a tea stall"}
    m = re.search(r"REPLIES TO IT, oldest first \(JSON list\): (\[.*\])\n", contents)
    if not m:
        return {"language": "bn", "kind": "answer", "category": "none", "translations": []}
    last = json.loads(m.group(1))[-1]
    if "VOICE" in contents and len(json.loads(m.group(1))) == 1:       # spoken test: first a follow-up, then the answer
        return {"reply_type": "partial", "answered": False, "missing": "x", "reaction": "Oh nice!", "follow_up": "And when did you start it?"}
    if "VOICE" in contents:
        return {"reply_type": "answer", "answered": True, "answer": last, "quotes": [last], "reaction": "Lovely!"}
    if "partly" in last:
        return {"reply_type": "partial", "answered": False, "missing": "x", "follow_up": "FOLLOW-UP: which part exactly?"}
    if "invent" in last:
        return {"reply_type": "answer", "answered": True, "answer": "An invented answer", "quotes": ["never said"]}
    if "broken" in last:
        return "this is not json"
    return {"reply_type": "answer", "answered": True, "answer": last, "quotes": [last]}


with Sandbox() as box:
    box.world.answer = answer
    if admin.enabled():                                  # a temporary account in the temporary folder, only for ui_test.mjs
        admin.set_account("test-admin", "only-for-tests-42")
    print(f"OUT={box.out}", flush=True)
    uvicorn.run(web.app, host="127.0.0.1", port=int(os.environ["PORT"]), log_level="warning")
