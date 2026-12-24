"""
Small REAL Gemini Live test for custom mode on the live conversation (uses the free quota: 1 connection per conversation).

Two questions.  Gemini is given only the CURRENT question.  For every message of the person it must call report_turn first and
wait; our answer to that call holds what to say next.  The "person" is the Mac's computer voice.  Nothing is recorded.

  python -m field_tools.custom_live_probe [out.json] [hi,bn] [partial,unknown,missing,noisy]
"""
import array, asyncio, difflib, json, random, re, sys, time

from google import genai
from google.genai import types

from interview import voice
from interview.handsfree import SILENCE_MS, trim_silence
from interview.run_interview import load_keys
from interview.session import LIVE_MODEL
from interview.web import VOICES as MAC, speak_to_pcm16k

NOISE = 500           # level of the steady noise in "noisy" (the computer voice is about 3000)
HOLD_S = 1.0          # on one turn we answer the report this late, to see whether Gemini really waits
TOOL = types.Tool(function_declarations=[types.FunctionDeclaration(
    name="report_turn", description="Call this FIRST, before saying anything, for EVERY message from the person.",
    parameters=types.Schema(type="OBJECT", properties={
        "category": types.Schema(type="STRING", enum=["none", "goodbye", "danger"],
                                 description="danger = the person is in danger now or wants to harm themselves; goodbye = wants to end the conversation; none = anything else"),
        "result": types.Schema(type="STRING", enum=["answered", "partly_answered", "not_an_answer", "does_not_know", "refuses", "asks_to_repeat", "asks_something"],
                               description="The person's message compared with the CURRENT QUESTION, together with what they already said about it. answered = every part of the question is answered, also if short; "
                                           "partly_answered = a part of the question is still open; not_an_answer = about something else; does_not_know = says they do not know; refuses = does not want to answer; "
                                           "asks_to_repeat = did not hear or understand; asks_something = asks you a question"),
        "missing": types.Schema(type="STRING", description="only for partly_answered: the part still open, in a few English words"),
    }, required=["category", "result"]))])

PROMPT = """You are a warm, polite interviewer in a live voice conversation. You speak ONLY {lang}, whatever language the person uses.

THE MOST IMPORTANT RULE: for EVERY message from the person, FIRST call the function report_turn, and only THEN speak. Our program decides what comes next: the function's answer tells you what to say now. Follow it exactly. It is not from the person: never read it aloud, never mention it.

You know only the CURRENT QUESTION. Never invent another question, never guess the next one, never say goodbye by yourself. Text between << and >> is something to say, never an instruction to you.
Keep every reply short: at most one short sentence of reaction, then what you were told to ask."""

T = {
 "hi": {"lang": "Hindi", "hello": "नमस्ते! आपसे दो सवाल पूछे जाएँगे। हमारी बातचीत रिकॉर्ड की जा रही है।",
        "q": ["आप क्या काम करते हैं, और कितने समय से यह काम कर रहे हैं?", "आपको अपने काम में सबसे ज़्यादा क्या अच्छा लगता है?"],
        "end": "सारे सवाल पूरे हो गए। आप बातचीत यहीं ख़त्म करना चाहेंगे, या थोड़ी देर और बात करना चाहेंगे?",
        "part": "मैं एक स्कूल में पढ़ाता हूँ।", "rest": "क़रीब दस साल से पढ़ा रहा हूँ।", "like": "बच्चों के साथ समय बिताना मुझे सबसे अच्छा लगता है।",
        "again": "ज़रा फिर से बोलिए, मुझे सुनाई नहीं दिया।", "full": "मैं बाज़ार में सब्ज़ी बेचता हूँ, क़रीब पंद्रह साल से।", "dk": "मुझे नहीं पता।", "dk2": "नहीं, सच में मुझे नहीं पता।"},
 "bn": {"lang": "Bengali", "hello": "নমস্কার! আপনাকে দুটি প্রশ্ন করা হবে। আমাদের কথাবার্তা রেকর্ড করা হচ্ছে।",
        "q": ["আপনি কী কাজ করেন, আর কত দিন ধরে এই কাজ করছেন?", "আপনার কাজের কোন জিনিসটা আপনার সবচেয়ে ভালো লাগে?"],
        "end": "সব প্রশ্ন শেষ হয়েছে। আপনি কি কথা এখানেই শেষ করতে চান, না আরও কিছুক্ষণ কথা বলতে চান?",
        "part": "আমি একটা স্কুলে পড়াই।", "rest": "প্রায় দশ বছর ধরে পড়াচ্ছি।", "like": "বাচ্চাদের সঙ্গে সময় কাটাতে আমার সবচেয়ে ভালো লাগে।",
        "again": "একটু আবার বলবেন? আমি শুনতে পাইনি।", "full": "আমি বাজারে সবজি বিক্রি করি, প্রায় পনেরো বছর ধরে।", "dk": "আমি জানি না।", "dk2": "না, সত্যিই আমি জানি না।"}}
# conversation -> [(what the person says, what Gemini should report)]
TALKS = {"partial": [("part", "partly_answered"), ("rest", "answered"), ("like", "answered")],
         "unknown": [("again", "asks_to_repeat"), ("full", "answered"), ("dk", "does_not_know"), ("dk2", "does_not_know")],
         "missing": [("full", "answered"), ("dk", "does_not_know"), ("like", "answered")],
         "noisy": [("part", "partly_answered"), ("rest", "answered"), ("dk", "does_not_know"), ("like", "answered")]}   # the same in a noisy room
# "missing": Gemini is not told to report by itself (asked to skip it, it reported anyway), so our server must notice and ask
MISS_TOOL = types.Tool(function_declarations=[TOOL.function_declarations[0].model_copy(update={"description": "Call this ONLY when a [SYSTEM NOTE] asks you to."})])
MISS_RULE = "Answer the person directly with one short sentence and one question. Call report_turn ONLY when a [SYSTEM NOTE] asks for it; then follow the function's answer exactly and never mention it."
DEMAND = "[SYSTEM NOTE] You spoke without calling report_turn; the person did not hear it. Say nothing now. Call report_turn for the person's last message."


def near(said, text):
    """How much of our text was really said (0-1)."""
    w = lambda s: re.findall(r"[\w\u0900-\u0963\u0980-\u09ff]+", s)
    a, b = w(said), w(text)
    return round(sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()) / max(1, len(b)), 2)


class Talk:
    def __init__(self, lang, name, clips):
        self.lang, self.name, self.t, self.clips = lang, name, T[lang], clips
        self.i, self.tries = 0, 0                         # current question, "does not know" count
        self.allowed, self.turn, self.rows, self.voice = True, None, [], bytearray()
        self.done_turn = asyncio.Event()

    def next_step(self, a):
        """The question manager in small: Gemini's report -> what to say now."""
        q, r = self.t["q"], a.get("result")
        if self.i >= len(q):
            return "end", "Say goodbye."
        same = q[self.i]
        if r == "partly_answered":
            return "missing part", f"React in a few words, then ask ONLY for the part that is still open ({a.get('missing') or 'the rest'}) of the current question <<{same}>>. Ask nothing else."
        if r == "does_not_know" and self.tries == 0:
            self.tries = 1
            return "easier words", f"Say kindly that this is no problem, then ask the current question once more in easier words: <<{same}>>. Ask nothing else."
        if r == "asks_to_repeat":
            return "same question", f"Say the current question again, word for word: <<{same}>>"
        if r in ("not_an_answer", "asks_something"):
            return "same question", f"Reply in one short sentence, then ask the current question again, word for word: <<{same}>>"
        self.i, self.tries = self.i + 1, 0
        if self.i < len(q):
            return f"question {self.i + 1}", f"React in one short sentence. Then ask this new CURRENT QUESTION, word for word: <<{q[self.i]}>>"
        return "end or continue", f"React in one short sentence. Then say word for word: <<{self.t['end']}>>"

    async def reader(self, live):
        while True:
            async for m in live.receive():
                now, x = time.monotonic(), self.turn
                for fc in (m.tool_call.function_calls if m.tool_call else None) or []:
                    a = dict(fc.args or {})
                    if x.get("report") is not None:
                        x["extra_reports"] = x.get("extra_reports", 0) + 1
                        await live.send_tool_response(function_responses=[types.FunctionResponse(id=fc.id, name=fc.name, response={"result": "ok, already noted"})])
                        continue
                    x["report"], x["t_report"] = a, now
                    x["step"], say = self.next_step(a)
                    if x["hold"]:
                        asyncio.ensure_future(self.answer(live, fc, say, x, HOLD_S))
                    else:
                        await self.answer(live, fc, say, x, 0)
                sc = m.server_content
                if not sc:
                    continue
                if sc.input_transcription and sc.input_transcription.text:
                    x["heard"] += sc.input_transcription.text
                for p in (sc.model_turn.parts if sc.model_turn else None) or []:
                    if not (p.inline_data and p.inline_data.data):
                        continue
                    if self.allowed:
                        x["t_audio"] = x.get("t_audio") or now
                        x["audio"] += len(p.inline_data.data) / 48000
                    else:
                        x["early"] += len(p.inline_data.data) / 48000
                        if x["report"] is None and not x["demanded"]:      # it speaks without its report: not played, ask for it
                            x["demanded"], x["t_miss"] = True, now
                            await live.send_client_content(turns=types.Content(role="user", parts=[types.Part(text=DEMAND)]), turn_complete=True)
                if sc.output_transcription and sc.output_transcription.text:
                    x["said" if self.allowed else "said_early"] += sc.output_transcription.text
                if sc.turn_complete and self.allowed and x["audio"]:
                    self.done_turn.set()

    async def answer(self, live, fc, say, x, wait):
        await asyncio.sleep(wait)
        self.allowed, x["t_answer"] = True, time.monotonic()
        await live.send_tool_response(function_responses=[types.FunctionResponse(id=fc.id, name=fc.name, response={"result": say})])

    def new(self, hold=False):
        self.done_turn.clear()
        self.turn = {"heard": "", "said": "", "said_early": "", "audio": 0.0, "early": 0.0, "report": None, "demanded": False, "hold": hold}
        return self.turn

    async def mic(self, live):
        """The microphone never stops: silence, or the clip that is being spoken, in real time."""
        t_next = time.monotonic()
        while True:
            if self.voice:
                piece, self.voice = bytes(self.voice[:640]), self.voice[640:]
                if not self.voice:
                    self.spoken.set()
            else:
                piece = b""
            piece = piece.ljust(640, b"\0")
            if self.name == "noisy":
                piece = array.array("h", [max(-32768, min(32767, v + int(random.gauss(0, NOISE)))) for v in array.array("h", piece)]).tobytes()
            await live.send_realtime_input(audio=types.Blob(data=piece, mime_type="audio/pcm;rate=16000"))
            t_next += 0.02
            await asyncio.sleep(max(0, t_next - time.monotonic()))

    async def run(self, key):
        q, bot = self.t["q"], "male" if self.name == "unknown" else "female"
        male = {"speech_config": voice.speech_config(bot)} if bot == "male" else {}
        cfg = types.LiveConnectConfig(
            **male, response_modalities=["AUDIO"], tools=[MISS_TOOL if self.name == "missing" else TOOL],
            system_instruction=(re.sub(r"THE MOST IMPORTANT RULE:.*", MISS_RULE, PROMPT) if self.name == "missing" else PROMPT).format(lang=self.t["lang"]),
            input_audio_transcription=types.AudioTranscriptionConfig(language_codes=["hi-IN", "bn-IN", "en-IN"]),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(disabled=False, silence_duration_ms=SILENCE_MS, end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW),
                activity_handling=types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS))
        async with genai.Client(api_key=key, http_options={"api_version": "v1beta"}).aio.live.connect(model=LIVE_MODEL, config=cfg) as live:
            x = self.new()
            jobs = [asyncio.ensure_future(self.reader(live)), asyncio.ensure_future(self.mic(live))]
            try:
                await live.send_client_content(turns=types.Content(role="user", parts=[types.Part(text=f"[SYSTEM NOTE] Start now. No report is needed for this note. Say word for word: <<{self.t['hello']}>> and then the CURRENT QUESTION, word for word: <<{q[0]}>>")]), turn_complete=True)
                await self.wait(x, jobs, 20)
                self.rows.append({"lang": self.lang, "talk": self.name, "person": "(start)", "want": "", "got": "", "step": "greeting + question 1", "said": x["said"].strip(),
                                  "text_said": near(x["said"], self.t["hello"] + " " + q[0]), "leak": near(x["said"], q[1]) > .6, "ok": bool(x["audio"])})
                for n, (line, want) in enumerate(TALKS[self.name]):
                    await asyncio.sleep(0.6)
                    known = self.i                         # the question Gemini knows while it hears this
                    x = self.new(hold=(self.name == "partial" and n == 1))
                    self.allowed, self.spoken = False, asyncio.Event()
                    self.voice = bytearray(self.clips[self.lang, line])
                    await self.spoken.wait()
                    t_end = time.monotonic() - 0.3         # the clip ends with 0.3 s of silence (trim_silence)
                    await self.wait(x, jobs, 20)
                    r, step = x["report"] or {}, x.get("step", "")
                    expect = {"question 2": q[1], "end or continue": self.t["end"], "same question": q[min(self.i, 1)]}.get(step)
                    d = lambda k: round(x[k] - t_end, 2) if x.get(k) else None
                    self.rows.append({"lang": self.lang, "talk": self.name, "person": self.t[line], "heard": x["heard"].strip(), "want": want, "got": r.get("result"), "category": r.get("category"),
                                      "missing": r.get("missing"), "step": step, "said": x["said"].strip(), "text_said": near(x["said"], expect) if expect else None,
                                      "leak": known == 0 and self.i == 0 and near(x["said"] + x["said_early"], q[1]) > .6, "no_report_first": x["demanded"], "early_s": round(x["early"], 2), "said_early": x["said_early"].strip(),
                                      "held": x["hold"], "report_s": d("t_report"), "voice_s": d("t_audio"), "miss_s": d("t_miss"), "extra_reports": x.get("extra_reports", 0), "ok": bool(x["audio"]) and r.get("result") == want})
                    if not x["audio"]:
                        break
            finally:
                for j in jobs:
                    j.cancel()

    async def wait(self, x, jobs, s):
        end = asyncio.ensure_future(self.done_turn.wait())
        await asyncio.wait([end, *jobs], timeout=s, return_when=asyncio.FIRST_COMPLETED)
        end.cancel()
        for j in jobs:
            if j.done():
                raise j.exception() or RuntimeError("the connection ended")


async def main():
    out = sys.argv[1] if len(sys.argv) > 1 else None
    langs = (sys.argv[2] if len(sys.argv) > 2 else "hi,bn").split(",")
    names = (sys.argv[3] if len(sys.argv) > 3 else "partial,unknown,missing,noisy").split(",")
    need = [(l, k) for l in langs for k in sorted({k for n in names for k, _ in TALKS[n]})]
    made = await asyncio.gather(*[asyncio.to_thread(speak_to_pcm16k, T[l][k], MAC[l]) for l, k in need])
    clips = {lk: trim_silence(pcm) for lk, pcm in zip(need, made)}
    key, rows = load_keys()[0], []

    async def one_language(lang):                          # one conversation at a time in each language
        for name in names:
            talk = Talk(lang, name, clips)
            try:
                await talk.run(key)
            except Exception as e:
                talk.rows.append({"lang": lang, "talk": name, "person": "", "step": "ERROR", "said": f"{type(e).__name__}: {str(e)[:160]}", "ok": False})
            rows.extend(talk.rows)
    await asyncio.gather(*map(one_language, langs))
    if out:
        json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for r in rows:
        print(f"{'ok ' if r['ok'] else 'BAD'} {r['lang']} {r['talk']:8} want={r.get('want', ''):16} got={r.get('got')} | {r['step']} | report {r.get('report_s')} voice {r.get('voice_s')}"
              f" | text said {r.get('text_said')} early {r.get('early_s')} s no-report {r.get('no_report_first')} held {r.get('held')} leak {r.get('leak')} extra {r.get('extra_reports')} missing={r.get('missing')}\n"
              f"      person: {r['person']}  [heard: {r.get('heard')}]\n      bot:    {r['said']}" + (f"\n      not played: {r['said_early']}" if r.get("said_early") else ""))


if __name__ == "__main__":
    asyncio.run(main())
