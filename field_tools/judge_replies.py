"""
Judge every bot reply of a reply_quality_test.py result file: does it keep the person talking?
  open    = ends by inviting a longer answer (how / why / what happened / tell me about / describe ...)
  closed  = its only question can be answered in one word: yes/no, either/or, "which one", "what is your favourite X"
  none    = no question or invitation at all (only a statement, praise or agreement)
  closing = a goodbye or "shall we finish?" (not counted)
One text-model call per conversation (Gemini, key 1 from .env).  Writes <file>.judged.json and prints a table.
  .venv/bin/python field_tools/judge_replies.py field_tools/results/reply_quality_<tag>_<time>.json
"""
import json, os, sys, time
from pathlib import Path

from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parent.parent
for line in (ROOT / ".env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"'))
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash"]

PROMPT = """You review a voice chatbot whose job is to make the PERSON talk a lot (long, natural answers).
For each numbered BOT reply below (with the PERSON line it answered), give a label:
  "open"    = the reply ends by inviting a LONGER answer: a how / why / what happened / tell me about / describe
              question or request (e.g. "কীভাবে বানান, একটু বলুন তো?", "तब क्या हुआ?").
  "closed"  = it has a question, but the question can be fully answered in one or two words: yes/no ("আপনি কি
              ... পছন্দ করেন?", "is it nice?"), either/or ("lunch or dinner?"), "which one / which X?", "what is
              your favourite X?", a tag question ("তাই না?"), or a question that only asks to agree.
  "none"    = no question and no invitation at all: only a statement, praise, agreement or a general remark.
  "closing" = says goodbye, or asks whether to finish the conversation.
Return ONLY JSON: {{"labels": [{{"i": 1, "label": "...", "why": "<5-10 English words>"}}, ...]}} for all {n} replies.

{items}"""


def judge(pairs):
    items, idx = [], []
    for p in pairs:
        for b in p["bot"]:
            idx.append((p["person"], b))
            items.append(f"{len(idx)}. PERSON: {p['person']}\n   BOT: {b}")
    if not idx:
        return []
    prompt = PROMPT.format(n=len(idx), items="\n".join(items))
    for rnd in range(4):
        for m in MODELS:
            try:
                r = client.models.generate_content(model=m, contents=prompt, config=types.GenerateContentConfig(
                    response_mime_type="application/json", temperature=0))
                labels = {x["i"]: x for x in json.loads(r.text)["labels"]}
                return [{"person": p, "bot": b, "label": labels.get(i + 1, {}).get("label", "?"),
                         "why": labels.get(i + 1, {}).get("why", "")} for i, (p, b) in enumerate(idx)]
            except Exception as e:
                print("judge retry", m, type(e).__name__, str(e)[:80], file=sys.stderr)
        time.sleep(5 * (rnd + 1))
    return [{"person": p, "bot": b, "label": "?", "why": "judge failed"} for p, b in idx]


def main(f):
    res = json.loads(Path(f).read_text())
    total = {}
    for name, r in res.items():
        if "pairs" not in r:
            continue
        r["judged"] = judge(r["pairs"])
        c = {}
        for j in r["judged"]:
            c[j["label"]] = c.get(j["label"], 0) + 1
            total[j["label"]] = total.get(j["label"], 0) + 1
        r["label_counts"] = c
        print(f"\n== {name}: {c}")
        for j in r["judged"]:
            print(f"  [{j['label']:7}] P: {j['person'][:60]}\n            B: {j['bot'][:150]}")
    res["_total"] = total
    out = Path(str(f).replace(".json", ".judged.json"))
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    counted = sum(v for k, v in total.items() if k in ("open", "closed", "none"))
    print(f"\nTOTAL {total}  open share {total.get('open', 0)}/{counted}; saved {out}")


if __name__ == "__main__":
    main(sys.argv[1])
