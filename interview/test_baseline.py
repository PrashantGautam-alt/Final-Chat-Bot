"""
Baseline (23 Dec): what the chatbot does TODAY (Swapnali's 17 Dec version, commit 220dd60), written BEFORE the location
and custom-mode work.  The new features must not change any of it, whether their flags are off or on.
Fake Gemini: no key, no internet, no quota; recordings go to a temporary folder.

  .venv/bin/python -m interview.test_baseline                # check against interview/test_data/baseline_golden.json
  CHATBOT_LOCATION=1 CHATBOT_CUSTOM=1 .venv/bin/python -m interview.test_baseline      # the same, with the flags on
The golden file was recorded once from the unchanged code (--record).  Do not re-record it to make a test pass.
"""
import hashlib, io, json, os, sys, unittest, zipfile
from pathlib import Path

from starlette.testclient import TestClient

from interview.fake_gemini import Page, Sandbox, quiet, read_wav, tone, wav_bytes
from interview import web

GOLDEN_FILE = Path(__file__).resolve().parent / "test_data" / "baseline_golden.json"
RECORD = "--record" in sys.argv
GOLDEN = {} if RECORD else json.loads(GOLDEN_FILE.read_text(encoding="utf-8"))
NEW_KEYS = {"location_token"}                     # the only additions allowed, and only with the location flag on


def sha(b):
    return hashlib.sha256(b).hexdigest()


def keys(d):
    k = set(d)
    return sorted(k - NEW_KEYS if os.environ.get("CHATBOT_LOCATION") == "1" else k)


class Baseline(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.box = Sandbox().__enter__()
        self.addCleanup(self.box.__exit__)
        web.LIVE["n"] = 0; web.KEY_USE.clear(); web.OPEN_SIDS.clear(); web.STATE["iv"] = None
        self.client = TestClient(web.app).__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def golden(self, name, value):
        if RECORD:
            GOLDEN[name] = value
        self.assertEqual(GOLDEN[name], value, name)

    def talk(self, answers=1, **start):
        """A whole conversation, ended with End & save -> (session id, 'ended' message, page)."""
        with Page(self.client, **start) as p:
            for i in range(answers):
                p.speak(1.2, 440 + 110 * i)
                p.until("voice_saved")
            p.send(type="end")
            ended = p.until("ended")
        return p.started["session_id"], ended, p

    def folder(self, sid, hindi=False):
        return self.box.out / ("sessions_hindi" if hindi else "sessions") / sid

    # ---------- the page ----------
    def test_page(self):
        if os.environ.get("CHATBOT_LOCATION") != "1" and os.environ.get("CHATBOT_CUSTOM") != "1":
            self.assertEqual(self.client.get("/").content, (web.HERE / "web" / "index.html").read_bytes())
        r = self.client.get("/")
        self.assertEqual((r.status_code, r.headers["cache-control"]), (200, "no-cache"))
        self.golden("info_keys", sorted(self.client.get("/api/info").json()))
        self.golden("topics", self.client.get("/api/topics").json())
        self.golden("load", {k: v for k, v in self.client.get("/api/load").json().items() if k in ("live", "per_key")})

    # ---------- hands-free ----------
    def test_conversation_and_files(self):
        sid, ended, p = self.talk(answers=2)
        self.golden("started_keys", keys(p.started))
        self.golden("ended_keys", keys(ended))
        self.golden("saved_block", {k: v for k, v in ended["saved"].items() if k != "session_id"})
        self.golden("message_types", sorted(set(p.log)))
        d = self.folder(sid)
        self.golden("files", sorted(f.name for f in d.iterdir()))
        self.golden("person_wav_sha", sha((d / "person_16k.wav").read_bytes()))
        m = json.loads((d / "session.json").read_text(encoding="utf-8"))
        self.golden("session_json_keys", sorted(m))
        self.golden("session_summary_keys", sorted(m["summary"]))
        self.golden("turns", [{k: t.get(k) for k in ("turn", "person_seconds", "source", "heard", "said", "start_s", "end_s")}
                              for t in m["turns"]])
        self.golden("status_keys", sorted(self.client.get(f"/api/session/{sid}/status").json()))

    def test_audio_is_exactly_what_was_said(self):
        """Independent of the golden file: voice + at most 0.3 s of quiet each side, untouched samples."""
        sid, _, _ = self.talk(answers=1)
        pcm = read_wav(self.folder(sid) / "person_16k.wav")
        self.assertIn(tone(1.2)[:32000], pcm)
        self.assertLessEqual(len(pcm), len(tone(1.2)) + len(quiet(0.62)))

    def test_hindi_folder(self):
        sid, ended, _ = self.talk(lang="hi")
        self.assertTrue((self.folder(sid, hindi=True) / "person_16k.wav").is_file())
        self.assertFalse(self.folder(sid).exists())
        self.assertEqual(ended["saved"]["folder"], "sessions_hindi")

    def test_pause_and_continue(self):
        with Page(self.client) as p:
            p.speak(); p.until("voice_saved")
            p.send(type="pause"); paused = p.until("paused")
            self.assertTrue(paused["ok"]); self.assertGreater(paused["saved_s"], 1)
            self.assertTrue((self.folder(p.started["session_id"]) / "person_16k.wav").is_file())
            p.send(type="resume"); self.assertTrue(p.until("resumed")["ok"])
            p.speak(1.2, 660); p.until("voice_saved")
            p.send(type="end"); ended = p.until("ended")
        self.assertEqual(len(ended["summary"]["pauses"]), 1)
        self.golden("pause_person_seconds", ended["saved"]["person_seconds"])

    def test_buttons(self):
        with Page(self.client) as p:
            p.send(type="ping"); p.until("pong")
            p.speak(); p.until("turn")
            p.send(type="change_topic"); self.assertTrue(p.until("topic_changed")["ok"])
            p.send(type="reply_now"); p.until("reply_now")
            p.send(type="end"); p.until("ended")

    def test_line_drops(self):
        """The page disappears without End: the voice is still saved."""
        with Page(self.client) as p:
            p.speak(); p.until("voice_saved")
            sid = p.started["session_id"]
            p.ws.close(1006)             # the line is cut; the app keeps running, as on a real server (leaving the
            for _ in range(100):         # "with" first would make the test client kill the app's task while it saves)
                st = self.client.get(f"/api/session/{sid}/status").json()
                if st.get("finished"):
                    break
                import time; time.sleep(0.05)
        self.assertTrue(st["ok"])
        self.assertTrue((self.folder(sid) / "session.json").is_file())

    def test_continue_same_recording(self):
        sid, _, _ = self.talk()
        before = read_wav(self.folder(sid) / "person_16k.wav")
        sid2, ended, p = self.talk(**{"continue": sid})
        self.assertEqual(sid, sid2); self.assertTrue(p.started["continued"])
        after = read_wav(self.folder(sid) / "person_16k.wav")
        self.assertTrue(after.startswith(before)); self.assertGreater(len(after), len(before))
        m = json.loads((self.folder(sid) / "session.json").read_text(encoding="utf-8"))
        self.assertEqual(m["continued_times"], 1)
        self.golden("continued_turns", [t["turn"] for t in m["turns"]])

    def test_busy_and_errors(self):
        os.environ["CHATBOT_MAX_SESSIONS"] = "1"
        self.addCleanup(os.environ.pop, "CHATBOT_MAX_SESSIONS")
        with Page(self.client) as a:
            self.assertEqual(a.started["type"], "started")
            with Page(self.client) as b:
                self.assertIn("busy", b.started["error"])
            a.send(type="end"); a.until("ended")
        with self.client.websocket_connect("/ws_live") as ws:
            ws.send_json({"type": "pause"})
            self.assertIn("No conversation", ws.receive_json()["error"])

    # ---------- downloads ----------
    def test_downloads(self):
        sid, _, _ = self.talk()
        d = self.folder(sid)
        for name in ("person_16k.wav", "session.json", "conversation_24k.wav"):
            self.assertEqual(self.client.get(f"/api/session/{sid}/file/{name}").content, (d / name).read_bytes())
        for bad in ("nothing.wav", "..%2Fx.wav", "person_16k.txt"):
            self.assertEqual(self.client.get(f"/api/session/{sid}/file/{bad}").status_code, 404)
        r = self.client.post(f"/api/session/{sid}/name", json={"name": "test_name"}).json()
        self.assertEqual(r["file"], "test_name.wav")
        self.assertEqual((d / "test_name.wav").read_bytes(), (d / "person_16k.wav").read_bytes())
        z = zipfile.ZipFile(io.BytesIO(self.client.get(f"/api/session/{sid}/zip").content))
        self.golden("zip_names", sorted(n.split("/")[1] for n in z.namelist()))
        for n in z.namelist():
            self.assertEqual(z.read(n), (d / n.split("/")[1]).read_bytes())
        self.assertEqual(self.client.get("/api/session/ffffffffffff/zip").status_code, 404)

    # ---------- push-to-talk ----------
    def test_push_to_talk(self):
        r = self.client.post("/api/start").json()
        self.golden("ptt_start_keys", keys(r))
        a = self.client.post("/api/answer", content=wav_bytes(tone(1.0)), headers={"content-type": "audio/wav"}).json()
        self.golden("ptt_answer_keys", sorted(a))
        short = self.client.post("/api/answer", content=wav_bytes(tone(0.2)))
        silent = self.client.post("/api/answer", content=wav_bytes(quiet(1.0)))
        self.assertEqual((short.status_code, silent.status_code), (400, 400))
        self.assertTrue(self.client.post("/api/end").json()["ok"])
        d = self.folder(r["session_id"])
        self.assertEqual(read_wav(d / "person_16k.wav"), tone(1.0))
        self.golden("ptt_files", sorted(f.name for f in d.iterdir()))


if __name__ == "__main__":
    ok = unittest.main(argv=[a for a in sys.argv if a != "--record"], exit=False, verbosity=2).result.wasSuccessful()
    if RECORD and ok:
        GOLDEN_FILE.write_text(json.dumps(GOLDEN, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        print("recorded", GOLDEN_FILE)
    sys.exit(0 if ok else 1)
