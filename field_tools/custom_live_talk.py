"""
A REAL short interview with the new custom mode's own engine (interview/custom_live.py): real translation, real Gemini Live, the
Mac's computer voice as the person, recordings in a temporary folder.  Uses 1 Live connection for each language.

  python -m field_tools.custom_live_talk [hi,bn] [short]
"""
import asyncio, json, shutil, sys, tempfile, time
from pathlib import Path

from google import genai

from field_tools.custom_live_probe import T, near
from interview import custom_live, recorder, session
from interview.handsfree import trim_silence
from interview.run_interview import load_keys
from interview.web import VOICES as MAC, speak_to_pcm16k

QUESTIONS = ["What work do you do, and since when?", "What do you like most about your work?", "How do you usually get to work?", "What did you learn from your grandparents?"]
MORE = {"hi": {"stop": "बस, यहीं ख़त्म करते हैं।", "more": "हाँ, थोड़ी देर और बात करते हैं।", "gran": "दादी से मैंने खाना बनाना सीखा, बहुत अच्छा लगता था।"},
        "bn": {"stop": "না, এখানেই শেষ করি।", "more": "হ্যাঁ, আরও একটু কথা বলি।", "gran": "ঠাকুমার কাছে আমি রান্না শিখেছি, খুব ভালো লাগত।"}}
# what the person does -> what the question manager should decide
TALK = {"hi": [("part", "missing"), ("rest", "question"), ("like", "question"), ("NEXT", "question"), ("dk", "easier"), ("dk2", "end"), ("stop", "bye")],
        "bn": [("full", "question"), ("again", "again"), ("like", "question"), ("NEXT", "question"), ("gran", "end"), ("more", "free"), ("like", "")]}


async def one(lang, key, short):
    t0, log, out = time.monotonic(), [], []
    say = {**T[lang], **MORE[lang]}
    client = genai.Client(api_key=key, http_options={"api_version": "v1beta"})
    items = await custom_live.prepare(client, QUESTIONS, lang)
    out.append(f"--- {lang}: translated in {time.monotonic() - t0:.1f} s")
    for x in items or []:
        out.append(f"   {x['original']}\n      {x['text']}\n      easier: {x['easy']}")
    if not items:
        return out
    talk = TALK[lang][:3] if short else TALK[lang]
    clips = {w: trim_silence(await asyncio.to_thread(speak_to_pcm16k, say[w], MAC[lang])) for w, _ in talk if w != "NEXT"}
    ended, voice = asyncio.Event(), bytearray()

    async def page(m):
        log.append(m)
        if m["type"] == "ended":
            ended.set()

    async def nothing(*a):
        pass
    hf = custom_live.CustomLive(key, nothing, page, items=items, lang=lang, bot_voice="male" if lang == "hi" else "female")
    async with hf:
        await hf.start()

        async def mic():
            nxt = time.monotonic()
            while not hf.done:
                p = bytes(voice[:640]); del voice[:640]
                await hf.feed(p.ljust(640, b"\0"))
                nxt += .02
                await asyncio.sleep(max(0, nxt - time.monotonic()))
        job = asyncio.create_task(mic())

        async def bot_is_done(before, limit=25):
            end = time.monotonic() + limit
            while time.monotonic() < end and not hf.done:
                await asyncio.sleep(.1)
                if hf.seq > before and hf.step_t is None and hf.gen_done and hf.cur["audio"] and time.monotonic() > hf.play_end + .4:
                    return True
            return hf.done
        ok = await bot_is_done(0)
        out.append(f"   greeting ok={ok} match={near(''.join(hf.cur['said']), hf.greeting)}: {''.join(hf.cur['said'])}")
        for w, want in talk:
            before = hf.seq
            if w == "NEXT":                              # pressed while the bot is asking: say something again first
                await hf._say(hf.Q.remind(), "reminder")
                while hf.step_t is not None:
                    await asyncio.sleep(.05)
                await asyncio.sleep(.5)
                hf.barge(hf.cur["id"], 500)
                pressed, before = await hf.next_question(), hf.seq
            else:
                voice.extend(clips[w])
            ok = await bot_is_done(before)
            step, said = hf.step, "".join(hf.cur["said"])
            out.append(f"   [{w}] want={want or '-'} got={step['kind']} {'OK' if not want or want == step['kind'] else 'DIFFERENT'} spoken={ok} match={near(said, step['say']) if step['say'] else '-'}: {said}")
            if hf.done:
                break
        await asyncio.sleep(1)
        if not hf.done:
            await hf.end()
        await asyncio.wait_for(ended.wait(), 30)
        job.cancel()
        d = hf.recorder.dir
        rows = [json.loads(x) for x in hf.log_path.read_text().splitlines()]
        out.append("   times " + json.dumps([[r["data"][k] for k in ("speech_end_noticed_s", "report_s", "voice_s")] for r in rows if r["kind"] == "step_times"]))
        out.append("   log " + json.dumps([r["kind"] for r in rows if r["kind"] in ("report_missing", "extra_report", "retry", "done_nudge", "reconnect", "watch_error", "not_bengali", "stray_audio", "old_reply_discarded", "report_never_came")]))
        out.append((d / "questions_and_answers.txt").read_bytes().decode("utf-8-sig"))
    return out


async def main():
    langs, tmp = (sys.argv[1] if len(sys.argv) > 1 else "hi,bn").split(","), Path(tempfile.mkdtemp(prefix="talk_"))
    session.SESSIONS_DIR, session.SESSIONS_DIR_HI, session.OUT_DIR = tmp / "sessions", tmp / "sessions_hindi", tmp
    recorder.SESSIONS_DIR = session.SESSIONS_DIR
    try:
        for r in await asyncio.gather(*[one(l, load_keys()[0], "short" in sys.argv) for l in langs], return_exceptions=True):
            print("\n".join(r) if isinstance(r, list) else f"FAILED {type(r).__name__}: {str(r)[:300]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
