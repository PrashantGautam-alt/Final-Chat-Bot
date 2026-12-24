"""
17 Dec: "Continue this recording" (the conversation ended early, or the line dropped: go on in the SAME recording).
Played against a running server over /ws_live like the page (FICTIONAL speech, edge-tts).

  field_tools/.venv/bin/python field_tools/continue_test.py --url ws://127.0.0.1:7871 --out <server>/interview/out
Scenarios:
  after_end   2 answers, End & save; Continue: same id, no greeting, a "let's start again" + question; 2 more
              answers, End & save.  person_16k.wav must START with exactly the earlier audio and hold the new
              answers too; session.json keeps every turn (numbers go on), earlier_parts / continued_times set.
  after_drop  1 answer, then the line just closes (no End); Continue at once: the server closes + saves the old
              conversation first, then goes on in the same recording.
  bad_id      an unknown id is refused with a clear message.
"""
import argparse, asyncio, json, sys, time, wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from scenario_test import Run, speech, BN   # noqa: E402

V = BN[0]
GREETING_WORDS = ("নমস্কার", "পাঁচ মিনিট")


class RunC(Run):
    """Run, but the start message may continue a recording."""
    def __init__(self, url, lang="bn", cont=None):
        super().__init__(url, lang)
        self.cont = cont

    async def __aenter__(self):
        if not self.cont:
            return await super().__aenter__()
        from scenario_test import connect, FakePage
        self.cm = connect(f"{self.url}/ws_live", max_size=None, open_timeout=30)
        self.ws = await self.cm.__aenter__()
        self.p = FakePage(self.ws)
        self.rd = asyncio.create_task(self.p.reader())
        await self.ws.send(json.dumps({"type": "start", "lang": self.lang, "continue": self.cont}))
        self.mic = asyncio.create_task(self.p.mic())
        t = time.perf_counter()
        while time.perf_counter() - t < 70 and not any(m["type"] in ("started", "error") for m in self.p.msgs):
            await asyncio.sleep(0.1)
        self.start_msg = next((m for m in self.p.msgs if m["type"] in ("started", "error")), {})
        self.sid = self.start_msg.get("session_id")
        if self.start_msg.get("type") == "started":
            await self.p.wait_reply_done(-1, max_s=30)
            await asyncio.sleep(2.0)
        return self


def folder(a, sid, lang="bn"):
    return Path(a.out) / ("sessions_hindi" if lang == "hi" else "sessions") / sid


def wav(f):
    with wave.open(str(f)) as w:
        return w.readframes(w.getnframes())


async def after_end(a):
    out = {"checks": {}}
    async with RunC(a.url) as r:
        sid = out["session_id"] = r.sid
        await r.answer(await speech("আমি একটা ছোট মুদির দোকান চালাই, সকাল সাতটায় দোকান খুলি।", V))
        await r.answer(await speech("দুপুরে একটু বিশ্রাম নিই, তারপর বিকেলে আবার অনেক খদ্দের আসে।", V))
        out["saved1"] = await r.end_and_save()
    d = folder(a, sid)
    j1 = json.loads((d / "session.json").read_text())
    pcm1 = wav(d / "person_16k.wav")
    out["part1"] = {"turns": [t["turn"] for t in j1["turns"]], "speech_s": j1["real_speech_seconds"],
                    "wav_s": round(len(pcm1) / 32000, 2)}
    async with RunC(a.url, cont=sid) as r:
        st = r.start_msg
        out["start"] = {k: st.get(k) for k in ("type", "session_id", "continued", "topic", "said", "error")}
        out["first_lines"] = r.bot_lines(0)
        w1, b1 = await r.answer(await speech("আমাদের এলাকায় একটা বড় মাঠ আছে, বিকেলে ছেলেরা সেখানে ক্রিকেট খেলে।", V))
        w2, b2 = await r.answer(await speech("ছুটির দিনে আমরা সবাই মিলে মাঠের ধারে বসে গল্প করি, খুব ভালো লাগে।", V))
        out["replies"] = [b1, b2]
        out["saved2"] = await r.end_and_save()
    j2 = json.loads((d / "session.json").read_text())
    pcm2 = wav(d / "person_16k.wav")
    turns2 = [t["turn"] for t in j2["turns"]]
    out["part2"] = {"turns": turns2, "speech_s": j2["real_speech_seconds"], "wav_s": round(len(pcm2) / 32000, 2),
                    "continued_times": j2.get("continued_times"), "earlier_parts": len(j2.get("earlier_parts") or [])}
    first = " ".join(out["first_lines"])
    c = out["checks"]
    c["continue accepted, same recording id"] = st.get("type") == "started" and st.get("session_id") == sid and st.get("continued")
    c["no new greeting"] = bool(first) and not any(w in first for w in GREETING_WORDS)
    c["starts with a question"] = "?" in first or "？" in first
    # the test's pairing can miss a reply: count the replies in the server's log of this conversation
    from scenario_test import server_log
    said_new = [json.loads(x)["data"].get("said") for x in server_log(a.out, sid).splitlines()
                if x.strip() and json.loads(x)["kind"] == "turn" and (json.loads(x)["data"].get("n") or 0) > max(out["part1"]["turns"])]
    out["server_replies_after_continue"] = said_new
    c["bot replies after continuing"] = sum(1 for x in said_new if x) >= 2
    c["earlier audio kept exactly (file starts with it)"] = pcm2[:len(pcm1)] == pcm1
    c["new answers added (+>=6 s)"] = j2["real_speech_seconds"] >= j1["real_speech_seconds"] + 6
    c["all earlier turns kept, numbers go on"] = (set(out["part1"]["turns"]) <= set(turns2)
                                                 and max(turns2) > max(out["part1"]["turns"]))
    c["session.json says continued"] = j2.get("continued_times") == 1 and len(j2.get("earlier_parts") or []) == 1
    return out


async def after_drop(a):
    out = {"checks": {}}
    r = RunC(a.url)
    await r.__aenter__()
    sid = out["session_id"] = r.sid
    await r.answer(await speech("আমি রোজ সকালে ট্রেনে করে কাজে যাই, ট্রেনে খুব ভিড় থাকে।", V))
    await r.__aexit__(None, None, None)                    # the line drops: no End pressed
    async with RunC(a.url, cont=sid) as r2:                # Continue at once
        st = r2.start_msg
        out["start"] = {k: st.get(k) for k in ("type", "session_id", "continued", "error")}
        out["first_lines"] = r2.bot_lines(0)
        w, b = await r2.answer(await speech("ট্রেনে আমি সাধারণত গান শুনি বা জানালা দিয়ে বাইরে তাকিয়ে থাকি।", V))
        out["reply"] = b
        out["saved"] = await r2.end_and_save()
    j = json.loads((folder(a, sid) / "session.json").read_text())
    out["turns"] = [(t["turn"], t.get("person_seconds")) for t in j["turns"]]
    c = out["checks"]
    c["continue accepted after a drop"] = st.get("type") == "started" and st.get("session_id") == sid
    c["answer before the drop kept"] = any((t.get("person_seconds") or 0) > 2 and t["turn"] == 1 for t in j["turns"])
    c["answer after continuing saved"] = sum(1 for t in j["turns"] if (t.get("person_seconds") or 0) > 2) >= 2
    from scenario_test import server_log
    log = [json.loads(x) for x in server_log(a.out, sid).splitlines() if x.strip()]
    out["opening"] = out.get("first_lines")
    flags = [x["data"] for x in log if x["kind"] == "flag"]
    out["server_said"] = [x["data"].get("said") for x in log if x["kind"] == "turn"]
    c["bot spoke first after continuing (no waiting in silence)"] = bool(flags) and flags[0].get("turn") == 0
    c["bot replied"] = any(x["kind"] == "turn" and x["data"].get("said") and (x["data"].get("n") or 0) >= 2 for x in log)
    return out


async def bad_id(a):
    out = {"checks": {}}
    async with RunC(a.url, cont="0123456789ab") as r:
        out["start"] = r.start_msg
    out["checks"]["unknown id refused clearly"] = (r.start_msg.get("type") == "error" and r.start_msg.get("continue_failed")
                                                    and "cannot be continued" in r.start_msg.get("error", ""))
    return out


SCEN = {"after_end": after_end, "after_drop": after_drop, "bad_id": bad_id}


async def main(a):
    names = a.only.split(",") if a.only else list(SCEN)
    res, ok = {}, True
    for n in names:
        print("==", n, flush=True)
        try:
            r = await SCEN[n](a)
        except Exception as e:
            r = {"checks": {"ran without crash": False}, "error": f"{type(e).__name__}: {e}"}
        res[n] = r
        for k, v in r["checks"].items():
            print(f"   {'PASS' if v else 'FAIL'}  {k}", flush=True)
            ok = ok and bool(v)
        print("  ", json.dumps({k: v for k, v in r.items() if k != "checks"}, ensure_ascii=False)[:1500], flush=True)
    f = HERE / "results" / f"continue_test_{time.strftime('%Y%m%d_%H%M%S')}.json"
    f.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print("TOTAL", "PASS" if ok else "FAIL", "->", f)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://127.0.0.1:7871")
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="")
    asyncio.run(main(ap.parse_args()))
