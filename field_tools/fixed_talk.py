"""
A REAL short interview of custom mode with fixed questions: real Gemini Live, the Mac's computer voice as the person, recordings in a
temporary folder.  Prints every line the bot said next to the written one, and every difference.  1 Live connection per language.

  python -m field_tools.fixed_talk [hi,bn]
"""
import asyncio, difflib, json, re, shutil, sys, tempfile, time, unicodedata
from pathlib import Path

from interview import fixed_questions as fq, recorder, session
from interview.handsfree import trim_silence
from interview.run_interview import load_keys
from interview.web import VOICES as MAC, speak_to_pcm16k

# (question number, what the person says, what should happen next)
TALK = {"hi": [(7, [("मैं अपनी बहन के साथ जा रहा हूँ।", "question")]),
               (13, [("मुझे नहीं पता।", "easier"), ("मैंने कुछ पैसे बचाए हैं।", "question")]),
               (19, [("मैं इस बारे में बात नहीं करना चाहता।", "question")]),
               (4, [("कल क्रिकेट मैच बहुत अच्छा था।", "again"), ("मैं पहली बार विदेश जा रहा हूँ, बहुत ख़ुशी हो रही है।", "question")]),
               (16, [("माँ, पिताजी और एक छोटा भाई।", "bye")])],
        "bn": [(1, [("আমি জাপান যাচ্ছি, ওখানকার বাগান দেখতে চাই।", "question")]),
               (12, [("একটু আবার বলবেন? আমি শুনতে পাইনি।", "again"), ("টিকিট কেটেছি, আর একটু ভাষা শিখছি।", "question")]),
               (5, [("দশ দিন।", "question")]),
               (18, [("প্রশ্নটা বুঝতে পারলাম না।", "easier"), ("ওখানকার খাবার খাব ভেবে।", "question")]),
               (20, [("আজ এখানেই শেষ করি, আর কথা বলব না।", "early"), ("না না, আরেকটু কথা বলি।", "again"), ("আবার কাজে যোগ দেব।", "bye")])]}
words = lambda s: re.findall(r"[^\s।,.!?;:'\"“”‘’…-]+", unicodedata.normalize("NFC", s or ""))      # (a Bengali letter such as "ya" can be stored in two ways)


def compare(said, written):
    """-> (what came before the written words, the differences).  Punctuation does not count."""
    a, b = words(said), words(written)
    k = max(range(len(a) + 1), key=lambda i: difflib.SequenceMatcher(None, a[i:], b).ratio()) if a else 0
    diff = [(" ".join(b[j1:j2]), " ".join(a[k:][i1:i2])) for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a[k:], b).get_opcodes() if op != "equal"]
    return " ".join(a[:k]), diff


async def one(lang, key):
    log, out, ended, voice, times = [], [f"\n=== {lang}"], asyncio.Event(), bytearray(), []
    data = fq.load()
    by = {q["id"]: q for q in data["questions"]}
    fq_pick = [{"id": i, "original": by[i]["en"]["text"], "text": by[i][lang]["text"], "easy": by[i][lang]["easier"]} for i, _ in TALK[lang]]
    clips = [(q, w, want, trim_silence(await asyncio.to_thread(speak_to_pcm16k, w, MAC[lang]))) for q, l in TALK[lang] for w, want in l]

    async def page(m):
        log.append(m)
        if m["type"] == "ended":
            ended.set()

    async def nothing(*a):
        pass

    class Same(fq.FixedLive):                            # the app's own class; only the random choice is replaced
        def _questions(self, items, lang):
            return super()._questions(fq_pick, lang)
    hf = Same(key, nothing, page, lang=lang, bot_voice="male" if lang == "hi" else "female")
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

        async def bot_is_done(before, limit=30):
            end = time.monotonic() + limit
            while time.monotonic() < end and not hf.done:
                await asyncio.sleep(.1)
                if hf.seq > before and hf.step_t is None and hf.gen_done and hf.cur["audio"] and time.monotonic() > hf.play_end + .4:
                    return True
            return hf.done

        def line(who, step, want):
            said = "".join(hf.cur["said"]); react, diff = compare(said, step["say"])
            out.append(f"{who}\n    next: {step['kind']}{'' if want in ('', step['kind']) else '   <<< EXPECTED ' + want}\n    written:  {step['say']}\n    said:     {said}\n    reaction: {react or '-'}\n    DIFFERENCES: {diff or 'none'}")
        await bot_is_done(0); line("(start)", hf.step, "")
        for q, w, want, clip in clips:
            before = hf.seq
            voice.extend(clip)
            ok = await bot_is_done(before)
            line(f"PERSON (question {q}): {w}" + ("" if ok else "   <<< NO REPLY"), hf.step, want)
            if hf.done:
                break
        if not hf.done:
            await asyncio.sleep(3)
        if not hf.done:
            out.append("<<< did not end by itself"); await hf.end()
        await asyncio.wait_for(ended.wait(), 30); job.cancel()
        d, rows = hf.recorder.dir, [json.loads(x) for x in hf.log_path.read_text().splitlines()]
        out.append("speech end noticed / report / voice, seconds: " + json.dumps([[r["data"][k] for k in ("speech_end_noticed_s", "report_s", "voice_s")] for r in rows if r["kind"] == "step_times" and r["data"]["voice_s"]]))
        out += [f"  {r.get('t') or r.get('ts') or r.get('time')} {r['kind']} {json.dumps(r['data'], ensure_ascii=False)[:150]}" for r in rows if r["kind"] in ("report", "report_missing", "report_demanded", "extra_report", "retry", "line_incomplete", "step_times", "done_nudge", "reconnect", "watch_error", "not_bengali", "report_never_came")]
        out.append("unusual: " + json.dumps([r["kind"] for r in rows if r["kind"] in ("report_missing", "extra_report", "retry", "done_nudge", "reconnect", "watch_error", "not_bengali", "report_never_came")]) + f"   ended because: {hf.stop_reason}")
        out.append((d / "questions_and_answers.txt").read_bytes().decode("utf-8-sig"))
    return out


async def main():
    langs, tmp = (sys.argv[1] if len(sys.argv) > 1 else "hi,bn").split(","), Path(tempfile.mkdtemp(prefix="talk_"))
    session.SESSIONS_DIR, session.SESSIONS_DIR_HI, session.OUT_DIR = tmp / "sessions", tmp / "sessions_hindi", tmp
    recorder.SESSIONS_DIR = session.SESSIONS_DIR
    try:
        for r in await asyncio.gather(*[one(l, load_keys()[0]) for l in langs], return_exceptions=True):
            print("\n".join(r) if isinstance(r, list) else f"FAILED {type(r).__name__}: {str(r)[:300]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
