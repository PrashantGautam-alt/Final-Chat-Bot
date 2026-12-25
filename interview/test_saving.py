"""
Safe saving in custom mode, and "bye" in the same breath as an answer (25 Dec).  Fake Gemini; temporary folders.
  .venv/bin/python -m interview.test_saving
"""
import contextlib, io, json, os, shutil, tempfile, time, unittest, unittest.mock as mock, wave, zipfile
from pathlib import Path

os.environ.update(CHATBOT_FIXED_QUESTIONS="1", CHATBOT_VOICE_SWITCH="1", CHATBOT_SAVE_CONVERSATION="0")
from fastapi.testclient import TestClient      # noqa: E402
from interview import fixed_questions as fq, recorder, storage, web      # noqa: E402
from interview.fake_gemini import HEARD, Page, Sandbox      # noqa: E402

DATA = fq.load()
STOP = DATA["lines"]["stop_early"]["bn"]


class Base(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox().__enter__(); self.addCleanup(self.box.__exit__); self.w = self.box.world
        c = contextlib.redirect_stdout(io.StringIO()); c.__enter__(); self.addCleanup(c.__exit__, None, None, None)
        p = mock.patch.object(fq, "load", lambda path=None: {**DATA, "how_many": 4}); p.start(); self.addCleanup(p.stop)
        t = TestClient(web.app); self.client = t.__enter__(); self.addCleanup(t.__exit__, None, None, None)

    def page(self, **kw):
        return Page(self.client, lang="bn", **({} if "continue" in kw else {"fixed": True}), **kw)

    def reports(self, *rs):
        left, first = list(rs), self.w.report
        self.w.report = lambda said: left.pop(0) if left else first(said)

    def folder(self, p):
        return self.box.out / "sessions" / p.started["session_id"]

    def read(self, d, name="questions.json"):
        return json.loads((d / name).read_text())

    def answers(self, p, n):
        for _ in range(n):
            p.speak(); p.until("turn")

    def settle(self, f):
        for _ in range(100):
            if f():
                return True
            time.sleep(.03)
        return False


class Goodbye(Base):
    def test_question_never_asked_is_never_answered(self):
        for reply in ("answered", "partly_answered", "refuses", "does_not_know", "wants_to_continue"):
            with self.subTest(reply):
                self.reports({"category": "goodbye", "result": "answered"}, {"category": "none", "result": reply})
                with self.page() as p:
                    p.until("bot_line"); p.speak(); self.assertEqual(p.until("turn")["said"], STOP); p.speak(); t = p.until("turn")
                    q = self.read(self.folder(p))["questions"]
                    self.assertTrue(t["said"].endswith(q[1]["asked"]), t["said"]); self.assertEqual([x["status"] for x in q], ["answered"] + ["not answered"] * 3); self.assertEqual((q[0]["answer"], q[1]["said"]), (HEARD, []))
                    p.speak(); p.until("turn"); self.assertEqual([x["status"] for x in self.read(self.folder(p))["questions"]][:3], ["answered", "answered", "not answered"]); p.send(type="end"); p.until("ended")

    def test_yes_ends_and_next_question_asks_it(self):
        self.reports({"category": "goodbye", "result": "answered"}, {"category": "none", "result": "wants_to_end"})
        with self.page() as p:
            p.until("bot_line"); self.answers(p, 1); p.speak(); p.until("ended"); self.assertEqual([x["status"] for x in self.read(self.folder(p))["questions"]], ["answered"] + ["not answered"] * 3)
        q = fq.FixedQuestions(fq.pick({**DATA, "how_many": 3}, "bn"), "bn", DATA["lines"]); q.report("answered", goodbye=True); self.assertIsNone(q.about())
        s = q.skip(); self.assertEqual((s["say"], q.i, q.about(), q.q[1]["status"]), (q.q[1]["text"], 1, 1, None))      # "Next question" pressed there: it is asked, not skipped unheard


class Killed(Base):
    """The files as they are on the disk after each answer = what a killed server leaves."""
    def killed(self, p, n):
        d = self.folder(p); self.assertTrue(self.settle(lambda: recorder.PROGRESS in [f.name for f in d.iterdir()] and (d / recorder.AUDIO_FILE).exists() and len([1 for t in json.loads((d / recorder.PROGRESS).read_text())["turns"] if t.get("end_s")]) >= n))
        time.sleep(.3); copy = Path(tempfile.mkdtemp()) / d.name; self.addCleanup(shutil.rmtree, copy.parent, True); shutil.copytree(d, copy); return d, copy

    def back(self, d, copy):
        self.settle(lambda: d.name not in web.OPEN_SIDS); shutil.rmtree(d); shutil.copytree(copy, d)

    def frames(self, d):
        with wave.open(str(d / recorder.AUDIO_FILE)) as w:
            return w.readframes(w.getnframes())

    def test_continue_after_a_kill_twice(self):
        with self.page(bot_voice="male") as p:
            p.until("bot_line"); self.answers(p, 2); d, copy = self.killed(p, 2); self.assertFalse((copy / "session.json").exists()); p.send(type="end"); p.until("ended")
        self.back(d, copy); voice, order = self.frames(d), self.read(d)["order"]
        with self.page(**{"continue": d.name}) as p:
            self.assertEqual(p.started["type"], "started", p.started); self.assertEqual((p.started["session_id"], p.started["stats"]["custom"]["n"]), (d.name, 3)); self.assertTrue(p.started["said"].endswith(self.read(d)["questions"][2]["asked"])); p.until("bot_line")
            self.assertFalse((d / recorder.PROGRESS).exists() and not (d / "session.json").exists()); self.answers(p, 1); d, copy = self.killed(p, 3); p.send(type="end"); p.until("ended")
        self.back(d, copy); self.assertTrue(self.frames(d).startswith(voice))
        with self.page(**{"continue": d.name}) as p:          # killed again, in the second part
            self.assertEqual(p.started["stats"]["custom"]["n"], 4); p.until("bot_line"); p.speak(); p.until("ended")
        q, m = self.read(d), self.read(d, "session.json"); self.assertEqual((q["order"], [x["status"] for x in q["questions"]]), (order, ["answered"] * 4)); self.assertEqual([x["answer"] for x in q["questions"]], [HEARD] * 4)
        self.assertEqual((m["continued_times"], len([t for t in m["turns"] if t.get("person_seconds")]), m["summary"]["bot_voice"]), (2, 4, "male")); self.assertTrue(self.frames(d).startswith(voice)); self.assertFalse((d / recorder.PROGRESS).exists())

    def test_voice_of_the_last_answer_not_written(self):
        with self.page() as p:
            p.until("bot_line"); self.answers(p, 1); _, one = self.killed(p, 1); self.answers(p, 1); d, two = self.killed(p, 2); p.send(type="end"); p.until("ended")
        shutil.copy(one / recorder.AUDIO_FILE, two / recorder.AUDIO_FILE); self.back(d, two)
        with self.page(**{"continue": d.name}) as p:
            self.assertEqual(p.started["type"], "started", p.started); p.send(type="end"); p.until("ended")
        t = self.read(d, "session.json")["turns"]; self.assertIn("start_s", t[0]); self.assertNotIn("start_s", t[1]); self.assertIn("voice_lost", t[1]); self.assertEqual(t[1]["heard"] if "heard" in t[1] else HEARD, HEARD)

    def test_damaged_voice_is_left_alone(self):
        with self.page() as p:
            p.until("bot_line"); self.answers(p, 1); d, copy = self.killed(p, 1); p.send(type="end"); p.until("ended")
        (copy / recorder.AUDIO_FILE).write_bytes(b"broken"); self.back(d, copy); before = {f.name: f.read_bytes() for f in d.iterdir()}
        with self.page(**{"continue": d.name}) as p:
            self.assertTrue(p.started["continue_failed"])
        self.assertEqual({f.name: f.read_bytes() for f in d.iterdir()}, before)

    def test_never_in_the_zip_and_never_in_generic(self):
        with self.page() as p:
            p.until("bot_line"); self.answers(p, 1); d, _ = self.killed(p, 1); u = f"/api/session/{d.name}/"
            self.assertNotIn("unfinished", " ".join(zipfile.ZipFile(io.BytesIO(self.client.get(u + "zip").content)).namelist())); self.assertEqual(self.client.get(u + "file/" + recorder.PROGRESS).status_code, 404); p.send(type="end"); p.until("ended")
        with Page(self.client) as p, mock.patch.object(recorder.SessionRecorder, "write_progress", side_effect=AssertionError):
            p.until("bot_line"); p.speak(); p.until("turn"); p.send(type="end"); self.assertTrue(p.until("ended")["saved"]["ok"])

    def test_a_crash_while_writing_leaves_the_old_file(self):
        """At the end, in both modes: the file is replaced in one step."""
        r = recorder.SessionRecorder(self.box.out / "sessions"); r.save_person(1, b"\x01\x00" * 16000); r.write_person_so_far(list(r._person)); r.finish({}); old = {n: (r.dir / n).read_bytes() for n in ("person_16k.wav", "session.json")}
        r.save_person(2, b"\x02\x00" * 16000)
        for what in ("person_16k.wav.part", "session.json.part"):
            real = os.replace
            def die(a, b):
                if str(a).endswith(what):
                    raise OSError(28, "No space left on device")
                real(a, b)
            with mock.patch.object(recorder.os, "replace", die), self.assertRaises(OSError):
                r.finish({})
            self.assertEqual((r.dir / "session.json").read_bytes(), old["session.json"]); self.assertFalse(list(r.dir.glob("*.part")))
            if "wav" in what:
                self.assertEqual((r.dir / "person_16k.wav").read_bytes(), old["person_16k.wav"])


class Full(Base):
    def test_almost_full_stops_with_everything_saved(self):
        with self.page() as p:
            p.until("bot_line"); self.answers(p, 1)
            with mock.patch.object(storage, "_free_mb", lambda f: 50):
                p.speak(); e = p.until("ended")
        self.assertEqual(e["stop_reason"], storage.STOPPED); self.assertTrue(e["saved"]["ok"]); self.assertEqual([x["status"] for x in self.read(self.folder(p))["questions"]], ["answered"] * 2 + ["not answered"] * 2); self.assertTrue((self.folder(p) / "session.json").exists())

    def test_suddenly_full(self):
        """Nothing can be written any more: they are told, and how much is really saved."""
        with self.page() as p:
            p.until("bot_line"); self.answers(p, 2); d = self.folder(p); self.assertTrue(self.settle(lambda: (d / recorder.AUDIO_FILE).exists())); time.sleep(.4); size = (d / recorder.AUDIO_FILE).stat().st_size
            with mock.patch.object(recorder, "replace_file", side_effect=OSError(28, "full")), mock.patch("interview.custom_live.replace_file", side_effect=OSError(28, "full")):
                p.speak(); e = p.until("ended")
        self.assertEqual(e["stop_reason"], storage.STOPPED); self.assertEqual((d / recorder.AUDIO_FILE).stat().st_size, size); self.assertTrue(e["saved"]["ok"]); self.assertAlmostEqual(e["saved"]["person_seconds"], (size - 44 - 16000) / 32000, delta=.2)
        self.settle(lambda: d.name not in web.OPEN_SIDS)
        with self.page(**{"continue": d.name}) as p:                 # there is space again
            self.assertEqual((p.started["type"], p.started["stats"]["custom"]["n"]), ("started", 3)); p.send(type="end"); p.until("ended")

    def test_no_new_interview_but_generic_as_before(self):
        with mock.patch.object(storage, "_free_mb", lambda f: 200):
            with self.page() as p:
                self.assertEqual((p.started["type"], p.started["error"]), ("error", storage.NO_ROOM))
            self.assertEqual(web.LIVE["n"], 0)
            with Page(self.client) as p:
                self.assertEqual(p.started["type"], "started")
        self.assertTrue(storage.room(self.box.out / "not" / "there"))


if __name__ == "__main__":
    unittest.main()
