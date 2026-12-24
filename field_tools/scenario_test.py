"""
Field-problem scenarios (7 Dec feedback), played against a running server over /ws_live exactly like the page.
FICTIONAL speech (edge-tts voices).  Each scenario prints PASS/FAIL with the reason; results -> field_tools/results/.

  field_tools/.venv/bin/python field_tools/scenario_test.py --url ws://127.0.0.1:7871 --out <server>/interview/out
  ... --only false_goodbye,hindi
Scenarios:
  false_goodbye   "হয়ে গেছে" (it's done) must NOT end the conversation; a clear goodbye then must end it
  goaway          Gemini's go_away mid-conversation (test hook, server needs CHATBOT_TEST_HOOKS=1): it must go on
  noisy_reply_now the person talks in a crowd (babble never stops): the "Reply now" button must get a reply
  noisy_auto      the same without the button: the long-turn guard must get a reply (server CHATBOT_LONG_TURN_S)
  abandon         the person talks, then the page closes mid-sentence: their voice must still be saved
  hindi           a Hindi conversation: Hindi replies only, saved in sessions_hindi/
  flat_answers    flat / "don't know" answers (like the trekking chat): no quiz, no repeated "special memory"
"""
import argparse, asyncio, json, random, re, struct, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import load_test as L                                   # tts() (cached edge-tts), room()
from interview.handsfree_test import FakePage
from websockets.asyncio.client import connect

BN = ["bn-IN-TanishaaNeural", "bn-IN-BashkarNeural"]
HI = ["hi-IN-SwaraNeural", "hi-IN-MadhurNeural"]
BABBLE_LINES = L.ANSWERS                                # other people talking in the background


async def speech(text, voice, tail=0.4):
    return await L.tts(text, voice) + L.room(tail)


async def babble(seconds, voices=BN):
    """Crowd: several voices at once, at a lower level, never silent."""
    n = int(seconds * 16000)
    mix = [0] * n
    for k, line in enumerate(BABBLE_LINES):
        pcm = await L.tts(line, voices[k % len(voices)])
        smp = struct.unpack(f"<{len(pcm) // 2}h", pcm)
        off = int(k * 0.9 * 16000) % max(1, n // 3)
        i = off
        while i < n:
            for j, v in enumerate(smp):
                if i + j >= n:
                    break
                mix[i + j] += v * 0.33
            i += len(smp) + 800
    return struct.pack(f"<{n}h", *(max(-32767, min(32767, int(v))) for v in mix))


def overlay(a, b):
    """a (speech) over b (crowd); result as long as b."""
    sa = struct.unpack(f"<{len(a) // 2}h", a)
    sb = list(struct.unpack(f"<{len(b) // 2}h", b))
    for i, v in enumerate(sa[:len(sb)]):
        sb[i] = max(-32767, min(32767, sb[i] + v))
    return struct.pack(f"<{len(sb)}h", *sb)


class Run:
    def __init__(self, url, lang="bn"):
        self.url, self.lang = url, lang

    async def __aenter__(self):
        self.cm = connect(f"{self.url}/ws_live", max_size=None, open_timeout=30)
        self.ws = await self.cm.__aenter__()
        self.p = FakePage(self.ws)
        self.rd = asyncio.create_task(self.p.reader())
        await self.ws.send(json.dumps({"type": "start", "lang": self.lang}))
        self.mic = asyncio.create_task(self.p.mic())
        t = time.perf_counter()
        while time.perf_counter() - t < 40 and not any(m["type"] in ("started", "error") for m in self.p.msgs):
            await asyncio.sleep(0.1)
        st = next((m for m in self.p.msgs if m["type"] in ("started", "error")), {})
        self.sid = st.get("session_id")
        await self.p.wait_reply_done(-1)
        return self

    async def __aexit__(self, *e):
        for t in (self.mic, self.rd):
            t.cancel()
        try:
            await self.cm.__aexit__(None, None, None)
        except Exception:
            pass

    async def answer(self, pcm, max_s=40):
        """Say it, wait for the bot's reply to finish; returns (felt wait or None, bot line text)."""
        n0 = len(self.p.msgs)
        end = await self.p.say(pcm)
        await self.p.wait_reply_done(end, max_s=max_s)
        await asyncio.sleep(2.5)
        first = next((ta for ta, _ in self.p.first_audio if ta > end), None)
        return (round(first - end, 2) if first else None), self.bot_lines(n0)

    def bot_lines(self, n0=0):
        out = []
        for m in self.p.msgs[n0:]:
            if m["type"] == "turn" and m.get("said"):
                out.append(m["said"])
            elif m["type"] == "bot_line" and m.get("said") and m.get("label") != "greeting":
                out.append(m["said"])
        return out

    async def end_and_save(self, max_s=40):
        if not self.p.ended.is_set():
            await self.ws.send(json.dumps({"type": "end"}))
        try:
            await asyncio.wait_for(self.p.ended.wait(), max_s)
        except asyncio.TimeoutError:
            return None
        return next((m for m in self.p.msgs if m["type"] == "ended"), None)

    def ended_msg(self):
        return next((m for m in self.p.msgs if m["type"] == "ended"), None)


def server_log(out, sid):
    """The server's event log of one conversation (to see what the code decided)."""
    fs = sorted(Path(out).glob(f"*_{sid}.jsonl")) if sid else []
    return fs[-1].read_text(encoding="utf-8") if fs else ""


def session_json(out, sid, lang="bn"):
    f = Path(out) / ("sessions_hindi" if lang == "hi" else "sessions") / (sid or "-") / "session.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


# ------------------------------------------------------------------------------------------------ scenarios
async def false_goodbye(a):
    v = BN[0]
    async with Run(a.url) as r:
        w1, b1 = await r.answer(await speech("আজ সকালে আমি বাজারে গিয়ে টাটকা সবজি আর মাছ কিনেছি।", v))
        w2, b2 = await r.answer(await speech("হয়ে গেছে।", v))
        w2b, b2b = await r.answer(await speech("আচ্ছা, অনেক কথা হলো, ঠিক আছে।", v))
        ended_early = r.p.ended.is_set()
        asked = any("?" in x for x in b2 + b2b)
        w3, b3 = await r.answer(await speech("না না, আরেকটু গল্প করি। আমাদের পাড়ায় একটা বড় পুকুর আছে।", v))
        still = not r.p.ended.is_set()
        w4, b4 = await r.answer(await speech("আচ্ছা, এখন রাখছি, পরে কথা হবে।", v))
        try:
            await asyncio.wait_for(r.p.ended.wait(), 25)
        except asyncio.TimeoutError:
            pass
        e = r.ended_msg()
        sid = r.sid
    log = server_log(a.out, sid)
    confirm_asked = "asked whether to end" in log
    ok = (not ended_early) and asked and still and e is not None and (e.get("saved") or {}).get("ok")
    return ok, {"after_hoye_geche": b2, "after_onek_kotha": b2b, "confirm_question_asked": confirm_asked,
                "ended_early": ended_early, "after_continue": b3, "goodbye_reply": b4,
                "ended": bool(e), "stop_reason": e and e.get("stop_reason"), "saved": e and e.get("saved")}


async def goaway(a):
    v = BN[1]
    async with Run(a.url) as r:
        lines = []
        _, b = await r.answer(await speech(L.ANSWERS[0], v)); lines += b
        await r.ws.send(json.dumps({"type": "test_goaway"}))
        for t in L.ANSWERS[1:4]:
            _, b = await r.answer(await speech(t, v)); lines += b
        errs = [m.get("error") for m in r.p.msgs if m["type"] == "error"]
        notices = [m.get("state") for m in r.p.msgs if m["type"] == "notice"]
        e = await r.end_and_save()
        sid = r.sid
    await asyncio.sleep(1)
    turns = len((session_json(a.out, sid) or {}).get("turns") or [])
    ok = not errs and "restored" in notices and turns >= 4 and e and e["saved"]["ok"]
    return ok, {"errors": errs, "notices": notices, "turns": turns, "saved": e and e.get("saved"), "bot": lines[-2:]}


async def _noisy(a, press_after):
    v = BN[0]
    crowd = await babble(45)
    talk = overlay(await speech("আমি রোজ সকালে বাসে করে কাজে যাই, রাস্তায় খুব ভিড় থাকে, তারপর অফিসে গিয়ে চা খাই।", v, tail=0), crowd)
    async with Run(a.url) as r:
        t0 = r.p.now()
        task = asyncio.create_task(r.p.say(talk))
        pressed_at = None
        if press_after is not None:
            await asyncio.sleep(press_after)
            pressed_at = r.p.now()
            await r.ws.send(json.dumps({"type": "reply_now"}))
        t = time.perf_counter()
        while time.perf_counter() - t < 60 and not any(ta > t0 + 1 for ta, _ in r.p.first_audio):
            await asyncio.sleep(0.2)
        first = next((ta for ta, _ in r.p.first_audio if ta > t0 + 1), None)
        task.cancel()
        rn = [m for m in r.p.msgs if m["type"] == "reply_now"]
        e = await r.end_and_save()
    return first, t0, pressed_at, rn, e


async def noisy_reply_now(a):
    first, t0, pressed, rn, e = await _noisy(a, press_after=12)
    ok = (first is not None and pressed is not None and first - pressed < 12
          and bool(e and (e.get("saved") or {}).get("ok")))      # the person's words must be on the server
    return ok, {"reply_after_press_s": round(first - pressed, 1) if first and pressed else None,
                "server_said": rn, "saved": e and e.get("saved")}


async def noisy_auto(a):
    first, t0, _, _, e = await _noisy(a, press_after=None)
    ok = first is not None and bool(e and (e.get("saved") or {}).get("ok"))
    return ok, {"first_reply_after_start_s": round(first - t0, 1) if first else None, "saved": e and e.get("saved")}


async def abandon(a):
    v = BN[1]
    async with Run(a.url) as r:
        await r.answer(await speech(L.ANSWERS[2], v))
        crowd = await babble(14)
        talk = overlay(await speech(L.ANSWERS[3], v, tail=0), crowd)
        task = asyncio.create_task(r.p.say(talk))
        await asyncio.sleep(10)                           # mid-sentence: the page disappears
        sid = r.sid
        task.cancel()
    await asyncio.sleep(6)
    sj = session_json(a.out, sid)
    turns = (sj or {}).get("turns") or []
    last = turns[-1] if turns else {}
    ok = bool(sj) and "person" in sj.get("files", {}) and last.get("note") == "said at the end: no reply"
    return ok, {"session_id": sid, "files": sj and sj.get("files"), "turns_saved": len(turns),
                "last_turn": {k: last.get(k) for k in ("turn", "person_seconds", "note")},
                "real_speech_seconds": sj and sj.get("real_speech_seconds")}


HI_ANSWERS = ["आज सुबह मैं बाज़ार गई थी, वहाँ बहुत भीड़ थी, लेकिन ताज़ी सब्ज़ियाँ मिल गईं।",
              "मुझे बारिश के मौसम में गरम-गरम पकौड़े और चाय बहुत पसंद है।",
              "बचपन में हम गाँव में आम के पेड़ों के नीचे खेलते थे, बहुत मज़ा आता था।"]


async def hindi(a):
    v = HI[0]
    lines = []
    async with Run(a.url, lang="hi") as r:
        greet = next((m.get("said") for m in r.p.msgs if m["type"] == "started"), "")
        for t in HI_ANSWERS:
            _, b = await r.answer(await speech(t, v)); lines += b
        _, b = await r.answer(await speech("ठीक है, अब मुझे जाना है, फिर बात करेंगे। नमस्ते।", v)); lines += b
        try:
            await asyncio.wait_for(r.p.ended.wait(), 25)
        except asyncio.TimeoutError:
            pass
        e = r.ended_msg() or await r.end_and_save()
        sid = r.sid
    bengali = [x for x in lines if re.search(r"[ঀ-৿]", x)]
    hindi_ok = all(re.search(r"[ऀ-ॿ]", x) for x in lines) and not bengali
    sj = session_json(a.out, sid, "hi")
    ok = hindi_ok and bool(sj) and "person" in sj.get("files", {}) and e and e["saved"].get("language") == "hi"
    return ok, {"greeting": greet[:80], "bot": lines, "bengali_in_replies": bengali,
                "saved_in": e and e["saved"].get("folder"), "stop_reason": e and e.get("stop_reason")}


FLAT = ["আমার পাহাড়ে বেড়াতে খুব ভালো লাগে।", "জানি না, যেকোনো পাহাড়ই ভালো লাগে।",
        "এখনো কোনোদিন পাহাড়ে যাইনি।", "পাহাড়ে একটা বাড়ি বানাতে ইচ্ছে করে।", "নরমাল।", "জানি না।",
        "আর কী বলব?", "হ্যাঁ, ঠিক আছে।"]


async def flat_answers(a):
    v = BN[0]
    bot = []
    async with Run(a.url) as r:
        for t in FLAT:
            if r.p.ended.is_set():
                break
            _, b = await r.answer(await speech(t, v)); bot += b
        e = await r.end_and_save()
    bot = [x for x in bot if len(re.findall(r"[A-Za-z]{2,}", x)) < 3]   # stopped by the language guard: never played
    qs = [q.strip() for x in bot for q in re.findall(r"[^।.!?]*\?", x)]
    special = [q for q in qs if "বিশেষ" in q]
    quiz = [q for q in qs if re.search(r"কোনটা|কোনটি|কোন পাহাড়|কেমন বাড়ি|কাঠ|পাথর|বৈশিষ্ট্য", q)]
    repeats = [(x, y) for i, x in enumerate(qs) for y in qs[i + 1:]
               if len(set(x.split()) & set(y.split())) >= max(3, 0.6 * min(len(x.split()), len(y.split())))]
    ok = len(special) <= 1 and len(quiz) <= 1 and not repeats and not (e or {}).get("stop_reason", "").startswith("person wanted")
    return ok, {"bot": bot, "questions": len(qs), "special_q": special, "quiz_like": quiz, "repeated_pairs": repeats,
                "stop_reason": e and e.get("stop_reason")}


SCENARIOS = {f.__name__: f for f in (false_goodbye, goaway, noisy_reply_now, noisy_auto, abandon, hindi, flat_answers)}


async def main(a):
    random.seed(3)
    names = a.only.split(",") if a.only else list(SCENARIOS)
    res = {}
    for n in names:
        t = time.perf_counter()
        try:
            ok, info = await SCENARIOS[n](a)
        except Exception as e:
            ok, info = False, {"crash": f"{type(e).__name__}: {str(e)[:300]}"}
        res[n] = {"pass": bool(ok), "seconds": round(time.perf_counter() - t), **info}
        print(("PASS " if ok else "FAIL ") + n, json.dumps(info, ensure_ascii=False)[:1500], flush=True)
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    f = out / f"scenarios_{time.strftime('%Y%m%d_%H%M%S')}.json"
    f.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(f"{sum(r['pass'] for r in res.values())}/{len(res)} passed; saved {f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://127.0.0.1:7871")
    ap.add_argument("--out", default=str(HERE.parent / "interview" / "out"), help="the server's interview/out folder")
    ap.add_argument("--only", default="")
    asyncio.run(main(ap.parse_args()))
