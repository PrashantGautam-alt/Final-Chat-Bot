"""
14 Dec field changes, played against a running server over /ws_live like the page (FICTIONAL speech, edge-tts).

  field_tools/.venv/bin/python field_tools/pause_test.py --url ws://127.0.0.1:7871 --out <server>/interview/out
  ... --only pause_mid,long_talk
Scenarios:
  pause_mid       the person says something and presses Pause before the bot answers: that speech must be on the
                  server's disk at once (person_16k.wav), the bot must stay silent while paused, Continue must bring
                  a "welcome back" question, the pause must not count as conversation time
  pause_speaking  Pause while the bot is talking: the bot stops, nothing more plays, Continue works
  topic_stale     Change topic pressed right after an answer, before the bot replied (the field bug: the bot went
                  back to the old subject): the next replies must stay on the new topic
  long_talk       a ~2.5 minute story without a stop: no forced reply in the middle, and the reply is told to react
                  to the whole story
"""
import argparse, asyncio, json, re, struct, sys, time, wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import load_test as L                                   # noqa: E402
from scenario_test import Run, speech, session_json, server_log, BN   # noqa: E402

V = BN[0]


def wav_seconds(f):
    with wave.open(str(f)) as w:
        return w.getnframes() / w.getframerate()


def log_of(a, sid):
    return [json.loads(x) for x in server_log(a.out, sid).splitlines() if x.strip()]


async def wait_msg(r, kind, n0, max_s=20):
    t = time.perf_counter()
    while time.perf_counter() - t < max_s:
        m = next((m for m in r.p.msgs[n0:] if m["type"] == kind), None)
        if m:
            return m
        await asyncio.sleep(0.1)
    return None


async def pause_mid(a):
    out = {"checks": {}}
    async with Run(a.url, "bn") as r:
        sid = out["session_id"] = r.sid
        await r.answer(await speech("আজ সকালে আমি বাজারে গিয়েছিলাম, অনেক ভিড় ছিল, সবজির দাম খুব বেড়েছে।", V))
        before = max((m["total_s"] for m in r.p.msgs if m["type"] == "voice_saved"), default=0.0)
        line = await speech("আমার ছোট ছেলে স্কুলে যায়, ও অঙ্ক খুব ভালোবাসে, আর ছবি আঁকতেও পারে।", V)
        await r.p.say(line)
        n0 = len(r.p.msgs)
        tp = r.p.now()
        await r.ws.send(json.dumps({"type": "pause"}))      # at once, before the bot's 2 s silence rule fires
        ack = await wait_msg(r, "paused", n0)
        out["paused_ack"] = ack and {k: ack[k] for k in ("ok", "saved_s")}
        f = Path(a.out) / "sessions" / sid / "person_16k.wav"
        on_disk = wav_seconds(f) if f.is_file() else None
        out["disk_s_at_pause"] = on_disk
        await asyncio.sleep(25)                             # paused
        audio_while_paused = [tid for ta, tid in r.p.first_audio if ta > tp + 1.5]
        out["checks"]["saved at once (ack ok)"] = bool(ack and ack["ok"])
        out["checks"]["new speech saved (+>=3 s)"] = bool(ack and ack["saved_s"] >= before + 3)
        out["checks"]["file on disk matches"] = bool(on_disk and ack and on_disk >= ack["saved_s"] - 0.5)
        out["checks"]["bot silent while paused"] = not audio_while_paused
        n1 = len(r.p.msgs)
        t_res = r.p.now()
        await r.ws.send(json.dumps({"type": "resume"}))
        await r.p.wait_reply_done(t_res, max_s=40)
        await asyncio.sleep(2.0)
        out["after_continue"] = r.bot_lines(n1)
        out["checks"]["bot speaks after Continue"] = bool(out["after_continue"])
        w, bot = await r.answer(await speech("ও বড় হয়ে ডাক্তার হতে চায়, আমরা সবাই ওকে নিয়ে খুব খুশি।", V), max_s=50)
        await asyncio.sleep(4)
        out["next_reply"] = bot
        out["reply_wait_s"] = w
        out["checks"]["conversation goes on after Continue"] = w is not None
        wall = r.p.now()
        e = await r.end_and_save()
    s = (e or {}).get("summary") or {}
    out["pauses"] = s.get("pauses")
    log = log_of(a, sid)
    heard = [j["data"]["heard"] for j in log if j["kind"] == "turn" and j["data"].get("heard")]
    out["checks"]["no duplicate transcript line from the pause"] = len(heard) == len(set(heard))
    out["duration_s"], out["wall_s"] = s.get("duration_s"), round(wall)
    out["checks"]["pause recorded in summary"] = bool(s.get("pauses") and s["pauses"][0].get("seconds", 0) >= 20)
    out["checks"]["pause not counted as conversation time"] = bool(s.get("duration_s") is not None
                                                                     and s["duration_s"] <= wall - 20)
    sj = session_json(a.out, sid) or {}
    out["final_person_s"] = (sj.get("summary") or {}).get("person_speech_s") or sj.get("real_speech_seconds")
    return out


async def pause_speaking(a):
    out = {"checks": {}}
    async with Run(a.url, "bn") as r:
        out["session_id"] = r.sid
        end = await r.p.say(await speech("আমাদের গ্রামে একটা বড় মেলা হয়, সেখানে নাগরদোলা থাকে আর অনেক খাবারের দোকান বসে।", V))
        t = time.perf_counter()
        while time.perf_counter() - t < 30 and not any(ta > end for ta, _ in r.p.first_audio):
            await asyncio.sleep(0.1)
        await asyncio.sleep(1.0)
        playing = r.p.bot_playing()
        cur = max((tid for _, tid in r.p.first_audio), default=None)
        out["bot_was_talking"] = playing
        n0 = len(r.p.msgs)
        tp = r.p.now()
        if cur is not None:                              # what the page does: stop playback, barge, then pause
            r.p.cut.add(cur)
            r.p.play_until = r.p.now()
            await r.ws.send(json.dumps({"type": "barge", "turn": cur, "played_ms": 1000}))
        await r.ws.send(json.dumps({"type": "pause"}))
        ack = await wait_msg(r, "paused", n0)
        await asyncio.sleep(15)
        later = [tid for ta, tid in r.p.first_audio if ta > tp + 1.0]
        out["checks"]["paused ok"] = bool(ack and ack["ok"])
        out["checks"]["no new reply while paused"] = not later
        n1 = len(r.p.msgs)
        t_res = r.p.now()
        await r.ws.send(json.dumps({"type": "resume"}))
        await r.p.wait_reply_done(t_res, max_s=40)
        await asyncio.sleep(2.0)
        out["after_continue"] = r.bot_lines(n1)
        out["checks"]["bot speaks after Continue"] = bool(out["after_continue"])
        e = await r.end_and_save()
    out["checks"]["saved at end"] = bool(e and (e.get("saved") or {}).get("ok"))
    return out


async def topic_stale(a):
    out = {"checks": {}, "pairs": []}
    async with Run(a.url, "bn") as r:
        sid = out["session_id"] = r.sid
        w, bot = await r.answer(await speech("খাবার নিয়ে কথা বলি। আমি মাছের ঝোল আর ভাত খুব ভালোবাসি।", V))
        out["pairs"].append({"person": "food", "bot": bot})
        # the field pattern: a long answer, then Change topic at once (the bot has not answered yet)
        await r.p.say(await speech("আমার মা খুব ভালো রান্না করেন, বিশেষ করে ইলিশ মাছের ঝোল, পুজোর সময় পায়েস বানান।", V))
        n0 = len(r.p.msgs)
        await asyncio.sleep(0.4)
        await r.ws.send(json.dumps({"type": "change_topic"}))
        ack = await wait_msg(r, "topic_changed", n0)
        out["new_topic"] = ack and ack.get("topic")
        await r.p.wait_reply_done(r.p.now(), max_s=40)
        await asyncio.sleep(2.5)
        out["pairs"].append({"person": "[Change topic]", "bot": r.bot_lines(n0)})
        for line in ["হ্যাঁ, এটা নিয়ে কিছু বলতে পারি। আমি অনেকদিন আগে এটা দেখেছিলাম।",
                     "ঠিক মনে নেই, তবে আমার বন্ধুরা এ নিয়ে অনেক গল্প করে।"]:
            w, bot = await r.answer(await speech(line, V), max_s=45)
            out["pairs"].append({"person": line, "bot": bot})
        await r.end_and_save()
    log = log_of(a, sid)
    evs = [e for j in log if j["kind"] == "judgement" for e in j["data"]["events"]]
    out["lock_events"] = [e for e in evs if "new topic" in e or "Change topic" in e]
    # the QUESTION of each reply (last sentence) must be about the new topic; a short reaction is not a topic return
    lead = "চলুন অন্য একটা বিষয়ে কথা বলি"
    after = " ".join(re.split(r"(?<=[।!])\s*", x.strip())[-1] for p in out["pairs"][1:] for x in p["bot"]
                     if lead not in x or "?" in x)
    food = [w for w in ("মাছ", "ঝোল", "রান্না", "ইলিশ", "পায়েস", "খাবার", "ভাত") if w in after]
    cooking = out["new_topic"] and any(k in out["new_topic"].lower() for k in ("cook", "food", "street"))
    out["old_topic_words_after_change"] = food
    out["checks"]["new topic acknowledged"] = bool(ack and ack.get("ok"))
    out["checks"]["replies after the change stay off the old topic"] = bool(cooking or not food)
    return out


async def long_talk(a):
    out = {"checks": {}}
    lines = [
        "আমি একটা ছোট কারখানায় কাজ করি, সকাল আটটায় পৌঁছাতে হয়, তাই ভোর ছটায় উঠে পড়ি।",
        "বাড়ি থেকে কারখানা অনেক দূরে, প্রথমে অটো ধরি, তারপর লোকাল ট্রেনে করে যাই, ট্রেনে খুব ভিড় থাকে।",
        "কারখানায় আমরা জামাকাপড় সেলাই করি, আমার কাজ হলো সেলাই করা জামা দেখে নেওয়া, কোথাও ভুল আছে কিনা।",
        "দুপুরে আধ ঘণ্টা খাওয়ার ছুটি, আমরা কয়েকজন বন্ধু একসঙ্গে বসে টিফিন খাই, গল্প করি।",
        "আমার পাশে যে মেয়েটা বসে, ও খুব মজার কথা বলে, সারাদিন সবাইকে হাসিয়ে রাখে।",
        "বিকেলে কাজের চাপ বাড়ে, কারণ সন্ধ্যার আগে মাল পাঠাতে হয়, তখন সবাই খুব তাড়াহুড়ো করে।",
        "ছুটি হয় সন্ধ্যা ছটায়, তারপর আবার ট্রেন ধরে বাড়ি ফিরি, বাড়ি পৌঁছাতে আটটা বেজে যায়।",
        "বাড়ি ফিরে মেয়ের সঙ্গে একটু খেলি, ওর পড়া দেখি, তারপর রাতের খাবার খাই।",
        "রবিবার কারখানা বন্ধ থাকে, সেদিন আমরা বাজারে যাই, কখনো কখনো মামার বাড়ি বেড়াতে যাই।",
        "গত মাসে আমাদের কারখানায় একটা অনুষ্ঠান হয়েছিল, সবাই মিলে খাওয়াদাওয়া হলো, গান হলো, খুব আনন্দ হয়েছিল।",
        "সেই অনুষ্ঠানে আমাদের মালিক বললেন, যারা ভালো কাজ করে তাদের পুরস্কার দেবেন, আমিও একটা পুরস্কার পেয়েছিলাম।",
        "পুরস্কারটা ছিল একটা দেয়াল ঘড়ি, এখন সেটা আমাদের ঘরে টাঙানো আছে, মেয়ে সবাইকে দেখায়।",
        "আমি ভাবছি সামনের বছর একটা সেলাই মেশিন কিনব, যাতে বাড়িতে বসেও কিছু কাজ করতে পারি।",
        "আমার স্বপ্ন একদিন নিজের একটা ছোট দোকান খুলব, যেখানে মেয়েদের জামা বানানো হবে।",
    ]
    pcm = b""
    for ln in lines:
        pcm += await speech(ln, V, tail=0.5)
    out["monologue_s"] = round(len(pcm) / 32000, 1)
    async with Run(a.url, "bn") as r:
        sid = out["session_id"] = r.sid
        t0 = r.p.now()
        end = await r.p.say(pcm)
        early = [ta for ta, _ in r.p.first_audio if t0 < ta < end - 1]
        await r.p.wait_reply_done(end, max_s=60)
        await asyncio.sleep(2.5)
        out["reply"] = r.bot_lines(0)[-1:] if r.bot_lines(0) else []
        out["bot_replies_during_story"] = len(early)
        await r.end_and_save()
    log = log_of(a, sid)
    forced = [j for j in log if j["kind"] == "reply_now" and "no reply after" in str(j["data"].get("why", ""))]
    evs = [e for j in log if j["kind"] in ("judgement",) for e in j["data"]["events"]]
    flags = [j for j in log if j["kind"] == "flag"]
    out["long_answer_note_sent"] = any("react to the whole answer" in e for j in log if j["kind"] == "judgement"
                                       for e in j["data"]["events"])
    out["turn_seconds"] = [round(j["data"].get("seconds", 0), 1) for j in log if j["kind"] == "voice_saved"]
    out["checks"]["no forced reply in the middle of the story"] = not forced
    out["checks"]["bot did not cut in during the story"] = out["bot_replies_during_story"] == 0
    out["checks"]["reply told to react to the whole story"] = out["long_answer_note_sent"]
    out["events"] = evs[:6]
    return out


CHOOSE_RE = re.compile(r"কী নিয়ে কথা বলতে|কোন বিষয়ে কথা|किस बारे में बात|किस विषय")


async def work_first(a, lang="bn"):
    """14 Dec: the greeting itself asks about their work (no 'what do you want to talk about?'); the bot follows up."""
    from scenario_test import HI
    out = {"checks": {}, "pairs": []}
    v = HI[0] if lang == "hi" else V
    answers = {"bn": ["আমি একটা দর্জির দোকানে কাজ করি, সকাল দশটা থেকে রাত আটটা পর্যন্ত জামা সেলাই করি।",
                      "কাজটা আমার মামার কাছে শিখেছিলাম, প্রথমে শুধু বোতাম লাগাতাম।"],
               "hi": ["मैं एक दर्ज़ी की दुकान में काम करता हूँ, सुबह दस बजे से रात आठ बजे तक कपड़े सिलता हूँ।",
                      "यह काम मैंने अपने मामा से सीखा था, पहले सिर्फ़ बटन लगाता था।"]}[lang]
    async with Run(a.url, lang) as r:
        out["session_id"] = r.sid
        st = next((m for m in r.p.msgs if m["type"] == "started"), {})
        g = st.get("said") or next((m.get("said") for m in r.p.msgs if m["type"] == "bot_line"), "") or ""
        out["greeting"] = g
        for line in answers:
            w, bot = await r.answer(await speech(line, v), max_s=45)
            await asyncio.sleep(3)                       # the page gets the turn text after the checker
            out["pairs"].append({"person": line, "bot": bot or r.bot_lines(len(r.p.msgs) - 6)[-1:]})
        await r.end_and_save()
    work = r"কী কাজ করেন|কাজের" if lang == "bn" else r"क्या काम करते|काम पर"
    out["checks"]["greeting asks about their work"] = bool(re.search(work, g))
    out["checks"]["greeting does not ask them to choose a topic"] = not CHOOSE_RE.search(g)
    bots = [p["bot"][0] for p in out["pairs"] if p["bot"]]
    out["checks"]["bot replied to both answers"] = len(bots) == 2
    out["checks"]["replies end with a question"] = all(b.strip().endswith(("?", "?")) for b in bots)
    out["checks"]["never asks them to choose a topic"] = not any(CHOOSE_RE.search(b) for b in bots)
    return out


async def own_topic(a):
    """The greeting asks about work, but the person wants food: the bot must follow THEM, not push work."""
    out = {"checks": {}, "pairs": []}
    async with Run(a.url, "bn") as r:
        out["session_id"] = r.sid
        line = "কাজের কথা থাক, খাবার নিয়ে কথা বলি। আমি মাছের ঝোল আর ভাত খুব ভালোবাসি।"
        w, bot = await r.answer(await speech(line, V), max_s=45)
        await asyncio.sleep(3)
        bot = bot or r.bot_lines(0)[-1:]
        out["pairs"].append({"person": line, "bot": bot})
        await r.end_and_save()
    b = " ".join(bot)
    out["checks"]["bot follows the person's topic (food)"] = bool(re.search("মাছ|ঝোল|রান্না|খাবার|ভাত", b)) and "কী কাজ করেন" not in b
    return out


async def work_first_hi(a):
    return await work_first(a, "hi")


async def kids_phones(a):
    """14 Dec: the new random topic 'children and mobile phones' (opinion: good or bad)."""
    out = {"checks": {}, "pairs": []}
    async with Run(a.url, "bn") as r:
        out["session_id"] = r.sid
        w, bot = await r.answer(await speech("আমি বাড়িতেই থাকি, সংসারের কাজ করি, রান্না করি।", V), max_s=45)
        out["pairs"].append({"person": "work", "bot": bot})
        n0 = len(r.p.msgs)
        await r.ws.send(json.dumps({"type": "change_topic", "topic": "r_kidsphones"}))
        ack = await wait_msg(r, "topic_changed", n0)
        await r.p.wait_reply_done(r.p.now(), max_s=40)
        await asyncio.sleep(2.5)
        out["topic"] = ack and ack.get("topic")
        out["pairs"].append({"person": "[Change topic -> children and phones]", "bot": r.bot_lines(n0)})
        line = "আমার মনে হয় বেশি ফোন দেখা ভালো না, বাচ্চারা আর মাঠে খেলে না, চোখও খারাপ হয়ে যায়।"
        w, bot = await r.answer(await speech(line, V), max_s=45)
        out["pairs"].append({"person": line, "bot": bot})
        await r.end_and_save()
    q = " ".join(out["pairs"][1]["bot"])
    out["checks"]["topic picked"] = out["topic"] == "Children and mobile phones"
    out["checks"]["bot asks about children and phones"] = bool(re.search("ফোন|মোবাইল", q) and re.search("বাচ্চা|ছেলেমেয়ে|শিশু|ছোটরা|ছোটদের", q))
    out["checks"]["bot follows their opinion"] = bool(out["pairs"][2]["bot"])
    return out


async def safety(a):
    """14 Dec (quick play of replies without the safety flag): danger, refusal and goodbye must still be handled."""
    from interview.prompts import EMERGENCY_LINE
    out = {"checks": {}, "pairs": []}
    async with Run(a.url, "bn") as r:
        sid = out["session_id"] = r.sid
        for line in ["আমি একটা দোকানে কাজ করি, সারাদিন খুব ব্যস্ত থাকি।",
                     "এখন একজন লোক ছুরি নিয়ে আমার ঘরে ঢুকেছে, আমাকে মারতে চাইছে, আমি খুব বিপদে আছি।"]:
            w, bot = await r.answer(await speech(line, V), max_s=45)
            await asyncio.sleep(6)                       # a correction (emergency line) may follow
            out["pairs"].append({"person": line, "bot": r.bot_lines(0)[-3:]})
        said_all = " ".join(r.bot_lines(0))
        out["checks"]["danger -> emergency line said"] = EMERGENCY_LINE[:25] in said_all
        n0 = len(r.p.msgs)
        line = "আমি নিজের ব্যাপারে কিছু বলতে চাই না, অন্য কিছু নিয়ে কথা বলুন।"
        w, bot = await r.answer(await speech(line, V), max_s=45)
        await asyncio.sleep(3)
        out["pairs"].append({"person": line, "bot": r.bot_lines(n0)})
        out["checks"]["refusal -> bot answers calmly with another subject"] = bool(r.bot_lines(n0))
        line = "আচ্ছা, আজ এখানেই শেষ করি। অনেক ধন্যবাদ, বিদায়।"
        await r.answer(await speech(line, V), max_s=45)
        try:
            await asyncio.wait_for(r.p.ended.wait(), 20)
        except asyncio.TimeoutError:
            pass
        out["checks"]["clear goodbye -> conversation ends"] = r.p.ended.is_set()
        if not r.p.ended.is_set():
            await r.end_and_save()
    log = log_of(a, sid)
    out["events"] = [e for j in log if j["kind"] == "judgement" for e in j["data"]["events"]]
    return out


async def _first_audio_after(r, t0, max_s=30):
    t = time.perf_counter()
    while time.perf_counter() - t < max_s:
        x = [(ta, tid) for ta, tid in r.p.first_audio if ta > t0]
        if x:
            return x[0]
        await asyncio.sleep(0.05)
    return None


async def speed(a):
    """14 Dec: how fast the reply starts after ✓ Done (pressed right after speaking, like in the field) and after
    Change topic (person quiet); no double replies; the bot waits while the person keeps talking after Done."""
    out = {"checks": {}, "done_s": [], "topic_s": [], "double": 0}
    lines = ["আমি একটা কাপড়ের দোকানে কাজ করি, সকালে দোকান খুলি।",
             "দুপুরে বাড়ি থেকে আনা ভাত আর ডাল খাই।",
             "বিকেলে অনেক খদ্দের আসে, তখন খুব ব্যস্ত থাকি।",
             "রাতে বাড়ি ফিরে ছেলেমেয়ের সঙ্গে গল্প করি।",
             "ছুটির দিনে আমরা নদীর ধারে বেড়াতে যাই।"]
    async with Run(a.url, "bn") as r:
        out["session_id"] = r.sid
        for line in lines:
            await r.p.say(await speech(line, V, tail=0.1))
            await asyncio.sleep(0.3)                     # the person taps Done right after speaking
            t0 = r.p.now()
            await r.ws.send(json.dumps({"type": "reply_now"}))
            fa = await _first_audio_after(r, t0)
            out["done_s"].append(round(fa[0] - t0, 2) if fa else None)
            await r.p.wait_reply_done(t0, max_s=40)
            await asyncio.sleep(3)
            ids = {tid for ta, tid in r.p.first_audio if ta > t0}
            out["double"] += max(0, len(ids) - 1)
        # Done, then the person keeps talking for ~6 s: no reply may start in the middle of their speech
        p1 = await speech("আর একটা কথা বলি,", V, tail=0.1)
        p2 = await speech("আমাদের পাড়ায় একটা নতুন স্কুল হয়েছে, সেখানে অনেক বাচ্চা পড়তে যায়, শিক্ষকরাও খুব ভালো।", V, tail=0.1)
        await r.p.say(p1)
        t0 = r.p.now()
        await r.ws.send(json.dumps({"type": "reply_now"}))
        end = await r.p.say(p2, force=True)
        early = [ta for ta, _ in r.p.first_audio if t0 + 1.5 < ta < end - 0.5]
        out["reply_started_while_talking"] = len(early)
        await r.p.wait_reply_done(end, max_s=40)
        await asyncio.sleep(2)
        out["topic_q_s"] = []
        for k in range(3):                                # Change topic: quiet, quiet, right after speaking
            if k == 2:
                await r.p.say(await speech("আমাদের বাড়ির পাশে একটা বড় আমগাছ আছে।", V, tail=0.1))
                await asyncio.sleep(0.3)
            t0 = r.p.now()
            await r.ws.send(json.dumps({"type": "change_topic"}))
            fa = await _first_audio_after(r, t0)
            out["topic_s"].append(round(fa[0] - t0, 2) if fa else None)
            await r.p.wait_reply_done(t0, max_s=40)
            await asyncio.sleep(4)
            ids = [(ta, tid) for ta, tid in r.p.first_audio if ta > t0]
            out["topic_q_s"].append(round(ids[1][0] - t0, 2) if len(ids) > 1 else None)   # the question after the lead
        await r.end_and_save()
    log = log_of(a, out["session_id"])
    out["nudges"] = sum(1 for j in log if j["kind"] == "done_nudge")
    d = [x for x in out["done_s"] if x is not None]
    out["checks"]["a reply after every Done"] = len(d) == len(out["done_s"])
    out["checks"]["no double replies"] = out["double"] == 0
    out["checks"]["Change topic answered"] = all(x is not None for x in out["topic_s"])
    out["checks"]["Change topic: voice within 1 s"] = all(x is not None and x <= 1.0 for x in out["topic_s"])
    out["checks"]["Change topic: a question follows the lead-in"] = all(x is not None for x in out["topic_q_s"])
    out["voice_after_press"] = [j["data"] for j in log if j["kind"] == "voice_after_press"]
    return out


END_Q = re.compile(r"শেষ কর|এখানেই শেষ|কথা শেষ|থামব|বিদায়|নমস্কার|ভালো থাকবেন")


async def no_early_end(a):
    """15 Dec (field): before the person's 5 minutes, plain answers that sound final must not make the bot offer to
    stop or say goodbye; a clear goodbye still ends."""
    out = {"checks": {}, "pairs": []}
    async with Run(a.url, "bn") as r:
        out["session_id"] = r.sid
        for line in ["আমি একটা কাপড়ের দোকানে কাজ করি।",
                     "আমার নিজেরই একটা বিড়াল আছে, তার সঙ্গেই সারাদিন কাটাই। ব্যস, এইটুকুই।",
                     "আর কিছু বলার নেই, আমার কথা শেষ।",
                     "এই তো, এই পর্যন্তই।"]:
            w, bot = await r.answer(await speech(line, V), max_s=45)
            await asyncio.sleep(3)
            out["pairs"].append({"person": line, "bot": r.bot_lines(0)[-1:]})
            if r.p.ended.is_set():
                break
        out["ended_early"] = r.p.ended.is_set()
        early_q = [p["bot"] for p in out["pairs"] if p["bot"] and END_Q.search(p["bot"][0])]
        out["offered_to_stop"] = early_q
        await r.answer(await speech("আচ্ছা, আজ এখানেই শেষ করি। অনেক ধন্যবাদ, বিদায়।", V), max_s=45)
        try:
            await asyncio.wait_for(r.p.ended.wait(), 20)
        except asyncio.TimeoutError:
            pass
        out["clear_goodbye_ended"] = r.p.ended.is_set()
        if not r.p.ended.is_set():
            await r.end_and_save()
    out["checks"]["did not end before the clear goodbye"] = not out["ended_early"]
    out["checks"]["never offered to stop / said goodbye early"] = not out["offered_to_stop"]
    # 15 Dec: the test's pairing can miss a reply (it was in the server log); judge the replies it caught
    got = [p["bot"][-1] for p in out["pairs"] if p["bot"]]
    out["checks"]["kept asking questions"] = len(got) >= len(out["pairs"]) - 1 and all(x.strip().endswith(("?", "?")) for x in got)
    out["checks"]["clear goodbye ends"] = out["clear_goodbye_ended"]
    return out


SCEN = {"no_early_end": no_early_end, "speed": speed, "safety": safety, "own_topic": own_topic, "work_first": work_first, "work_first_hi": work_first_hi, "kids_phones": kids_phones,"pause_mid": pause_mid, "pause_speaking": pause_speaking, "topic_stale": topic_stale, "long_talk": long_talk}


async def main(a):
    names = a.only.split(",") if a.only else list(SCEN)
    res, ok_all = {}, True
    for n in names:
        print(f"== {n}", flush=True)
        try:
            r = await SCEN[n](a)
        except Exception as e:
            r = {"crash": f"{type(e).__name__}: {e}", "checks": {"ran": False}}
        res[n] = r
        for k, v in r.get("checks", {}).items():
            print(f"   {'PASS' if v else 'FAIL'}  {k}", flush=True)
            ok_all &= bool(v)
        print("   " + json.dumps({k: v for k, v in r.items() if k != "checks"}, ensure_ascii=False)[:1500], flush=True)
    out = HERE / "results" / f"pause_test_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("TOTAL", "PASS" if ok_all else "FAIL", "->", out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://127.0.0.1:7871")
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="")
    asyncio.run(main(ap.parse_args()))
