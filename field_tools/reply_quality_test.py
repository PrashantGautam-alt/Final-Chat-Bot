"""
Reply-quality test (10 Dec field feedback): does the bot keep the person talking?
Field problems: replies that are only a statement / praise with no question ("spending time with family is so nice."),
and questions that get a one-word answer (yes/no, either/or, "which vegetable?", "lunch or dinner?").

FICTIONAL person lines (edge-tts) shaped like the field answers: very short answers, long family stories, "yes, I like
it" agreement, "don't know".  Played against a running server over /ws_live exactly like the phone page.
Then every bot reply is judged by judge_replies.py (open question / closed question / no question).

  field_tools/.venv/bin/python field_tools/reply_quality_test.py --url ws://127.0.0.1:7871 --out <server>/interview/out \
      --tag new [--only bn_family,change_topic]
"""
import argparse, asyncio, json, re, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from scenario_test import Run, speech, session_json, server_log, BN, HI   # noqa: E402

LINES = {
    # the pattern of a 9-minute field chat: short food answers, then long family stories, then agreement
    "bn_family": ("bn", [
        "খাবার নিয়ে কথা বলি।",
        "ভাত ডাল।",
        "দুপুরে।",
        "হ্যাঁ, ভালো লাগে।",
        "সন্ধ্যাবেলা আমরা বাড়ির সবাই একসঙ্গে বসি, চা খাই, বাচ্চারা খেলে, কেউ টিভি দেখে, আর আমরা সারাদিনের গল্প "
        "করি। এই সময়টা আমার সবচেয়ে ভালো লাগে।",
        "আমাদের বাড়িতে বছরে একবার বড় পুজো হয়, অনেক আত্মীয় আসে, সবাই মিলে রান্না করি, অনেক রাত পর্যন্ত গান হয়।",
        "হ্যাঁ, পরিবারের সঙ্গে সময় কাটাতে খুব ভালো লাগে।",
        "ঠিক বলেছেন।",
        "আমরা খুব সাধারণ মানুষ, নিজেদের মতো করে থাকি, কারো সঙ্গে ঝগড়া করি না।",
        "হ্যাঁ।",
    ]),
    # a factory worker who answers in two or three words
    "bn_short": ("bn", [
        "কাজের ব্যাপারে।",
        "গেঞ্জি চেক করি।",
        "তিন মাস।",
        "মোটামুটি।",
        "ঘুমাই।",
        "ভালোই কাটে।",
        "জানি না।",
        "হ্যাঁ।",
    ]),
    "hi_family": ("hi", [
        "खाने के बारे में बात करते हैं।",
        "दाल चावल।",
        "दोपहर में।",
        "हाँ, अच्छा लगता है।",
        "शाम को हम सब घर वाले साथ बैठते हैं, चाय पीते हैं, बच्चे खेलते हैं, और हम दिन भर की बातें करते हैं।",
        "हाँ, परिवार के साथ समय बिताना बहुत अच्छा लगता है।",
        "ठीक है।",
    ]),
}


async def converse(a, name):
    lang, lines = LINES[name]
    voice = (HI if lang == "hi" else BN)[0]
    pairs = []
    async with Run(a.url, lang) as r:
        for line in lines:
            if r.p.ended.is_set():
                break
            wait, bot = await r.answer(await speech(line, voice), max_s=45)
            pairs.append({"person": line, "bot": bot, "wait_s": wait})
        e = await r.end_and_save()
        sid = r.sid
    return {"lang": lang, "pairs": pairs, "session_id": sid, "stop_reason": e and e.get("stop_reason")}


async def change_topic(a):
    """The new 'Change topic' button: once while the bot is quiet, once while it is speaking.  The bot must move to
    a different subject at once, and the picked topics must be written into session.json."""
    voice = BN[0]
    out = {"lang": "bn", "pairs": [], "presses": []}
    async with Run(a.url, "bn") as r:
        out["session_id"] = r.sid
        for line in ["খেলাধুলা নিয়ে কথা বলি।", "জানি না, আর কিছু মনে পড়ছে না।"]:
            w, bot = await r.answer(await speech(line, voice), max_s=45)
            out["pairs"].append({"person": line, "bot": bot, "wait_s": w})
        # press 1: bot is quiet (the person has nothing more to say)
        n0 = len(r.p.msgs)
        await r.ws.send(json.dumps({"type": "change_topic"}))
        await r.p.wait_reply_done(r.p.now(), max_s=40)
        await asyncio.sleep(2.5)
        ack = next((m for m in r.p.msgs[n0:] if m["type"] == "topic_changed"), None)
        out["presses"].append({"while": "quiet", "ack": ack, "bot": r.bot_lines(n0)})
        out["pairs"].append({"person": "[pressed Change topic]", "bot": r.bot_lines(n0), "wait_s": None})
        w, bot = await r.answer(await speech("আমি এই ব্যাপারে খুব একটা জানি না, তবে শুনেছি।", voice), max_s=45)
        out["pairs"].append({"person": "আমি এই ব্যাপারে খুব একটা জানি না, তবে শুনেছি।", "bot": bot, "wait_s": w})
        # press 2: while the bot is speaking (the page stops playback first, like Interrupt)
        n0 = len(r.p.msgs)
        end = await r.p.say(await speech("আমার বাড়ি গ্রামে, সেখানে একটা বড় পুকুর আছে, বিকেলে আমরা সেখানে বসি।", voice))
        t = time.perf_counter()
        while time.perf_counter() - t < 30 and not any(ta > end for ta, _ in r.p.first_audio):
            await asyncio.sleep(0.1)
        await asyncio.sleep(1.0)
        playing = r.p.bot_playing()
        cur = max((tid for _, tid in r.p.first_audio), default=None)
        if playing and cur is not None:                  # what the page does: stop playback, tell the server
            r.p.cut.add(cur)
            r.p.play_until = r.p.now()
            await r.ws.send(json.dumps({"type": "barge", "turn": cur, "played_ms": 1000}))
        n1 = len(r.p.msgs)
        await r.ws.send(json.dumps({"type": "change_topic"}))
        await r.p.wait_reply_done(r.p.now(), max_s=40)
        await asyncio.sleep(2.5)
        ack = next((m for m in r.p.msgs[n1:] if m["type"] == "topic_changed"), None)
        out["presses"].append({"while": "speaking" if playing else "quiet (bot had finished)", "ack": ack,
                               "bot": r.bot_lines(n1)})
        out["pairs"].append({"person": "[pressed Change topic while the bot spoke]", "bot": r.bot_lines(n1), "wait_s": None})
        e = await r.end_and_save()
        out["stop_reason"] = e and e.get("stop_reason")
    sj = session_json(a.out, out["session_id"], "bn") or {}
    out["recorded_topic_changes"] = (sj.get("summary") or {}).get("topic_changes")
    return out


async def voice_target(a):
    """The 5 minutes = the PERSON'S OWN VOICE (10 Dec).  Run against a server started with a short target
    (CHATBOT_TARGET_PERSON_S=45): the 'continue or stop?' question must come only once the person's recorded voice
    passed 45 s, not after 45 s on the clock (the bot's own turns no longer count)."""
    import load_test as L
    voice = BN[1]
    out = {"lang": "bn", "pairs": []}
    async with Run(a.url, "bn") as r:
        out["session_id"] = r.sid
        for line in (L.ANSWERS * 3)[:14]:
            if r.p.ended.is_set():
                break
            w, bot = await r.answer(await speech(line, voice), max_s=45)
            st = next((m.get("stats") for m in reversed(r.p.msgs) if m["type"] == "turn" and m.get("stats")), {}) or {}
            out["pairs"].append({"person": line, "bot": bot, "wait_s": w, "elapsed_s": st.get("elapsed_s"),
                                 "person_speech_s": st.get("person_speech_s"), "phase": st.get("phase")})
            if any("voice done" in str(e) for m in r.p.msgs if m["type"] == "turn" for e in m.get("events", [])):
                w, bot = await r.answer(await speech("হ্যাঁ, আরেকটু কথা বলি।", voice), max_s=45)
                out["pairs"].append({"person": "হ্যাঁ, আরেকটু কথা বলি।", "bot": bot, "wait_s": w})
                break
        e = await r.end_and_save()
    log = [json.loads(x) for x in server_log(a.out, out["session_id"]).splitlines() if x.strip()]
    wrap = next((j for j in log if j["kind"] == "judgement" and any("voice done" in e for e in j["data"]["events"])), None)
    out["wrap_event"] = wrap and wrap["data"]["events"]
    stats_at_wrap = None
    for p in out["pairs"]:
        if p.get("phase") == "wrap_up":
            stats_at_wrap = p
            break
    out["stats_at_wrap"] = stats_at_wrap
    out["stop_reason"] = e and e.get("stop_reason")
    return out


async def main(a):
    names = a.only.split(",") if a.only else list(LINES) + ["change_topic"]
    res = {}
    for n in names:
        t = time.perf_counter()
        try:
            res[n] = await ({"change_topic": change_topic, "voice_target": voice_target}[n](a) if n in
                            ("change_topic", "voice_target") else converse(a, n))
        except Exception as e:
            res[n] = {"crash": f"{type(e).__name__}: {str(e)[:300]}"}
        res[n]["seconds"] = round(time.perf_counter() - t)
        print(n, json.dumps(res[n], ensure_ascii=False)[:600], flush=True)
    d = HERE / "results"
    d.mkdir(exist_ok=True)
    f = d / f"reply_quality_{a.tag}_{time.strftime('%Y%m%d_%H%M%S')}.json"
    f.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print("saved", f)
    py = HERE.parent / ".venv" / "bin" / "python"
    subprocess.run([str(py), str(HERE / "judge_replies.py"), str(f)])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://127.0.0.1:7871")
    ap.add_argument("--out", default=str(HERE.parent / "interview" / "out"))
    ap.add_argument("--only", default="")
    ap.add_argument("--tag", default="run")
    asyncio.run(main(ap.parse_args()))
