"""
Custom mode on the live conversation: THE QUESTION MANAGER (24 Dec).  Pure logic: no Gemini, no network, no files.

Gemini only talks and reports what the person's last message was (answered, partly answered ...).  This class decides what
happens next.  A question leaves "current" in exactly one place, _close(), so nothing can skip or repeat one by accident.

    q = Questions([{"original", "text", "easy"}, ...], "bn")      text = what is asked, easy = the easier version
    q.first()                       -> the first step
    q.report("answered", ...)       -> the next step after a message of the person
    q.skip() / q.no_report() / q.remind() / q.back() / q.bye() -> a step for everything else

A step: {"kind", "q" (number of the question it is about, from 0, or None), "say" (words that must be said exactly, or None),
"do" (the instruction for Gemini; the exact words always stand alone on its last line, without any marks around them)}.
"""
MAX_TRIES = 3             # a question is asked at most this often
MAX_EXTRA = 5             # "please repeat", questions back, noise: not counted as tries, but not for ever either
REPORTS = {
    "answered": "every part of the CURRENT QUESTION is answered, also if the answer is short",
    "partly_answered": "a part of the CURRENT QUESTION is still open",
    "not_an_answer": "they talk about something else",
    "does_not_know": "they say they do not know",
    "does_not_understand": "they do not understand the question",
    "refuses": "they do not want to answer it",
    "asks_to_repeat": "they did not hear it, or ask you to say it again",
    "asks_something": "they ask you a question, or greet you",
    "asks_other_language": "they ask to speak another language (answering in another language is NOT this)",
    "wants_to_end": "they want to end the conversation, also as the reply to 'end or continue?'",
    "wants_to_continue": "the reply to 'end or continue?': they want to go on",
}
STATUSES = ("answered", "partly answered", "did not know", "refused", "skipped", "no clear answer")
ANSWER_WORDS = ("answered", "partly_answered", "no_report", "unfinished")      # what counts as (a part of) the answer
CHECK = {
    "no_report": "the assistant could not judge this answer",
    "unsure": "the assistant was not sure about this answer",
    "no_words": "the person spoke, but the words could not be written down",
    "says_dont_know": "marked as answered, but the words sound like 'I don't know'",
    "unclear": "no clear answer after all tries",
}

_HI = "एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस".split()
_BN = "একটি দুটি তিনটি চারটি পাঁচটি ছয়টি সাতটি আটটি নয়টি দশটি এগারোটি বারোটি তেরোটি চোদ্দটি পনেরোটি ষোলোটি সতেরোটি আঠারোটি উনিশটি কুড়িটি".split()
LINES = {
    "bn": {"end": "সব প্রশ্ন শেষ হয়েছে। আপনি কি কথা এখানেই শেষ করতে চান, না আরও কিছুক্ষণ কথা বলতে চান?",
           "end_again": "ঠিক বোঝা গেল না। কথা কি এখানেই শেষ করব, না আরও কিছুক্ষণ কথা বলব?",
           "bye": "আপনার সময় দেওয়ার জন্য অনেক ধন্যবাদ। ভালো থাকবেন।",
           "think": "কোনো তাড়া নেই, ভেবে বলুন।", "back": "আবার শুরু করি।",
           "language": "এই সাক্ষাৎকার বাংলায় হচ্ছে। ভাষা বদলাতে হলে নতুন সাক্ষাৎকার শুরু করতে হবে।"},
    "hi": {"end": "सारे सवाल पूरे हो गए। आप बातचीत यहीं ख़त्म करना चाहेंगे, या थोड़ी देर और बात करना चाहेंगे?",
           "end_again": "ठीक से समझ नहीं आया। बातचीत यहीं ख़त्म करें, या थोड़ी देर और बात करें?",
           "bye": "आपका समय देने के लिए बहुत-बहुत धन्यवाद। अपना ख़याल रखिए।",
           "think": "कोई जल्दी नहीं है, आराम से सोचकर बताइए।", "back": "चलिए, फिर से शुरू करते हैं।",
           "language": "यह इंटरव्यू हिन्दी में है। भाषा बदलने के लिए नया इंटरव्यू शुरू करना होगा।"}}
CAPTIONS = {              # the same lines for observers: no translation needed for them
    "end": ("सारे सवाल पूरे हो गए। आप बातचीत यहीं ख़त्म करना चाहेंगे, या थोड़ी देर और बात करना चाहेंगे?", "All the questions are done. Would you like to end the conversation here, or talk a little longer?"),
    "end_again": ("ठीक से समझ नहीं आया। बातचीत यहीं ख़त्म करें, या थोड़ी देर और बात करें?", "That was not clear. Shall we end here, or talk a little longer?"),
    "bye": ("आपका समय देने के लिए बहुत-बहुत धन्यवाद। अपना ख़याल रखिए।", "Thank you very much for your time. Take care."),
    "think": ("कोई जल्दी नहीं है, आराम से सोचकर बताइए।", "There is no hurry, take your time."),
    "back": ("चलिए, फिर से शुरू करते हैं।", "Let's go on."),
    "language": ("यह इंटरव्यू हिन्दी में है। भाषा बदलने के लिए नया इंटरव्यू शुरू करना होगा।", "This interview is in Bengali. To change the language, a new interview must be started.")}


def greeting(n, lang):
    if lang == "hi":
        ask = "आपसे एक सवाल पूछा जाएगा" if n == 1 else f"आपसे {_HI[n - 1]} सवाल पूछे जाएँगे"
        return f"नमस्ते! {ask}। इसमें कोई सही या ग़लत जवाब नहीं है, अपने तरीक़े से बताइए। हमारी बातचीत रिकॉर्ड की जा रही है।"
    return f"নমস্কার! আপনাকে {_BN[n - 1]} প্রশ্ন করা হবে। এখানে কোনো ঠিক বা ভুল উত্তর নেই, নিজের মতো করে বলুন। আমাদের কথাবার্তা রেকর্ড করা হচ্ছে।"


def early(n, lang):
    """An early goodbye: how many questions are left, then the same choice as at the end."""
    if lang == "hi":
        left = "अभी एक सवाल बाकी है" if n == 1 else f"अभी {_HI[n - 1]} सवाल बाकी हैं"
        return f"{left}। आप बातचीत यहीं ख़त्म करना चाहेंगे, या आगे बढ़ना चाहेंगे?"
    return f"আর {_BN[n - 1]} প্রশ্ন বাকি আছে। আপনি কি কথা এখানেই শেষ করতে চান, না চালিয়ে যেতে চান?"


def fixed_captions():
    out = {LINES[l][k]: {"hi": hi, "en": en if (l, k) != ("hi", "language") else en.replace("Bengali", "Hindi")}
           for k, (hi, en) in CAPTIONS.items() for l in LINES}
    for n in range(1, 21):
        s = "" if n == 1 else "s"
        for l in LINES:
            out[greeting(n, l)] = {"hi": greeting(n, "hi"), "en": f"Hello! You will be asked {n} question{s}. There is no right or wrong answer, say it in your own way. Our conversation is being recorded."}
            out[early(n, l)] = {"hi": early(n, "hi"), "en": f"There {'is' if n == 1 else 'are'} {n} question{s} left. Would you like to end here, or go on?"}
    return out


class Questions:
    def __init__(self, items, lang):
        self.lang, self.line = lang, LINES[lang]
        self.q = [{"original": x["original"], "text": x["text"], "easy": x["easy"], "status": None, "tries": 0, "extra": 0,
                   "part": False, "easy_used": False, "unsure": 0, "said": [], "check": []} for x in items]
        self.i, self.phase = 0, "ask"          # ask -> (early: "end or continue?" with questions left) -> end -> free / bye
        self.unasked = False                   # 25 Dec: "shall we end here?" came before the current question was ever asked (set in fixed_questions.py)
        self.unclear = 0                       # unclear or silent replies to "end or continue?"

    # ---------- steps ----------
    def _step(self, kind, do, say):
        return {"kind": kind, "q": self.i if self.phase in ("ask", "early") else None, "say": say, "do": f"{do}\n{say}"}

    def first(self):
        self.q[0]["tries"] = 1
        return self._step("question", "Ask this CURRENT QUESTION, word for word, and nothing else:", self.q[0]["text"])

    def _again(self, lead, easy=False, count=True, kind="again"):
        """The current question once more: the approved words, or the approved easier words."""
        q = self.q[self.i]
        if count:
            q["tries"] += 1
        q["easy_used"] = q["easy_used"] or easy
        return self._step("easier" if easy else kind, f"{lead} ask the CURRENT QUESTION {'in these easier words' if easy else 'again'}, word for word, and nothing else:", q["easy"] if easy else q["text"])

    def _close(self, status, lead, check=None):
        """THE ONLY PLACE where a question ends.  -> the step that asks the next one, or "end or continue?"."""
        q = self.q[self.i]
        q["status"] = "partly answered" if q["part"] and status in ("did not know", "refused", "no clear answer") else status
        if status == "no clear answer" and not check:
            check = "unclear"
        if check and check not in q["check"]:
            q["check"].append(check)
        self.i, self.phase, self.unclear, self.unasked = self.i + 1, "ask", 0, False
        if self.i < len(self.q):
            self.q[self.i]["tries"] = 1
            return self._step("question", f"{lead} ask this new CURRENT QUESTION, word for word, and nothing else:", self.q[self.i]["text"])
        self.phase = "end"
        return self._step("end", f"{lead} say this, word for word, and nothing else:", self.line["end"])

    def bye(self, lead=""):
        self.phase = "bye"
        return self._step("bye", f"{lead}Say this, word for word, and nothing else:", self.line["bye"])

    # ---------- the person said something ----------
    REACT = "React to what they said in one short, warm sentence (no question, no advice, no new fact). Then"
    FINE = "Say kindly, in a few words, that this is fine. Then"

    def report(self, result, goodbye=False, missing="", sure=True, heard_question=True, words=True):
        """heard_question: False = the person spoke before our question was out: this message is no answer to it.
        words: False = nothing could be written down (noise): only a real answer counts then."""
        if self.phase == "bye":
            return self.bye()
        if self.phase in ("early", "end"):
            return self._ending(result, goodbye, missing, sure, words)
        q = self.q[self.i]
        if not heard_question and not goodbye and result != "wants_to_end":
            return self._again("Say in a few words that you heard them. Then", count=False)
        if goodbye or result == "wants_to_end":
            if result == "answered":                         # "... and that's all, bye"
                step = self._close("answered", self.REACT, None if sure else "unsure")
                if self.phase == "end":
                    return self.bye("React in a few words. ")
            self.phase = "early"
            return self._step("early", "Say this, word for word, and nothing else:", early(len(self.q) - self.i, self.lang))
        if not sure:
            q["unsure"] += 1
        if result == "answered":
            return self._close("answered", self.REACT, "unsure" if q["unsure"] else None)
        if result == "partly_answered":
            q["part"] = True
            if q["tries"] >= MAX_TRIES:
                return self._close("partly answered", self.REACT)
            q["tries"] += 1
            part = " ".join(str(missing or "").split())[:80] or "the rest"
            return {"kind": "missing", "q": self.i, "say": None, "do": f"React in a few words. Then ask ONLY for the part that is still open ({part}), in one short "
                    "question of your own. Do not suggest an answer. The CURRENT QUESTION stays the same; do not read it out."}
        if result == "refuses":
            return self._close("refused", self.FINE)
        if not words or result in ("asks_to_repeat", "asks_something", "asks_other_language", "wants_to_continue"):
            q["extra"] += 1
            if q["extra"] > MAX_EXTRA and q["tries"] >= MAX_TRIES:
                return self._close("no clear answer", self.FINE)
            count = q["extra"] > MAX_EXTRA                   # asked again and again: from here on it counts
            if result == "asks_other_language":
                return self._again(f"Say exactly: {self.line['language']} Then", count=count)
            if result == "asks_something" and words:
                return self._again("Reply in one short sentence. Then", count=count)
            return self._again("Without any other words,", count=count)
        if q["tries"] >= MAX_TRIES or (q["part"] and result == "does_not_know") or (q["easy_used"] and result == "does_not_know"):
            return self._close({"does_not_know": "did not know"}.get(result, "no clear answer"), self.FINE)
        if result in ("does_not_know", "does_not_understand"):
            return self._again("Say kindly, in a few words, that this is no problem. Then", easy=True)
        return self._again("Reply in one short sentence. Then", easy=q["tries"] >= 2)      # about something else

    def _ending(self, result, goodbye, missing, sure, words):
        """The reply to "end or continue?"."""
        if result == "wants_to_end" or goodbye:
            return self.bye("React in a few words. ")
        if result == "wants_to_continue":
            return self._go_on()
        if self.unasked and words and result in ("answered", "partly_answered", "does_not_know", "refuses"):
            return self._go_on()                             # no answer to a question they never heard: ask it now
        if self.phase == "early" and words and result in ("answered", "partly_answered", "does_not_know", "refuses"):
            self.phase = "ask"                               # they simply went on with the question
            return self.report(result, False, missing, sure)
        return self.silent_at_end()

    def _go_on(self):
        self.unclear = 0
        if self.unasked:
            self.phase, self.unasked = "ask", False
            return self._step("question", "React in a few words. Then ask this new CURRENT QUESTION, word for word, and nothing else:", self.q[self.i]["text"])
        if self.phase == "early":
            self.phase = "ask"
            return self._again("Say in a few words that you are glad. Then", count=False)
        self.phase = "free"
        return {"kind": "free", "q": None, "say": None, "do": ""}        # custom_live.py fills in a topic

    def silent_at_end(self):
        """Unclear or silent: ask once more, then goodbye."""
        self.unclear += 1
        if self.unclear > 1:
            return self.bye()
        return self._step("end_again", "Say this, word for word, and nothing else:", self.line["end_again"])

    # ---------- everything else ----------
    def skip(self, unjudged=False):
        """The Next question button.  unjudged: they had answered, but no report came."""
        if self.phase not in ("ask", "early"):
            return None
        if self.unasked:                                     # pressed at "end or continue?": the question they have not heard yet
            return self._go_on()
        lead = "Say in a few words that you go on to the next question. Then" if self.i + 1 < len(self.q) else "Without any other words,"
        return self._close("no clear answer" if unjudged else "skipped", lead, "no_report" if unjudged else None)

    def no_report(self):
        """Gemini did not report, not even when asked: keep what we have and go on."""
        if self.phase != "ask":
            return self.silent_at_end()
        return self._close("no clear answer", "Say thank you in a few words. Then", "no_report")

    def remind(self):
        """A long silence: one gentle reminder, not a try."""
        return self._again(f"Say exactly: {self.line['think']} Then", count=False, kind="remind")

    def back(self, lead=True):
        """After Pause or a new connection: the open question again, not a try."""
        if self.phase == "bye":
            return self.bye()
        if self.phase in ("early", "end"):
            text = self.line["end"] if self.phase == "end" else early(len(self.q) - self.i, self.lang)
            return self._step("back", "Say this, word for word, and nothing else:", text)
        q = self.q[self.i]
        return self._again(f"Say exactly: {self.line['back']} Then" if lead else "Without any other words,", easy=q["easy_used"], count=False, kind="back")

    # ---------- the person's own words ----------
    def about(self):
        """Which question the person's words belong to now, or None."""
        return self.i if self.phase in ("ask", "early") and not self.unasked else None

    def add_words(self, i, turn, words, result):
        if i is None or not 0 <= i < len(self.q):
            return
        words = " ".join((words or "").split())
        q = self.q[i]
        q["said"] = [x for x in q["said"] if x["turn"] != turn or turn is None] + [{"turn": turn, "words": words, "report": result}]
        self._look_at(q)

    def replace_words(self, turn, words):
        """A second, better transcription of the same message."""
        for q in self.q:
            for x in q["said"]:
                if x["turn"] == turn:
                    x["words"] = " ".join((words or "").split())
                    self._look_at(q)

    def _look_at(self, q):
        q["check"] = [c for c in q["check"] if c != "no_words"]
        if any(x["report"] in ANSWER_WORDS and not x["words"] for x in q["said"]):
            q["check"].append("no_words")

    def mark(self, i, reason):
        if i is not None and 0 <= i < len(self.q) and reason not in self.q[i]["check"]:
            self.q[i]["check"].append(reason)

    # ---------- what others may see ----------
    def answer_of(self, q):
        """The person's exact words for this question, in the order spoken ("" = none)."""
        said = [x["words"] for x in q["said"] if x["report"] in ANSWER_WORDS and x["words"]]
        return " ".join(said)

    def other_words(self, q):
        return " / ".join(x["words"] for x in q["said"] if x["report"] not in ANSWER_WORDS and x["words"])

    def view(self):
        return {"n": min(self.i + 1, len(self.q)), "of": len(self.q), "phase": self.phase,
                "questions": [{"original": q["original"], "asked": q["text"], "easier": q["easy"], "easier_used": q["easy_used"],
                               "status": q["status"] or "not answered", "answer": self.answer_of(q), "other_words": self.other_words(q),
                               "times_asked": q["tries"], "please_check": [CHECK[c] for c in q["check"]], "said": q["said"]} for q in self.q]}

    def as_text(self, sid):
        """questions_and_answers.txt"""
        v = self.view()["questions"]
        count = {s: sum(q["status"] == s for q in v) for s in (*STATUSES, "not answered")}
        out = [f"Interview {sid}", f"Language: {'Hindi' if self.lang == 'hi' else 'Bengali'}",
               f"Questions: {len(v)} (" + ", ".join(f"{s}: {n}" for s, n in count.items() if n) + ")",
               "The answers are the person's own words, as written down by the speech recogniser.", ""]
        for i, q in enumerate(v):
            out.append(f"{i + 1}. {q['original']}")
            if q["asked"] != q["original"]:
                out.append(f"   Asked as:       {q['asked']}")
            out.append(f"   Easier version: {q['easier']}{'' if q['easier_used'] else ' (not used)'}")
            out.append(f"   Status:         {q['status']}")
            out += [f"   PLEASE CHECK:   {c}" for c in q["please_check"]]
            out.append(f"   Answer:         {q['answer'] or '(none)'}")
            if q["other_words"]:
                out.append(f"   Also said:      {q['other_words']}")
            out.append("")
        return "\r\n".join(out)
