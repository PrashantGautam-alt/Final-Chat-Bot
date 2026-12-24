"""
Custom mode (23 Dec).  Fake Gemini (no key, no quota), fictional answers, temporary folder.
  .venv/bin/python -m interview.test_custom
"""
import contextlib, io, json, os, random, unittest

os.environ.update(CHATBOT_CUSTOM="1", CHATBOT_LOCATION="1", CHATBOT_CUSTOM_SKIP="1")
from starlette.testclient import TestClient                          # noqa: E402

from interview import custom, custom_llm as cl, location, session, web  # noqa: E402
from interview.fake_gemini import Page, Sandbox, quiet, read_wav, tone, wav_bytes  # noqa: E402

QS = ["What work do you do?", "Since when?", "How many people work with you?"]


def yes(answer, *quotes, **k):
    return {"reply_type": "answer", "answered": True, "answer": answer, "quotes": list(quotes) or [answer], **k}


def more(follow_up="Which work exactly?", kind="partial", **k):
    return {"reply_type": kind, "answered": False, "missing": "details", "follow_up": follow_up, **k}


class QuoteCheck(unittest.TestCase):
    """Change A: the proof must accept real answers whatever their writing, and never trap anybody."""
    def test_real_answers_are_accepted(self):
        for answer, quotes, replies in [
            ("yes", ["Yes"], ["yes"]), ("Yes.", ["YES!"], ["  yes "]), ("5", ["5"], ["5"]), ("5", ["5"], ["५"]), ("no", ["No"], ["no, never"]),
            ("हाँ", ["हाँ"], ["हां।"]), ("चाय की दुकान", ["चाय की दुकान चलाता हूँ"], ["मैं चाय की दुकान चलाता हूं"]),
            ("फ़ोन की दुकान", ["फ़ोन की दुकान"], ["मेरी फोन की दुकान है"]),                                     # nukta: two spellings
            ("Tea stall", ["tea   stall,"], ["I run a TEA-STALL"]),
            ("main teacher hoon", ["main teacher hoon"], ["Haan, main TEACHER hoon 5 saal se"]),                # Hinglish
            ("मैं school में teacher हूँ", ["school में teacher हूँ"], ["मैं School में Teacher हूं"]),            # mixed scripts
            ("Runs a tea stall since 2010", ["I run a tea stall", "since 2010"], ["I run a tea stall", "since 2010 I think"]),   # two replies
            ("tea stall near station", ["tea stall near station"], ["a tea stall", "near station"]),             # quote across replies
            ("café", ["cafe\u0301"], ["caf\u00e9"])]:                                                            # Unicode form
            self.assertTrue(cl.proven(answer, quotes, replies), (answer, quotes, replies))

    def test_invented_answers_are_not(self):
        for answer, quotes, replies in [
            ("doctor", ["I am a doctor"], ["I run a tea stall"]), ("5", ["5"], ["15"]), ("no", ["no"], ["I know him"]),
            ("tea stall since 1990", ["tea stall"], ["I run a tea stall"]), ("x", [], ["x"]), ("x", [""], ["x"]), ("x", ["!!"], ["x"])]:
            self.assertFalse(cl.proven(answer, quotes, replies), (answer, quotes, replies))

    def test_failed_proof_asks_the_person(self):
        v = cl.judge(yes("doctor", "I am a doctor"), "q", ["I run a tea stall"], {}, "en")
        self.assertEqual((v["verdict"], v["answer"]), ("confirm", "doctor"))

    def test_unusable_output_is_refused(self):
        for raw in ({}, {"answered": "yes", "reply_type": "answer"}, {"answered": True, "reply_type": "answer"}, {"answered": True, "reply_type": "next"},
                    {"answered": 1, "reply_type": "answer", "answer": "x"}, {"answered": True, "reply_type": "answer", "answer": 5}):
            with self.assertRaises(ValueError):
                cl.judge(raw, "q", ["x"], {}, "en")

    def test_dont_know_is_never_an_answer(self):
        for t in ("I don't know", "i dont know.", "No idea!", "पता नहीं", "मुझे नहीं पता।", "pata nahi", "Mujhe pata nahin", "nahi maloom", "mujhe nahi pata hai"):
            self.assertEqual(cl.judge(yes(t, t), "q", [t], {}, "en")["verdict"], "more", t)
        self.assertEqual(cl.judge(yes("x", "x", ) | {"reply_type": "off_topic"}, "q", ["x"], {}, "en")["verdict"], "more")

    def test_follow_up_is_never_empty_or_repeated(self):
        for lang in ("en", "hi"):
            a = cl.judge(more(""), "Q?", ["x"], {}, lang)["follow_up"]
            b = cl.judge(more(a), "Q?", ["x"], {}, lang, [a])["follow_up"]
            self.assertTrue(a and b and a != b and "Q?" in a and "Q?" in b)


class Machine(unittest.TestCase):
    """The rule that only our code moves on, tried with random and hostile model output."""
    def test_random_walk(self):
        rnd = random.Random(7)
        for _ in range(300):
            it = custom.CustomInterview.new("a" * 12, QS, "en", "t")
            for _ in range(40):
                before, cur, state = [q["status"] for q in it.d["questions"]], it.q, it.state
                if state in ("review", "saved"):
                    break
                step = rnd.choice(["more", "bad", "answered", "confirm", "reject", "skip", "retry"])
                try:
                    if step in ("more", "bad", "answered"):
                        it.reply("tea")
                        if step == "bad":
                            it.judge_failed()
                        else:
                            it.judged(cl.judge(yes("tea") if step == "answered" else more(kind=rnd.choice(["partial", "off_topic", "dont_know"])),
                                               "q", ["tea"], {}, "en"))
                    elif step == "retry":
                        it.retry(); it.judge_failed()
                    else:
                        getattr(it, step)(*(["mine"] if step == "confirm" else []))
                except custom.Refused:
                    self.assertEqual(before, [q["status"] for q in it.d["questions"]]); continue
                after = [q["status"] for q in it.d["questions"]]
                self.assertLessEqual(sum(a != b for a, b in zip(before, after)), 1)
                if step not in ("answered", "confirm", "skip"):
                    self.assertIs(it.q, cur)             # nothing else ever moves on
                done = [s != "pending" for s in after]
                self.assertEqual(done, sorted(done, reverse=True))   # strictly in order


class Api(unittest.TestCase):
    def setUp(self):
        os.environ.update(CHATBOT_CUSTOM="1", CHATBOT_LOCATION="1", CHATBOT_CUSTOM_SKIP="1")
        self.box = Sandbox().__enter__(); self.addCleanup(self.box.__exit__)
        old, session.BACKOFF = session.BACKOFF, []       # failed calls: no waiting between tries
        self.addCleanup(setattr, session, "BACKOFF", old)
        custom.CLIENTS.clear(); custom.LOCKS.clear(); location.OPEN.clear(); web.LIVE["n"] = 0
        self.printed = io.StringIO()
        r = contextlib.redirect_stdout(self.printed); r.__enter__(); self.addCleanup(r.__exit__, None, None, None)
        self.client = TestClient(web.app, raise_server_exceptions=False).__enter__(); self.addCleanup(self.client.__exit__, None, None, None)

    def start(self, qs=QS, lang="en"):
        r = self.client.post("/api/custom/start", json={"questions": qs, "lang": lang})
        self.assertEqual(r.status_code, 200, r.text)
        self.v = r.json(); self.sid, self.token = self.v["session_id"], self.v["token"]
        self.dir = self.box.out / "sessions_custom" / self.sid
        return self.v

    def do(self, action, model=None, code=200, **body):
        if model is not None:
            self.box.world.answer = lambda c: model
        r = self.client.post(f"/api/custom/{self.sid}/{action}", json={"rev": self.v["rev"], **body}, headers={"x-session-token": self.token})
        self.assertEqual(r.status_code, code, r.text)
        if code == 200:
            self.v = r.json()
        return r.json()

    def get(self, token=None, q=""):
        return self.client.get(f"/api/custom/{self.sid}{q}", headers={"x-session-token": self.token if token is None else token})

    def speak(self, words, seconds=1.0, hz=440):
        self.box.world.answer = lambda c: {"text": words} if isinstance(words, str) else words
        r = self.client.post(f"/api/custom/{self.sid}/voice", content=wav_bytes(tone(seconds, hz)), headers={"x-session-token": self.token})
        self.assertEqual(r.status_code, 200, r.text)
        self.v["rev"] = r.json()["rev"]
        return r.json()

    def saved(self):
        return json.loads((self.dir / "custom.json").read_text(encoding="utf-8"))

    def test_whole_interview(self):
        self.start()
        self.assertEqual((self.v["current"], self.v["messages"][-1]["text"]), ("q1", QS[0]))
        self.do("reply", more("What do you sell?"), text="a shop")
        self.assertEqual((self.v["current"], self.v["messages"][-1]["text"]), ("q1", "What do you sell?"))
        self.do("reply", yes("A tea shop", "a shop", "tea"), text="tea")           # built from two replies
        self.assertEqual((self.v["current"], self.v["questions"][0]["answer"]), ("q2", "A tea shop"))
        self.do("skip")
        self.do("reply", yes("5"), text="5")
        self.assertEqual(self.v["state"], "review")
        self.do("edit", question="q2", text="2010"); self.do("save")
        s = self.saved()
        self.assertEqual([(q["status"], q["answer"], q["edited_by_user"]) for q in s["questions"]],
                         [("answered", "A tea shop", False), ("answered", "2010", True), ("answered", "5", False)])
        self.assertEqual(s["state"], "saved"); self.do("skip", code=409)

    def test_hundred_bad_replies_never_advance(self):
        self.start()
        kinds = ["dont_know", "off_topic", "partial", "asks_back"]
        for i in range(100):
            self.do("reply", more("", kinds[i % 4]), text=["I don't know", "nice weather", "hm", "what do you mean?"][i % 4])
            self.assertEqual((self.v["state"], self.v["current"]), ("asking", "q1"))
        self.assertEqual(self.v["questions"][0]["status"], "pending")
        self.do("reply", yes("teacher"), text="teacher"); self.assertEqual(self.v["current"], "q2")

    def test_model_errors_keep_reply_and_question(self):
        self.start()
        for bad in (RuntimeError("503 a secret reply"), "not json", "[]", {}, {"answered": True, "next_question": "q3"}, {"answered": "true", "reply_type": "answer"}):
            self.do("reply", bad, text="a secret reply")
            self.assertEqual((self.v["state"], self.v["current"]), ("check_failed", "q1"))
        self.assertEqual(len(self.saved()["questions"][0]["replies"]), 6)
        self.do("retry", yes("a secret reply")); self.assertEqual(self.v["current"], "q2")
        self.assertIn("check_failed", self.printed.getvalue()); self.assertNotIn("secret", self.printed.getvalue())

    def test_dont_know_works_without_the_model(self):
        self.start()
        self.do("reply", RuntimeError("503"), text="I don't know")
        self.assertEqual((self.v["state"], self.v["current"]), ("asking", "q1")); self.assertIn(QS[0], self.v["messages"][-1]["text"])

    def test_model_cannot_choose_the_question(self):
        self.start()
        self.do("reply", {**yes("teacher"), "next_question": "q3", "current": "q3", "status": "done"}, text="teacher")
        self.assertEqual(self.v["current"], "q2")

    def test_invented_answer_goes_to_the_person(self):
        self.start()
        self.do("reply", yes("doctor", "I am a doctor"), text="I help people")
        self.assertEqual((self.v["state"], self.v["proposed"], self.v["current"]), ("confirm", "doctor", "q1"))
        self.do("reject"); self.assertEqual((self.v["state"], self.v["current"]), ("asking", "q1"))
        self.do("reply", yes("doctor", "I am a doctor"), text="I help people")
        self.do("confirm", text="nurse")
        self.assertEqual((self.v["current"], self.v["questions"][0]["answer"], self.v["questions"][0]["edited_by_user"]), ("q2", "nurse", True))

    def test_one_reply_answers_several(self):
        self.start()
        self.do("reply", yes("teacher", also_answers=[{"question_id": "q3", "answer": "4", "quotes": ["with 4 others"]},
                                                      {"question_id": "q2", "answer": "2001", "quotes": ["2001"]},          # invented
                                                      {"question_id": "q9", "answer": "x", "quotes": ["teacher"]}]), text="teacher, with 4 others")
        self.assertEqual((self.v["current"], self.v["state"]), ("q2", "asking"))
        self.do("reply", yes("2015"), text="2015")
        self.assertEqual((self.v["current"], self.v["state"], self.v["proposed"]), ("q3", "confirm", "4"))      # asked, not assumed
        self.do("confirm", text="4"); self.assertEqual(self.v["state"], "review")

    def test_hindi(self):
        self.start(["आप क्या काम करते हैं?", "कब से?"], "hi")
        self.do("reply", more(""), text="पता नहीं")
        self.assertRegex(self.v["messages"][-1]["text"], "[\u0900-\u097f]"); self.assertEqual(self.v["current"], "q1")
        self.do("reply", yes("चाय की दुकान", "चाय की दुकान"), text="मेरी चाय की दुकान है"); self.assertEqual(self.v["current"], "q2")
        self.do("reply", yes("5 साल", "5 saal se"), text="haan 5 saal se"); self.assertEqual(self.v["state"], "review")
        self.assertIn("simple Hindi (Devanagari script)", "\n".join(self.box.world.prompts))

    def test_voice_reply(self):
        self.start()
        a = self.speak("I run a tee stall")
        self.assertEqual((a["transcript"], self.saved()["state"]), ("I run a tee stall", "asking"))              # shown first, not sent
        self.do("reply", yes("I run a tea stall"), text="I run a tea stall", turn=a["turn"])                     # corrected by the person
        r = self.saved()["questions"][0]["replies"][0]
        self.assertEqual((r["by"], r["transcript"], r["sent_text"]), ("voice", "I run a tee stall", "I run a tea stall"))
        self.speak("2010", 0.8, 660)
        self.assertEqual(read_wav(self.dir / "person_16k.wav"), tone(1.0) + quiet(0.5) + tone(0.8, 660))
        self.assertEqual([(v["start_s"], v["end_s"]) for v in self.saved()["voice"]], [(0.0, 1.0), (1.5, 2.3)])

    def test_voice_kept_when_transcription_fails(self):
        self.start()
        self.assertEqual(self.speak(RuntimeError("503"))["transcript"], "")
        self.assertEqual(read_wav(self.dir / "person_16k.wav"), tone(1.0))
        for bad in (wav_bytes(quiet(1)), wav_bytes(tone(0.2)), b"x" * 2000, b""):
            self.assertEqual(self.client.post(f"/api/custom/{self.sid}/voice", content=bad, headers={"x-session-token": self.token}).status_code, 400)
        self.assertEqual(read_wav(self.dir / "person_16k.wav"), tone(1.0))

    def test_dictated_question_is_not_kept(self):
        self.box.world.answer = lambda c: {"text": "What is your name?"}
        r = self.client.post("/api/custom/transcribe", content=wav_bytes(tone(1)))
        self.assertEqual(r.json(), {"text": "What is your name?"})
        self.assertEqual([f for f in self.box.out.rglob("*.wav")], [])

    def test_location_with_custom_voice(self):
        self.start()
        good = {"status": "granted", "latitude": 12.345678, "longitude": 98.765432, "accuracy": 5, "captured_ms": 1798020902000, "consent": True}
        send = lambda: self.client.post("/api/location", json={**good, "session_id": self.sid, "token": self.token})
        self.assertEqual(send().status_code, 404)        # nothing recorded yet: nothing to attach a location to
        self.assertTrue(self.speak("hello")["ask_location"]); self.assertTrue(send().json()["saved"])
        self.assertFalse(self.speak("again")["ask_location"])
        self.do("reply", more(), text="hello")
        self.assertEqual(len(json.loads((self.dir / "location.json").read_text())["captures"]), 1)
        self.do("later"); self.get(q="?resume=1"); self.v = self.get().json()
        self.assertTrue(self.speak("next day")["ask_location"])
        rest = "\n".join(self.box.world.prompts) + self.printed.getvalue() + (self.dir / "custom.json").read_text()
        for v in ("12.34", "98.76", self.sid + '"token'):
            self.assertNotIn(v, rest)

    def test_refresh_restart_and_finish_later(self):
        self.start(); self.do("reply", yes("teacher"), text="teacher"); self.do("later")
        custom.LOCKS.clear(); custom.CLIENTS.clear()     # as after a server restart: only the files are left
        v = self.get(q="?resume=1").json()
        self.assertEqual((v["current"], v["state"], v["saved_for_later"], v["questions"][0]["answer"]), ("q2", "asking", False, "teacher"))
        d = self.saved(); d["state"] = "checking"        # stopped in the middle of a check
        d["questions"][1]["replies"].append({"by": "text", "sent_text": "2010"})
        (self.dir / "custom.json").write_text(json.dumps(d))
        self.v = self.get().json(); self.assertEqual(self.v["state"], "check_failed")
        self.do("retry", yes("2010")); self.assertEqual(self.v["current"], "q3")

    def test_double_tap_and_old_tab(self):
        self.start(); old = self.v["rev"]
        self.do("skip"); now = self.v["rev"]; self.v["rev"] = old
        r = self.do("skip", code=409)
        self.assertEqual((r["view"]["current"], r["view"]["rev"]), ("q2", now))
        self.assertEqual([q["status"] for q in self.saved()["questions"]], ["skipped by user", "pending", "pending"])

    def test_id_alone_is_not_enough(self):
        self.start(); self.speak("hi"); a, tok = self.sid, self.token
        self.start(); other = self.token; self.sid = a
        for t in ("", "x", other):
            self.assertEqual(self.get(token=t).status_code, 404)
            for act in ("reply", "skip", "edit", "save", "later", "voice"):
                self.assertEqual(self.client.post(f"/api/custom/{a}/{act}", json={"rev": 1, "text": "x"}, headers={"x-session-token": t}).status_code, 404)
        self.assertEqual(self.client.get(f"/api/custom/{a}").status_code, 404)
        self.assertNotIn(tok, (self.box.out / "sessions_custom" / a / "custom.json").read_text())
        self.assertNotIn("token_sha256", json.dumps(self.v))
        for p in (f"/api/session/{a}/file/custom.json", f"/api/session/{a}/file/person_16k.wav", f"/api/session/{a}/zip", f"/api/session/{a}/status"):
            self.assertEqual(self.client.get(p).status_code, 404)

    def test_spoken_reactions(self):
        self.start()
        self.do("say", more("And when did you start it?", reaction="Oh nice, a tea stall!"), text="I run a tea stall")
        self.assertEqual((self.v["messages"][-1]["text"], self.v["current"]), ("Oh nice, a tea stall! And when did you start it?", "q1"))
        self.do("say", yes("tea stall since 2015", "tea stall", "2015", reaction="That is a long time!"), text="since 2015")
        self.assertEqual((self.v["messages"][-1]["text"], self.v["current"]), (f"That is a long time! {QS[1]}", "q2"))
        for bad in ("What else?", "x" * 200, "Wow, 40 years!", None, ""):       # a 2nd question, too long, invented number
            self.do("say", more("Which year?" + str(bad)[:3], reaction=bad), text="hm")
            self.assertTrue(self.v["messages"][-1]["text"].startswith("Which year?")); self.assertEqual(self.v["reaction"], "")
        self.do("skip"); self.do("say", yes("5", reaction="Lovely!"), text="5")
        self.assertEqual((self.v["state"], self.v["reaction"]), ("review", "Lovely!"))

    def test_spoken_yes_no(self):
        for lang, y, n in (("en", "Yes, that's right.", "No."), ("hi", "हां जी", "नहीं।")):
            self.start(lang=lang); bad = yes("doctor", "I am a doctor")
            self.do("say", bad, text="I help people"); self.assertEqual(self.v["state"], "confirm")
            self.assertTrue(self.speak(n)["transcript"])                          # the voice is kept here too
            self.do("say", text=n); self.assertEqual((self.v["state"], self.v["current"], self.v["questions"][0]["answer"]), ("asking", "q1", None))
            self.do("say", bad, text="I help people"); self.do("say", text=y)
            self.assertEqual((self.v["current"], self.v["questions"][0]["answer"]), ("q2", "doctor"))
            self.do("say", bad, text="people"); self.do("say", yes("nurse"), text="I am a nurse")     # other words: judged as a reply
            self.assertEqual((self.v["current"], self.v["questions"][1]["answer"]), ("q3", "nurse"))

    def test_skip_setting(self):
        os.environ["CHATBOT_CUSTOM_SKIP"] = "0"
        self.assertFalse(self.start()["allow_skip"]); self.do("skip", code=403)
        self.assertEqual(self.saved()["questions"][0]["status"], "pending")
        self.do("later")

    def test_new_session_is_empty_and_bad_input(self):
        self.start(); self.do("reply", yes("teacher"), text="teacher"); first = self.sid
        v = self.start(["Only one?"]); self.assertNotEqual(first, self.sid)
        self.assertEqual((len(v["questions"]), len(v["messages"]), v["questions"][0]["answer"]), (1, 1, None))
        for qs in ([], ["  "], "x", [5], ["x" * 501], ["q"] * 21, None):
            self.assertEqual(self.client.post("/api/custom/start", json={"questions": qs}).status_code, 400)
        self.do("reply", code=400, text=" "); self.do("reply", code=400, text="x", turn=7); self.do("nonsense", code=404)
        self.assertEqual(self.client.post("/api/custom/start", content=b"nope").status_code, 400)

    def test_danger_line(self):
        self.start()
        r = self.do("reply", more(), text="I am in danger, help me")
        self.assertIn("emergency", r["danger"]); self.assertEqual(self.v["current"], "q1")
        self.assertNotIn("danger", self.do("reply", more(), text="tea"))

    def test_generic_mode_not_disturbed(self):
        """A custom interview and a generic conversation at the same time: separate folders, generic saved as always."""
        self.start(); self.speak("hello")
        self.box.world.answer = type(self.box.world)().answer
        with Page(self.client) as p:
            p.speak(); self.v = self.get().json(); self.do("skip")
            p.until("voice_saved"); p.send(type="end"); p.until("ended")
        self.assertTrue((self.box.out / "sessions" / p.started["session_id"] / "person_16k.wav").is_file())
        self.assertFalse((self.box.out / "sessions" / self.sid).exists())

    def test_flag_off(self):
        self.start(); os.environ["CHATBOT_CUSTOM"] = "0"
        self.assertEqual(self.get().status_code, 404)
        for p in ("start", "transcribe", f"{self.sid}/voice", f"{self.sid}/reply"):
            self.assertEqual(self.client.post(f"/api/custom/{p}", json={"questions": QS}, headers={"x-session-token": self.token}).status_code, 404)
        self.assertEqual(self.client.get("/feature/custom.js").status_code, 404); self.assertNotIn("custom.js", self.client.get("/").text)


if __name__ == "__main__":
    unittest.main(verbosity=1)
