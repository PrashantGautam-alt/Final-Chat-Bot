"""
Custom mode with fixed questions (fixed_questions.py): fake Gemini, no key, no quota.
    python -W ignore -m interview.test_fixed
"""
import contextlib, copy, io, json, os, random, re, tempfile, time, unittest, zipfile
from pathlib import Path
from unittest import mock

os.environ.update(CHATBOT_FIXED_QUESTIONS="1", CHATBOT_VOICE_SWITCH="1")
for k in ("CHATBOT_CUSTOM", "CHATBOT_QUESTIONS_FILE", "CHATBOT_CUSTOM_LIVE"):
    os.environ.pop(k, None)

from fastapi.testclient import TestClient                              # noqa: E402

from interview import custom_live, fixed_questions as fq, handsfree, web                    # noqa: E402
from interview.fake_gemini import HEARD, Page, Sandbox, tone                                # noqa: E402
from interview.question_manager import STATUSES                                             # noqa: E402

DATA = fq.load()


def new(lang="bn", n=3):
    q = fq.FixedQuestions(fq.pick({**DATA, "how_many": n}, lang), lang, DATA["lines"])
    q.first()
    return q


class File(unittest.TestCase):
    def test_the_20_questions(self):
        self.assertEqual([q["id"] for q in DATA["questions"]], list(range(1, 21)))
        for q in DATA["questions"]:
            for l in ("en", "hi", "bn"):
                self.assertTrue(q[l]["text"].endswith("?") and q[l]["text"] != q[l]["easier"], q["id"])
                self.assertIsNone(custom_live._HINT.search(q[l]["easier"]), q["id"])      # no examples, no hints

    def test_all_20_are_asked(self):
        """25 Dec: the project owner's decision; before it was 5."""
        self.assertEqual((DATA["how_many"], sorted(x["id"] for x in fq.pick(DATA, "bn"))), (20, list(range(1, 21))))

    def test_100_random_orders(self):
        for n in (5, 10, 20):
            orders = [[x["id"] for x in fq.pick({**DATA, "how_many": n}, "hi")] for _ in range(100)]
            self.assertTrue(all(len(o) == len(set(o)) == n for o in orders)); self.assertGreater(len({tuple(o) for o in orders}), 95)
            self.assertEqual({i for o in orders for i in o}, set(range(1, 21)))

    def test_mistakes_in_the_file(self):
        raw = json.loads(fq.FILE.read_text(encoding="utf-8"))
        def bad(change):
            d = copy.deepcopy(raw); change(d); f = Path(tempfile.mkdtemp()) / "q.json"; f.write_text(json.dumps(d)); return f
        for c in (lambda d: d.update(how_many_to_ask=0), lambda d: d.update(how_many_to_ask=21), lambda d: d.update(how_many_to_ask="5"), lambda d: d["questions"][3].update(id=1), lambda d: d["questions"][2].pop("hi"),
                  lambda d: d["questions"][2]["hi"].update(text="In English?"), lambda d: d["questions"][2]["bn"].update(easier=raw["questions"][2]["hi"]["text"]), lambda d: d["questions"][0]["en"].update(text=" "),
                  lambda d: d["questions"][0]["hi"].update(text="क्या?\nऔर?"), lambda d: d["lines"].pop("goodbye"), lambda d: d.update(questions=[])):
            with self.assertRaises(fq.BadFile):
                fq.load(bad(c))
        f = Path(tempfile.mkdtemp()) / "q.json"; f.write_text("{ not json"); self.assertRaises(fq.BadFile, fq.load, f)
        self.assertEqual(fq.load(bad(lambda d: (d["questions"].pop(), d.update(how_many_to_ask=19))))["how_many"], 19)      # 19 questions are fine

    def test_professors_files_match_the_app(self):
        q, p = fq.questions_txt(DATA), fq.prompt_txt(DATA, False)
        for x in DATA["questions"]:
            for l in ("en", "hi", "bn"):
                self.assertIn(x[l]["text"], q); self.assertIn(x[l]["easier"], q)
        self.assertIn(fq.PROMPT.format(lang="Hindi"), p); self.assertNotIn("DRAFT", p); self.assertIn("DRAFT", fq.prompt_txt(DATA, True)); self.assertIsNone(re.search("AIza|sk-", q + p))


class Rules(unittest.TestCase):
    def test_any_real_answer_goes_on(self):
        for lang in ("bn", "hi"):
            q = new(lang)
            for r in ("answered", "partly_answered", "answered"):
                s = q.report(r)
            self.assertEqual((s["kind"], s["say"], q.phase, [x["status"] for x in q.q]), ("bye", DATA["lines"]["goodbye"][lang], "bye", ["answered"] * 3))      # no "end or continue?"

    def test_easier_version_once(self):
        for a in ("does_not_know", "does_not_understand"):
            for b in ("does_not_know", "does_not_understand"):
                q = new(); s = q.report(a); self.assertEqual(s["say"], q.q[0]["easy"]); s = q.report(b); self.assertEqual((s["say"], q.q[0]["status"], q.q[0]["tries"]), (q.q[1]["text"], "did not know", 2))

    def test_refuses(self):
        q = new(); self.assertEqual(q.report("refuses")["say"], q.q[1]["text"]); self.assertEqual(q.q[0]["status"], "refused")

    def test_off_topic_three_times_in_all(self):
        q = new(); self.assertEqual([q.report("not_an_answer")["say"] for _ in range(3)], [q.q[0]["text"], q.q[0]["text"], q.q[1]["text"]]); self.assertEqual((q.q[0]["tries"], q.q[0]["status"]), (3, "no clear answer"))

    def test_not_counted(self):
        q = new()
        for r, kw in (("asks_to_repeat", {}), ("asks_something", {}), ("not_an_answer", {"words": False}), ("asks_other_language", {})):
            self.assertEqual(q.report(r, **kw)["say"], q.q[0]["text"])
        q.remind(); q.back(); self.assertEqual((q.i, q.q[0]["tries"]), (0, 1))

    def test_stop_early(self):
        stop, bye = DATA["lines"]["stop_early"]["bn"], DATA["lines"]["goodbye"]["bn"]
        q = new(); self.assertEqual(q.report("not_an_answer", goodbye=True)["say"], stop); self.assertEqual(q.report("wants_to_end")["say"], bye); self.assertTrue(q.open())
        q = new(); q.report("wants_to_end"); s = q.report("wants_to_continue"); self.assertEqual((s["say"], q.phase, q.q[0]["tries"]), (q.q[0]["text"], "ask", 1))
        q = new(); q.report("wants_to_end"); self.assertEqual(q.silent_at_end()["say"], bye)                                      # no reply: save and end
        q = new(); q.report("wants_to_end"); self.assertEqual(q.report("asks_to_repeat")["say"], stop); self.assertEqual(q.report("not_an_answer")["say"], bye)
        q = new(); q.report("wants_to_end"); self.assertEqual(q.report("answered")["say"], q.q[1]["text"])                         # they simply answered
        q = new(); s = q.report("answered", goodbye=True); self.assertEqual((s["say"], q.i), (stop, 1)); self.assertEqual(q.back()["say"], stop)
        q = new(n=1); self.assertEqual(q.report("answered", goodbye=True)["say"], bye)

    def test_any_order_of_events(self):
        rnd = random.Random(2)
        for _ in range(3000):
            n = rnd.randint(1, 20); q = new(rnd.choice(("bn", "hi")), n); steps = 0
            while q.phase != "bye" and steps < 2000:
                steps += 1; before, x = q.i, rnd.random()
                s = q.skip() if x < .05 else q.remind() if x < .1 and q.phase == "ask" else q.back() if x < .15 else q.no_report() if x < .2 else q.report(rnd.choice(list(fq.REPORTS)), rnd.random() < .05, "", rnd.random() < .9, rnd.random() < .9, rnd.random() < .9)
                self.assertIn(q.i - before, (0, 1)); self.assertTrue(s["do"].endswith("\n" + s["say"])); self.assertNotIn(s["kind"], ("free", "end", "missing")); self.assertTrue(all(y["tries"] <= 3 for y in q.q))
            self.assertLess(steps, 2000); self.assertTrue(all(x["status"] in STATUSES for x in q.q[:q.i]) and not any(x["status"] for x in q.q[q.i:]))


class Talk(unittest.TestCase):
    """The whole conversation over /ws_live."""
    def setUp(self):
        self.box = Sandbox().__enter__(); self.addCleanup(self.box.__exit__); self.w = self.box.world; self.client = TestClient(web.app)
        c = contextlib.redirect_stdout(io.StringIO()); c.__enter__(); self.addCleanup(c.__exit__, None, None, None); self.many(3)

    def many(self, n):
        p = mock.patch.object(fq, "load", lambda path=None: {**DATA, "how_many": n}); p.start(); self.addCleanup(p.stop)

    def page(self, lang="bn", **kw):
        return Page(self.client, lang=lang, **({"fixed": True} if "continue" not in kw else {}), **kw)

    def folder(self, p, lang="bn"):
        return self.box.out / ("sessions_hindi" if lang == "hi" else "sessions") / p.started["session_id"]

    def saved(self, p, lang="bn"):
        return json.loads((self.folder(p, lang) / "questions.json").read_text())

    def wait(self, p, lang="bn"):
        for _ in range(100):
            if (self.folder(p, lang) / "session.json").exists():
                break
            time.sleep(.05)
        time.sleep(.3); web.OPEN_SIDS.clear(); web.LIVE["n"] = 0      # the test client cuts the server's own clean-up short (generic mode too); a real reload is in ui_test.mjs

    def reports(self, *rs):
        left, first = [{"category": "none", "result": r} for r in rs], self.w.report
        self.w.report = lambda said: left.pop(0) if left else first(said)

    def test_whole_interview_both_languages_both_voices(self):
        for lang in ("bn", "hi"):
            for bot in ("female", "male"):
                self.setUp(); L = {k: v[lang] for k, v in DATA["lines"].items()}
                with self.page(lang, bot_voice=bot) as p:
                    order = [next(q for q in DATA["questions"] if q["id"] == i) for i in self.saved(p, lang)["order"]]; self.assertEqual(p.started["said"], f"{L['greeting']} {order[0][lang]['text']}"); self.assertEqual((p.started["stats"]["custom"]["n"], p.started["stats"]["custom"]["of"]), (1, 3)); p.until("bot_line")
                    for q in order[1:]:
                        p.speak(); t = p.until("turn"); self.assertEqual(t["said"], q[lang]["text"])
                    p.speak(); e = p.until("ended")
                self.assertTrue(e["saved"]["ok"]); self.assertEqual((e["stop_reason"], self.w.said[-1], len(self.w.said)), ("all questions done", L["goodbye"], 4)); s = self.saved(p, lang)
                self.assertEqual([(q["id"], q["original"], q["status"], q["answer"]) for q in s["questions"]], [(q["id"], q["en"]["text"], "answered", HEARD) for q in order]); self.assertEqual(json.loads((self.folder(p, lang) / "session.json").read_text())["summary"]["bot_voice"], bot)
                self.assertIn("questions_and_answers.txt", " ".join(zipfile.ZipFile(io.BytesIO(self.client.get(f"/api/session/{p.started['session_id']}/zip").content)).namelist()))
                told = " ".join(self.w.said + self.w.prompts); self.assertFalse(any(x in told for x in (handsfree.GREETING, handsfree.GREETING_HI, handsfree.CHANGE_LEAD, handsfree.CHANGE_LEAD_HI, "পাঁচ মিনিট", "पाँच मिनट")))
                others = [q[lang]["text"] for q in DATA["questions"] if q not in order]; self.assertFalse(any(x in told + self.w.configs[0].system_instruction for x in others))

    def test_all_20(self):
        self.many(20)
        with self.page() as p:
            p.until("bot_line")
            for _ in range(19):
                p.speak(); p.until("turn")
            p.speak(); p.until("ended")
        self.assertEqual(sorted(self.saved(p)["order"]), list(range(1, 21))); self.assertEqual({q["status"] for q in self.saved(p)["questions"]}, {"answered"}); self.assertEqual(len(set(self.w.said)), 21)

    def test_long_interview(self):
        """25 Dec: 20 questions may take longer than 20 minutes: at 25 minutes, with a lost Gemini line on the way, every question is still
        asked; after 40 minutes it ends by itself, politely."""
        self.many(20)
        with TestClient(web.app) as self.client, self.page("hi") as p:
            p.until("bot_line"); hf = web.OPEN_SIDS[p.started["session_id"]]["hf"]
            for k in range(20):
                if k == 6:
                    hf.t_start -= 25 * 60
                if k == 10:
                    n = len(self.w.said); p.ws.portal.call(hf.live._drop) if hasattr(p.ws, "portal") else hf.live.q._loop.call_soon_threadsafe(hf.live.q.put_nowait, ConnectionError("1011 test drop")); p.until("question", "bot_line"); time.sleep(.5); self.assertGreater(len(self.w.said), n)
                p.speak(); p.until("turn")
            self.assertEqual(p.until("ended")["stop_reason"], "all questions done")
        self.assertEqual({q["status"] for q in self.saved(p, "hi")["questions"]}, {"answered"})
        with TestClient(web.app) as self.client, self.page("hi") as p:
            p.until("bot_line"); web.OPEN_SIDS[p.started["session_id"]]["hf"].t_start -= 41 * 60; p.speak(); self.assertEqual(p.until("ended")["stop_reason"], "time cap (40 min)")
        self.assertEqual(self.w.said[-1], DATA["lines"]["goodbye"]["hi"])

    def test_skip_all(self):
        with mock.patch.object(handsfree.time, "monotonic", handsfree.time.monotonic), self.page("hi") as p:
            p.until("bot_line")
            for k in range(3):
                time.sleep(1.6 if k else 0); p.send(type="next_question"); self.assertTrue(p.until("next_question")["ok"])
                if k < 2:
                    p.until("bot_line")
            e = p.until("ended")
        self.assertEqual([q["status"] for q in self.saved(p, "hi")["questions"]], ["skipped"] * 3); self.assertEqual((e["stop_reason"], self.w.said[-1]), ("all questions done", DATA["lines"]["goodbye"]["hi"]))

    def test_stop_early_then_continue(self):
        self.reports("answered", "wants_to_end", "wants_to_end")
        with self.page(bot_voice="male") as p:
            p.until("bot_line"); p.speak(); p.until("turn"); p.speak(); self.assertEqual(p.until("turn")["said"], DATA["lines"]["stop_early"]["bn"]); p.speak(); p.until("ended")
        a = self.saved(p); self.assertEqual([q["status"] for q in a["questions"]], ["answered", "not answered", "not answered"]); sid = p.started["session_id"]; self.wait(p); self.w.configs.clear()
        with self.page(**{"continue": sid, "bot_voice": "female"}) as p2:
            self.assertEqual((p2.started["session_id"], p2.started["continued"], p2.started["stats"]["custom"]["n"]), (sid, True, 2)); self.assertEqual(p2.started["said"], f"{DATA['lines']['after_pause']['bn']} {a['questions'][1]['asked']}"); self.assertTrue(self.w.configs[0].speech_config)      # still Male
            p2.until("bot_line"); p2.speak(); p2.until("turn"); p2.speak(); p2.until("ended")
        b = self.saved(p); self.assertEqual(b["order"], a["order"]); self.assertEqual([q["status"] for q in b["questions"]], ["answered"] * 3); self.assertEqual(b["questions"][0]["answer"], HEARD); self.assertEqual(json.loads((self.folder(p) / "session.json").read_text())["summary"]["bot_voice"], "male"); self.wait(p)
        with self.page(**{"continue": sid}) as p3:
            self.assertTrue(p3.started["continue_failed"])      # complete: nothing to go on with

    def test_lost_line_in_the_middle(self):
        """The phone loses its line and comes back while the server still has the old one open: the server saves it first, then goes
        on with the same order, voice and question, the easier wording too."""
        self.reports("answered", "does_not_know")
        with TestClient(web.app) as self.client, self.page("hi", bot_voice="male") as p:
            p.until("bot_line"); p.speak(); p.until("turn"); p.speak(); easy = p.until("turn")["said"]; p.ws.send_bytes(tone(1.2)); p.send(type="ping"); p.until("pong"); a = self.saved(p, "hi"); self.assertEqual(easy, a["questions"][1]["easier"])
            with self.page("hi", **{"continue": p.started["session_id"]}) as p2:
                self.assertEqual(p2.started["type"], "started", p2.started); self.assertTrue(p2.started["said"].endswith(easy)); p2.until("bot_line"); self.reports("does_not_know"); p2.speak(); self.assertEqual(p2.until("turn")["said"], a["questions"][2]["asked"]); p2.send(type="end"); p2.until("ended")
        b = self.saved(p, "hi"); self.assertEqual((b["order"], [q["status"] for q in b["questions"]]), (a["order"], ["answered", "did not know", "not answered"])); self.assertEqual(len(b["questions"][1]["said"]), 3); self.assertEqual(len({x["turn"] for q in b["questions"] for x in q["said"]}), 4)
        self.assertEqual(json.loads((self.folder(p, "hi") / "session.json").read_text())["summary"]["bot_voice"], "male")

    def test_generic_keeps_its_voice_after_a_lost_line(self):
        with TestClient(web.app) as self.client, Page(self.client, bot_voice="male") as p:
            p.until("bot_line"); p.speak(); p.until("turn")
            with Page(self.client, **{"continue": p.started["session_id"], "bot_voice": "female"}) as p2:
                self.assertTrue(p2.started["continued"]); self.assertTrue(self.w.configs[-1].speech_config); p2.send(type="end"); p2.until("ended")

    def test_stop_early_without_a_reply(self):
        self.reports("wants_to_end")
        with mock.patch.object(custom_live, "SILENT_S", .6), self.page() as p:
            p.until("bot_line"); p.speak(); p.until("turn"); p.until("ended")
        self.assertEqual(self.w.said[-1], DATA["lines"]["goodbye"]["bn"])

    def test_broken_file_does_not_stop_generic(self):
        def broken(path=None):
            raise fq.BadFile("x")
        with mock.patch.object(fq, "load", broken):
            with self.page() as p:
                self.assertEqual(p.started["type"], "error"); self.assertIn("Generic", p.started["error"])
            with Page(self.client) as p:
                self.assertEqual(p.started["said"], handsfree.GREETING)

    def test_flags(self):
        h = self.client.get("/").text; self.assertTrue("fixed.js" in h and "custom_live.js" in h and "custom.js" not in h)
        with mock.patch.dict(os.environ, CHATBOT_CUSTOM="1", CHATBOT_QUESTIONS_FILE="1", CHATBOT_CUSTOM_LIVE="1"):
            self.assertNotIn("/custom.js", self.client.get("/").text)
            with Page(self.client, custom=[{"original": "a", "text": "ক?", "easy": "খ?"}]) as p:
                self.assertEqual(p.started["type"], "error")      # nobody can send own questions
        with mock.patch.dict(os.environ, CHATBOT_FIXED_QUESTIONS="0"):
            self.assertNotIn("fixed.js", self.client.get("/").text)
            with self.page() as p:
                self.assertEqual(p.started["type"], "error")

    def test_generic_is_untouched(self):
        with Page(self.client) as p:
            self.assertEqual(p.started["said"], handsfree.GREETING); p.speak(); self.assertNotIn("custom", p.until("turn")["stats"]); p.send(type="end"); p.until("ended")
        self.assertFalse(list(self.folder(p).glob("question*"))); self.wait(p)
        with Page(self.client, **{"continue": p.started["session_id"]}) as p2:
            self.assertTrue(p2.started["continued"]); self.assertNotIn("custom", p2.started["stats"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
