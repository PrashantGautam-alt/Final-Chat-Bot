"""
Several people at once, WITHOUT humans: N fake browsers talk to the real server (/ws_live) at the same time, each
streaming fictional Bengali answers (Microsoft edge-tts voices, made on Linux) at real speed, exactly like the page.
Measures per person: could they start, wait after each answer (end of speech -> first reply audio), errors / busy
messages, whether the conversation ended cleanly and whether its recordings were saved.  FICTIONAL content only.

  cd ~/Navneet/chatbot_store
  field_tools/.venv/bin/python field_tools/load_test.py --url ws://127.0.0.1:7870 --users 3 --answers 4
  field_tools/.venv/bin/python field_tools/load_test.py --url wss://<name>.trycloudflare.com --users 3
"""
import argparse, asyncio, hashlib, json, random, statistics, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from interview.handsfree_test import FakePage, room          # the same fake page as the repo's own hands-free test
from websockets.asyncio.client import connect
import edge_tts

SESSIONS = ROOT / "interview" / "out" / "sessions"
CACHE = Path(__file__).resolve().parent / "tts_cache"
VOICES = ["bn-IN-TanishaaNeural", "bn-IN-BashkarNeural"]   # bn-BD voices kept failing on the edge-tts service (4 Dec)
ANSWERS = [  # fictional everyday answers
    "আজ সকালে আমি বাজারে গিয়েছিলাম, অনেক ভিড় ছিল, তবে টাটকা মাছ পেয়েছি।",
    "আমার সবচেয়ে প্রিয় খাবার হলো খিচুড়ি আর ডিম ভাজা, বৃষ্টির দিনে খেতে খুব ভালো লাগে।",
    "ছোটবেলায় আমরা মাঠে ফুটবল খেলতাম, সন্ধ্যা হলে মা ডেকে বাড়ি নিয়ে যেত।",
    "ছুটির দিনে আমি বন্ধুদের সঙ্গে সিনেমা দেখতে যাই, তারপর চা খেয়ে গল্প করি।",
    "আমাদের পাড়ায় একটা বড় পুকুর আছে, বিকেলে সেখানে অনেকে হাঁটতে আসে।",
    "গত মাসে আমরা পরিবার নিয়ে দার্জিলিং বেড়াতে গিয়েছিলাম, খুব ঠান্ডা ছিল।",
]
GOODBYE = "আচ্ছা, আজ এখানেই থাক, অনেক ধন্যবাদ, পরে কথা হবে।"


async def tts(text, voice):
    """edge-tts mp3 -> 16 kHz mono PCM (cached on disk: the same line is made once)."""
    CACHE.mkdir(exist_ok=True)
    f = CACHE / f"{hashlib.sha1(text.encode()).hexdigest()[:12]}_{voice}.pcm"
    if f.exists():
        return f.read_bytes()
    with tempfile.TemporaryDirectory() as d:
        mp3 = Path(d) / "a.mp3"
        await edge_tts.Communicate(text, voice).save(str(mp3))
        pcm = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(mp3), "-f", "s16le", "-ar", "16000",
                              "-ac", "1", "-"], capture_output=True, check=True).stdout
    f.write_bytes(pcm)
    return pcm


async def person(i, url, clips, bye, delay):
    await asyncio.sleep(delay)
    row = {"user": i, "waits": [], "errors": [], "busy": False}
    t_open = time.perf_counter()
    try:
        async with connect(f"{url}/ws_live", max_size=None, open_timeout=30) as ws:
            p = FakePage(ws)
            rd = asyncio.create_task(p.reader())
            await ws.send(json.dumps({"type": "start"}))
            mic = asyncio.create_task(p.mic())
            t = time.perf_counter()
            while time.perf_counter() - t < 40:                    # wait for 'started' or an error
                if any(m["type"] in ("started", "error") for m in p.msgs):
                    break
                await asyncio.sleep(0.1)
            first = next((m for m in p.msgs if m["type"] in ("started", "error")), None)
            if not first or first["type"] == "error":
                row["errors"].append(first.get("error") if first else "no answer to Start within 40 s")
                row["busy"] = bool(first and "busy" in (first.get("error") or ""))
                mic.cancel(); rd.cancel()
                return row
            row["start_s"] = round(time.perf_counter() - t_open, 2)
            row["session_id"] = first.get("session_id")
            await p.wait_reply_done(-1)                            # greeting
            for pcm in clips + [bye]:
                if p.ended.is_set():
                    break
                end = await p.say(pcm)
                await p.wait_reply_done(end, max_s=40)
                first_audio = next((ta for ta, _ in p.first_audio if ta > end), None)
                row["waits"].append(round(first_audio - end, 2) if first_audio else None)
                await asyncio.sleep(random.uniform(0.5, 1.5))      # a person takes a moment before answering
            if not p.ended.is_set():
                await ws.send(json.dumps({"type": "end"}))
            try:
                await asyncio.wait_for(p.ended.wait(), 30)
            except asyncio.TimeoutError:
                row["errors"].append("no 'ended' within 30 s")
            ended = next((m for m in p.msgs if m["type"] == "ended"), None)
            row["stop_reason"] = ended and ended.get("stop_reason")
            row["turns"] = ended and ended["summary"].get("turns")
            row["errors"] += [m.get("error") for m in p.msgs if m["type"] == "error"]
            row["notices"] = [m.get("text") or m.get("state") for m in p.msgs if m["type"] == "notice"]
            mic.cancel(); rd.cancel()
    except Exception as e:
        row["errors"].append(f"{type(e).__name__}: {str(e)[:160]}")
    row["total_s"] = round(time.perf_counter() - t_open, 1)
    await asyncio.sleep(3)                                         # the server saves the recording after 'ended'
    d = SESSIONS / (row.get("session_id") or "-")
    row["saved"] = sorted(f.name for f in d.iterdir()) if d.is_dir() else []
    return row


async def main(a):
    random.seed(a.seed)
    print(f"making {a.answers} fictional answers x {len(VOICES)} voices ...", flush=True)
    voices = {v: [await tts(t, v) for t in ANSWERS[:a.answers]] + [await tts(GOODBYE, v)] for v in VOICES}
    jobs = []
    for i in range(a.users):
        v = VOICES[i % len(VOICES)]
        clips = [c + room(0.3) for c in voices[v][:-1]]
        random.shuffle(clips)
        jobs.append(person(i + 1, a.url.rstrip("/"), clips, voices[v][-1], i * a.stagger))
    t0 = time.perf_counter()
    rows = await asyncio.gather(*jobs)
    waits = [w for r in rows for w in r["waits"] if w is not None]
    out = {"url": a.url, "users": a.users, "answers": a.answers, "stagger_s": a.stagger, "rows": rows,
           "wall_s": round(time.perf_counter() - t0, 1),
           "waits": {"n": len(waits), "missing": sum(w is None for r in rows for w in r["waits"]),
                     "median": statistics.median(waits) if waits else None,
                     "p90": sorted(waits)[int(0.9 * (len(waits) - 1))] if waits else None,
                     "max": max(waits) if waits else None},
           "started": sum(1 for r in rows if r.get("session_id")), "busy": sum(r["busy"] for r in rows),
           "saved_ok": sum(1 for r in rows if "person_16k.wav" in r.get("saved", []))}
    for r in rows:
        print(json.dumps(r, ensure_ascii=False), flush=True)
    print("SUMMARY", json.dumps({k: v for k, v in out.items() if k != "rows"}, ensure_ascii=False), flush=True)
    res = Path(__file__).resolve().parent / "results"
    res.mkdir(exist_ok=True)
    f = res / f"load_{a.users}u_{time.strftime('%Y%m%d_%H%M%S')}.json"
    f.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("saved", f)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://127.0.0.1:7870")
    ap.add_argument("--users", type=int, default=3)
    ap.add_argument("--answers", type=int, default=4)
    ap.add_argument("--stagger", type=float, default=2.0, help="seconds between people starting")
    ap.add_argument("--seed", type=int, default=7)
    asyncio.run(main(ap.parse_args()))
