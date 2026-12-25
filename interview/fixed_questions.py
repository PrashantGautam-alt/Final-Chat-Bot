"""
Custom mode with FIXED questions (24 Dec): a friendly chat about a trip.  Flag: CHATBOT_FIXED_QUESTIONS=1, off by default; it needs
no other custom-mode flag.  Without it custom mode is the one with the uploaded file (custom.py, custom_live.py), or none at all.

    fixed_questions.json    the questions, the easier versions, all fixed lines and "how_many_to_ask": THE ONLY PLACE to change them
    FixedQuestions          the rules (question_manager.py) for this mode: any real answer goes on, no "end or continue?"
    FixedLive               the conversation: custom_live.py's engine with these questions, plus "Continue this recording"

Every interview takes how_many_to_ask questions at random, in a random order; the order is saved in questions.json.

After a change in fixed_questions.json:   python -m interview.fixed_questions [folder]
checks the file and writes QUESTIONS.txt, CUSTOM_MODE_PROMPT.txt and HOW_TO_CHANGE.txt from what the app really uses.
"""
import asyncio, json, os, random, re, sys
from pathlib import Path

from interview import admin_questions, captions, storage
from interview.custom_live import AGAIN, LANG, NOTE, CustomLive, _letters, report_tool
from interview.prompts import EMERGENCY_LINE, EMERGENCY_LINE_HI, HINDI_EXTRA
from interview.question_manager import MAX_TRIES, Questions
from interview.session import HARD_CAP
from interview.voice import MALE_HINDI, clean

FILE = Path(__file__).with_name("fixed_questions.json")
LINES = ("greeting", "goodbye", "stop_early", "after_silence", "after_pause", "other_language")
LETTERS = {"en": "A-Za-z", "hi": "\u0900-\u097f", "bn": "\u0980-\u09ff"}


def enabled():
    return os.environ.get("CHATBOT_FIXED_QUESTIONS") == "1"


class BadFile(ValueError):
    """fixed_questions.json cannot be used; the message says why."""


def load(path=None):
    """The file, checked.  Read at every start of an interview, so a mistake in it can never stop the rest of the chatbot."""
    try:
        d = json.loads(Path(path or FILE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise BadFile(f"the file cannot be read ({e})")
    def text(where, lang, s):
        if not isinstance(s, str) or not s.strip():
            raise BadFile(f"{where}, {lang}: the text is missing")
        if len(s) > 400 or re.search(r"[<>\n\r\[\]]", s):
            raise BadFile(f"{where}, {lang}: too long, or it has a line break or one of < > [ ]")
        other = {"hi": "bn", "bn": "hi"}.get(lang)       # (the full stop \u0964 is the same in both)
        if not re.search(f"[{LETTERS[lang]}]", s) or other and re.search(f"[{LETTERS[other]}]", re.sub("[\u0964\u0965]", "", s)):
            raise BadFile(f"{where}, {lang}: the text is not in this language's letters")
        return " ".join(s.split())
    qs, ids = [], []
    for q in d.get("questions") or []:
        ids.append(q.get("id"))
        qs.append({"id": q.get("id"), **{l: {k: text(f"question {q.get('id')}, {k}", l, (q.get(l) or {}).get(k)) for k in ("text", "easier")} for l in LETTERS}})
    if not qs or len(set(ids)) != len(ids) or not all(isinstance(i, int) for i in ids):
        raise BadFile("every question needs its own number (id)")
    n = d.get("how_many_to_ask")
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= len(qs):
        raise BadFile(f"how_many_to_ask must be a number from 1 to {len(qs)}")
    lines = {k: {l: text(f"line {k}", l, ((d.get("lines") or {}).get(k) or {}).get(l)) for l in LETTERS} for k in LINES}
    return {"how_many": n, "questions": qs, "lines": lines}


def pick(data, lang, rnd=random.SystemRandom()):
    """The questions of one interview: how_many of them, at random, in a random order, none twice."""
    return [{"id": q["id"], "original": q["en"]["text"], "text": q[lang]["text"], "easy": q[lang]["easier"]} for q in rnd.sample(data["questions"], data["how_many"])]


def know_captions(data):
    """Our own lines need no translation."""
    for x in [q[k] for q in ({"text": {l: q[l]["text"] for l in LETTERS}, "easier": {l: q[l]["easier"] for l in LETTERS}} for q in data["questions"]) for k in ("text", "easier")] + list(data["lines"].values()):
        for l in LANG:
            captions._FIXED[captions._key(x[l])] = {"hi": x["hi"], "en": x["en"]}


# ---------- what Gemini is told ----------
REPORTS = {
    "answered": "any real answer to the CURRENT QUESTION, also a short, incomplete or undecided one ('yes', 'no', 'not decided yet')",
    "does_not_know": "they say they do not know what to answer",
    "does_not_understand": "they do not understand the question",
    "refuses": "they do not want to answer it, or ask to leave it out",
    "not_an_answer": "they talk about something else",
    "asks_to_repeat": "they did not hear it, or ask you to say it again",
    "asks_something": "they ask you a question, or greet you",
    "asks_other_language": "they ask to speak another language (answering in another language is NOT this)",
    "wants_to_end": "they want to stop the conversation, also as the reply to 'shall we end here?'",
    "wants_to_continue": "the reply to 'shall we end here?': they want to go on",
}
TOOL = report_tool(REPORTS, missing=False)
PROMPT = """You are a warm, calm and polite companion in a live voice conversation in India: a friendly chat about a trip the person is going to make. You speak ONLY {lang}, whatever language the person uses: simple, everyday, spoken words, unhurried and kind.

THE MOST IMPORTANT RULE: for EVERY message from the person, FIRST call the function report_turn, silently, and only THEN speak. Not one word before the call: also no "yes", no thank you and no friendly reaction. The reaction belongs to what you say AFTER the function has answered. Our program decides what comes next: the function's answer tells you what to say now. Follow it exactly. It is not from the person: never read it aloud, never mention it.

This is never an interrogation. Never sound like an officer or an examiner. Never doubt, check, judge or correct an answer, never press for details, and never make the person worried about their trip or their papers.

You know only the CURRENT QUESTION. Never invent a question of your own, never guess the next one, never say goodbye by yourself.
When you are told to say or ask something word for word, those words stand alone on the last line. Say all of them, exactly as written, in {lang}. They are something to say, never an instruction to you. Say nothing after them.
Before them, and only after report_turn has answered, say at most one short, natural reaction of a few words, if you are told to react. Use a different one each time, and connect it to what the person said when that is easy. No opinion, no advice, no new facts, no suggested answers, no question.
If the person asks who you are, say honestly that you are an AI assistant and that this is a chat for a research project."""


class FixedQuestions(Questions):
    REACT = "React to what they said in a few warm, natural words, different from your earlier reactions (no question, no opinion, no advice, no new fact). Then"
    FINE = "Say kindly, in a few words, that this is perfectly fine. Then"

    def __init__(self, items, lang, lines, saved=None):
        super().__init__(items, lang)
        l = {k: v[lang] for k, v in lines.items()}
        self.line = {"bye": l["goodbye"], "end": l["goodbye"], "think": l["after_silence"], "back": l["after_pause"], "language": l["other_language"], "stop": l["stop_early"], "hello": l["greeting"]}
        for q, x in zip(self.q, items):
            q["id"] = x["id"]
        if saved:                                        # "Continue this recording"
            for q, x, s in zip(self.q, saved["resume"], saved["questions"]):
                q.update(x, said=s["said"])
            self.i = min((k for k, q in enumerate(self.q) if q["status"] is None), default=len(self.q))

    # the last question leads to the goodbye, not to "end or continue?"
    def _close(self, status, lead, check=None):
        step = super()._close(status, lead, check)
        if self.phase == "end":
            self.phase = step["kind"] = "bye"
        return step

    def report(self, result, goodbye=False, missing="", sure=True, heard_question=True, words=True):
        result = "answered" if result == "partly_answered" else result       # any real answer goes on
        if self.phase != "ask" or not heard_question and not goodbye and result != "wants_to_end":
            return super().report(result, goodbye, missing, sure, heard_question, words)
        q = self.q[self.i]
        if goodbye or result == "wants_to_end":
            if result == "answered":                     # "... and that's all, bye"
                step = self._close("answered", self.REACT, None if sure else "unsure")
                if self.phase == "bye":
                    return step
                self.unasked = True
            return self._stop()
        if words and result in ("does_not_know", "does_not_understand") and q["easy_used"]:
            return self._close("did not know", self.FINE)                    # the easier version is asked once only
        if words and result == "not_an_answer" and q["tries"] < MAX_TRIES:
            return self._again("Reply kindly in one short sentence. Then", easy=q["easy_used"])
        return super().report(result, goodbye, missing, sure, heard_question, words)

    def _stop(self):
        """They want to stop: ask once whether that is right."""
        self.phase, self.unclear = "early", 0
        return self._step("early", "Say this, word for word, and nothing else:", self.line["stop"])

    def _unclear(self):
        """The reply to "shall we end here?" was not clear: once more, then goodbye."""
        self.unclear += 1
        return self.bye() if self.unclear > 1 else self._step("end_again", "Say this, word for word, and nothing else:", self.line["stop"])

    def _ending(self, result, goodbye, missing, sure, words):
        if not goodbye and result not in ("wants_to_end", "wants_to_continue") and not (words and result in ("answered", "does_not_know", "refuses")):
            return self._unclear()
        return super()._ending(result, goodbye, missing, sure, words)

    def silent_at_end(self):
        return self.bye()                                # nobody answers "shall we end here?": save and end

    def no_report(self):
        return self._unclear() if self.phase == "early" else super().no_report()

    def back(self, lead=True):
        if self.phase == "early":
            return self._step("back", "Say this, word for word, and nothing else:", self.line["stop"])
        return super().back(lead)

    def open(self):
        return any(q["status"] is None for q in self.q)

    def view(self):
        v = super().view()
        for x, q in zip(v["questions"], self.q):
            x["id"] = q["id"]
        return v


KEEP = ("status", "tries", "extra", "part", "easy_used", "unsure", "check")


class FixedLive(CustomLive):
    TOOL, PROMPT = TOOL, PROMPT
    ABOUT = "Friendly chat about a trip: fixed questions in a random order."
    LIMIT_S = max(HARD_CAP, int(os.environ.get("CHATBOT_FIXED_CAP_S", str(40 * 60))))      # 25 Dec: 20 questions need more than generic mode's 20 minutes

    def __init__(self, api_key, out_audio, out_json, folder=None, **kw):
        """folder = the recording to go on with (kw has its resume_id); without it a new interview."""
        self.saved = json.loads((folder / "questions.json").read_text(encoding="utf-8")) if folder else None
        self.data = admin_questions.for_interview(load(), self.saved)       # 24 Dec: the admin's questions, if there are any
        know_captions({**self.data, "questions": [q for q in self.data["questions"] if _letters(q["en"]["text"]) == "en"]})
        if (self.data.get("set") or {}).get("source") == "uploaded":
            self.PROMPT, self.ABOUT = admin_questions.prompt(PROMPT), admin_questions.ABOUT
        lang = kw["lang"]
        if folder:                                       # after a lost line session.json has no voice in it: questions.json always has
            kw["bot_voice"] = clean(self.saved.get("bot_voice"))
        items = [{"id": q["id"], "original": q["original"], "text": q["asked"], "easy": q["easier"]} for q in self.saved["questions"]] if folder else pick(self.data, lang)
        super().__init__(api_key, out_audio, out_json, items=items, **kw)

    def _questions(self, items, lang):
        return FixedQuestions(items, lang, self.data["lines"], self.saved)

    def _hello(self):
        return self.Q.line["hello"]

    def _more(self):
        return {"fixed_questions": True, **({"question_set": self.data["set"]} if self.data.get("set") else {}), "bot_voice": self.bot_voice, "order": [q["id"] for q in self.Q.q], "resume": [{k: q[k] for k in KEEP} for q in self.Q.q]}

    # ---------- saving (25 Dec): a killed server can be continued, a full disk is told ----------
    def _save_questions(self):
        if self.recorder:                                # first this one: it never knows less than questions.json and the voice file
            try:
                self.recorder.write_progress({"session_id": self.session_id, "duration_s": round(self.elapsed()), "ended_because": "the server stopped during the interview",
                                              "bot_voice": self.bot_voice, "transcript": list(self.turns), "custom": self.Q.view()})
            except OSError as e:
                self.save_failed = True
                self._note("save_unfinished_error", type(e).__name__)
        super()._save_questions()

    def _check_storage(self):
        """After every answer: could it be saved, and is there room for more?  If not: save what we have, tell the person, stop."""
        if self.done or self._ending_now or not (self.save_failed or not storage.room(self.recorder.dir, running=True)):
            return
        self.stop_reason = storage.STOPPED
        print("storage: an interview was stopped, the disk is (almost) full", flush=True)
        asyncio.ensure_future(self._finish())

    async def _save_progress(self, n, seconds):
        await super()._save_progress(n, seconds)
        self._check_storage()

    async def pause(self):
        saved = await super().pause()
        self._check_storage()
        return saved

    def finish_recording(self, summary=None):
        meta = super().finish_recording(summary)
        if meta is None and self.recorder:
            self.stop_reason = storage.STOPPED
        return meta

    def saved_info(self, meta=None):
        info = super().saved_info(meta)
        if not info["ok"] and self.recorder and self.recorder.saved_s:      # the end could not be saved, but the answers before it were
            info.update(ok=True, person_seconds=self.recorder.saved_s)
        return info

    async def start(self):
        if not self.saved:
            return await super().start()
        step = self.Q.back()                             # the same order, voice and question as before
        self.greeting = f"{self.Q.line['back']} {step['say']}"
        self._begin_reading()
        await self._say({**step, "say": self.greeting, "do": f"The conversation goes on after a break. Say this, word for word, and nothing else:\n{self.greeting}"}, "custom greeting")
        self._watch_it()
        return {"said": self.greeting, "stats": self.stats(), "lang": self.lang, "continued": True}


def continue_problem(folder):
    """Can this custom interview go on?  -> what is wrong, or None."""
    try:
        d = json.loads((folder / "questions.json").read_text(encoding="utf-8"))
        assert enabled() and d["fixed_questions"] and len(d["resume"]) == len(d["questions"])
    except (OSError, ValueError, KeyError, AssertionError):
        return "This interview cannot be continued. Please start a new one."
    return None if any(x["status"] is None for x in d["resume"]) else "This interview is complete. Please start a new one."


# ---------- the files for the professor ----------
def questions_txt(d):
    out = ["QUESTIONS OF THE CUSTOM MODE: A FRIENDLY CHAT ABOUT A TRIP", "",
           f"There are {len(d['questions'])} questions. Each conversation asks {d['how_many']} of them, chosen at random and in a random order.",
           "The easier version is used once, only if the person does not know or does not understand.", ""]
    for q in d["questions"]:
        out += [f"QUESTION {q['id']}"] + [f"  {n:<8} {q[l]['text']}\n  {'easier:':<8} {q[l]['easier']}" for l, n in (("en", "English"), ("hi", "Hindi"), ("bn", "Bengali"))] + [""]
    out += ["", "FIXED LINES", ""]
    for k in LINES:
        out += [k.replace("_", " ").upper()] + [f"  {n:<8} {d['lines'][k][l]}" for l, n in (("en", "English"), ("hi", "Hindi"), ("bn", "Bengali"))] + [""]
    return "\n".join(out)


def situations(d, lang):
    """What our program really tells Gemini, made by running the rules."""
    it = [{"id": q["id"], "original": q["en"]["text"], "text": q[lang]["text"], "easy": q[lang]["easier"]} for q in d["questions"][:2]]
    def after(*reports):
        q = FixedQuestions(it, lang, d["lines"]); q.first()
        for r in reports:
            step = q.report(*r) if isinstance(r, tuple) else r(q)
        return step["do"]
    return [("The person answered: next question", after(("answered",))), ("Does not know or understand: the easier version, once", after(("does_not_know",))),
            ("Still does not know: go on", after(("does_not_know",), ("does_not_know",))), ("Does not want to answer: go on", after(("refuses",))),
            ("Talks about something else: ask again (at most 3 times in all)", after(("not_an_answer",))), ("Asks to repeat", after(("asks_to_repeat",))),
            ("Asks something", after(("asks_something",))), ("Asks for another language", after(("asks_other_language",))),
            ("Taps Next question", after(lambda q: q.skip())), ("A long silence", after(lambda q: q.remind())), ("After Pause", after(lambda q: q.back())),
            ("Wants to stop early: asked once", after(("wants_to_end",))), ("Confirms that they want to stop", after(("wants_to_end",), ("wants_to_end",))),
            ("The last question is answered: goodbye", after(("answered",), ("answered",)))]


def prompt_txt(d, draft):
    bar = "=" * 70
    out = ["THE PROMPT OF THE CUSTOM MODE", "Status: " + ("DRAFT (the build is not finished)" if draft else "final, as used by the app"), "",
           "HOW IT WORKS, IN SIMPLE WORDS", "",
           "1. Gemini is the voice. It listens and speaks, but it does not decide what is asked.",
           "2. Our program chooses the questions and their random order. Gemini gets one question at a time and never sees the list.",
           "3. After each reply Gemini first reports what kind of reply it was (answered, does not know, does not want to answer ...).",
           "4. Our program then tells Gemini what to say next. Gemini may add one short, friendly reaction before the question.",
           "5. The prompt (part 1) sets the tone and the rules. The report form (part 2) is what Gemini fills in after each reply.",
           "   The instructions (part 3) are what our program sends at each step.", "",
           "The prompt is written in English because Gemini follows English instructions well. The conversation itself is in Hindi or Bengali.", "",
           bar, "PART 1: THE PROMPT (exact text; here for Hindi)", bar, "", PROMPT.format(lang="Hindi") + HINDI_EXTRA, "",
           "Added only for the male voice in Hindi:", MALE_HINDI.strip(), "",
           'In Bengali the word "Hindi" is replaced by "Bengali", and the two Hindi parts at the end are left out.', "",
           bar, "PART 2: WHAT GEMINI REPORTS AFTER EACH REPLY", bar, ""]
    for f in TOOL.function_declarations:
        out += [f"Function: {f.name}", f"  {f.description}", ""]
        for name, s in f.parameters.properties.items():
            out += [f"  {name}" + (f"  (one of: {', '.join(s.enum)})" if s.enum else ""), f"      {s.description}", ""]
    out += [bar, "PART 3: WHAT OUR PROGRAM TELLS GEMINI AT EACH STEP (examples with questions 1 and 2)", bar, "",
            f'Every answer to a report begins with: "{AGAIN.strip()}"', f'Every message our program sends by itself begins with: "{NOTE.strip()}"', ""]
    out += ["At the start:", f"The conversation starts now. Say this greeting and the CURRENT QUESTION, word for word, and nothing else:\n{d['lines']['greeting']['hi']} {d['questions'][0]['hi']['text']}", ""]
    for title, do in situations(d, "hi"):
        out += [f"{title}:", do, ""]
    out += ["Somebody is in danger: Gemini says only this line, and the question stays open.", f"  Hindi:   {EMERGENCY_LINE_HI}", f"  Bengali: {EMERGENCY_LINE}", ""]
    return "\n".join(out)


HOW_TO = """HOW TO CHANGE THE QUESTIONS

All questions, easier versions and fixed lines are in ONE file of the project:
  interview/fixed_questions.json

1. The professor edits QUESTIONS.txt and sends it back.
2. LAPTOP: open interview/fixed_questions.json in a text editor (VS Code is good).
3. Change the same text there. "text" is the question, "easier" is the easier version;
   "en" is English, "hi" is Hindi, "bn" is Bengali. If the meaning changes, change all three languages.
   Keep the quotation marks and commas as they are.
4. How many questions are asked: change the number after "how_many_to_ask" (now {n}; from 1 to {all}).
5. To add a question, copy a whole block {{ "id": ... }}, give it a new number and put a comma between the blocks.
   To remove one, delete its whole block. Never use a number twice.
   "how_many_to_ask" can never be more than the number of questions in the file: change it too.
6. To save time, you can give Claude Code the edited QUESTIONS.txt and say:
   "Update interview/fixed_questions.json from this file, run the check and the tests."
7. LAPTOP: open the Terminal and go to the project folder:
     cd {folder}
   Run the check. It says what is wrong, if anything, and writes these three files again:
     {python} -m interview.fixed_questions ~/Desktop/Custom_mode_for_professor
8. LAPTOP: run the tests:
     ./run_tests.sh {python}
9. Start one conversation in Hindi and one in Bengali and listen to the changed questions.

The next conversation uses the new questions; no restart is needed. Conversations that were started before keep their old questions.

To change the tone or the rules: the prompt is the text PROMPT in interview/fixed_questions.py. Restart the app after changing it.
Do not edit CUSTOM_MODE_PROMPT.txt or QUESTIONS.txt and expect the app to change: they are only copies.
"""


def main():
    draft = "draft" in sys.argv
    args = [a for a in sys.argv[1:] if a != "draft"]
    try:
        d = load()
    except BadFile as e:
        sys.exit(f"NOT OK: {FILE.name}: {e}")
    print(f"OK: {len(d['questions'])} questions, {d['how_many']} are asked in each conversation")
    if args:
        out = Path(args[0]).expanduser()
        out.mkdir(parents=True, exist_ok=True)
        for name, text in (("QUESTIONS.txt", questions_txt(d)), ("CUSTOM_MODE_PROMPT.txt", prompt_txt(d, draft)), ("HOW_TO_CHANGE.txt", HOW_TO.format(n=d["how_many"], all=len(d["questions"]), folder=FILE.parent.parent, python=os.path.relpath(sys.executable, FILE.parent.parent)))):
            (out / name).write_text(text + "\n", encoding="utf-8-sig")      # the mark lets every Windows show Hindi
            print("written:", out / name)


if __name__ == "__main__":
    main()
