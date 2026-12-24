"""
CHATBOT_LOCATION_REQUIRED (location.py): the server's side.  The page is in ui_test.mjs (required_*).
    python -W ignore -m interview.test_location_required
"""
import contextlib, io, json, os, time, unittest
from unittest import mock

for k in ("CHATBOT_LOCATION", "CHATBOT_LOCATION_ZIP", "CHATBOT_CUSTOM_LIVE", "CHATBOT_QUESTIONS_FILE"):
    os.environ.pop(k, None)
os.environ.update(CHATBOT_LOCATION_REQUIRED="1", CHATBOT_FIXED_QUESTIONS="1", CHATBOT_ADMIN_QUESTIONS="1")

from fastapi.testclient import TestClient                    # noqa: E402

from interview import location, web                          # noqa: E402
from interview.fake_gemini import Page, Sandbox              # noqa: E402


class Required(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox().__enter__(); self.addCleanup(self.box.__exit__); self.c = TestClient(web.app)
        q = contextlib.redirect_stdout(io.StringIO()); q.__enter__(); self.addCleanup(q.__exit__, None, None, None)

    def recordings(self):
        return [p.name for d in ("sessions", "sessions_hindi", "sessions_custom") for p in (self.box.out / d).glob("*")]

    def record(self, **kw):
        with Page(self.c, location_allowed=True, **kw) as p:
            p.until("bot_line"); p.speak(); p.until("turn"); token = p.started["location_token"]; p.send(type="end"); p.until("ended")
        return p.started["session_id"], token

    def test_no_start_and_no_continue_without_the_permission(self):
        for more in ({}, {"location_allowed": False}, {"location_allowed": "true"}, {"location_allowed": 1}):
            for start in ({}, {"lang": "hi"}, {"fixed": True}, {"fixed": True, "lang": "hi"}):
                with Page(self.c, **start, **more) as p:
                    self.assertEqual((p.started["type"], p.started["error"]), ("error", location.NOT_ALLOWED))
        self.assertEqual((self.recordings(), self.box.world.configs), ([], []))      # nothing was recorded, Gemini was not called
        for r in (self.c.post("/api/start"), self.c.post("/api/start?location_allowed=0")):
            self.assertEqual((r.status_code, r.json()["error"]), (403, location.NOT_ALLOWED))
        with mock.patch.dict(os.environ, {"CHATBOT_CUSTOM": "1"}):
            self.assertEqual(self.c.post("/api/custom/start", json={"questions": ["A?"]}).status_code, 403); self.assertEqual(self.recordings(), []); self.assertEqual(self.c.post("/api/custom/start", json={"questions": ["A?"], "location_allowed": True}).status_code, 200)
        for start in ({}, {"fixed": True}):
            sid, _ = self.record(**start)
            with Page(self.c, **{"continue": sid}) as p:
                self.assertEqual(p.started["type"], "error")
            with Page(self.c, location_allowed=True, **{"continue": sid}) as p:
                self.assertEqual((p.started["type"], p.started["session_id"]), ("started", sid)); p.send(type="end"); p.until("ended")

    def test_a_refused_start_does_not_touch_the_running_conversation(self):
        with Page(self.c, location_allowed=True) as p:
            p.until("bot_line"); p.send(type="start", lang="bn"); self.assertEqual(p.until("error")["error"], location.NOT_ALLOWED); p.speak(); p.until("turn"); p.send(type="end"); self.assertTrue(p.until("ended")["saved"]["ok"])

    def test_allowed_but_no_gps_or_taken_away_later(self):
        for status, reason in (("timeout", None), ("unavailable", "position_error"), ("denied", "browser")):
            sid, token = self.record(); r = self.c.post("/api/location", json={"session_id": sid, "token": token, "consent": True, "status": status, **({"reason": reason} if reason else {})}); self.assertEqual(r.status_code, 200, r.text)
            cap = json.loads((self.box.out / "sessions" / sid / "location.json").read_text())["captures"][-1]; self.assertEqual((cap["status"], cap.get("reason")), (status, reason)); self.assertTrue((self.box.out / "sessions" / sid / "person_16k.wav").exists())

    def test_continue_while_the_reloaded_page_is_still_being_saved(self):
        real = web.HandsFree.finish_recording
        def slow(hf, summary=None):
            time.sleep(1.2); return real(hf, summary)
        for start in ({}, {"fixed": True}):
            with TestClient(web.app) as self.c, mock.patch.object(web.HandsFree, "finish_recording", slow), Page(self.c, location_allowed=True, **start) as p:
                p.until("bot_line"); p.speak(); p.until("turn"); p.send(type="end"); time.sleep(.8)      # saving has begun
                with Page(self.c, location_allowed=True, **{"continue": p.started["session_id"]}) as p2:
                    self.assertEqual((p2.started["type"], p2.started.get("session_id")), ("started", p.started["session_id"]), p2.started); p2.send(type="end"); p2.until("ended")

    def test_downloads_and_admin_need_no_location(self):
        sid, _ = self.record(); self.assertEqual(self.c.get(f"/api/session/{sid}/zip").status_code, 200); self.assertEqual(self.c.get("/api/admin/state").status_code, 401)      # (401 = the login, not the location)

    def test_flags(self):
        page = lambda: self.c.get("/").text
        self.assertTrue(location.enabled()); self.assertIn('data-required="1"', page()); self.assertLess(page().index("/feature/location.js"), page().index("/feature/location_required.js")); self.assertNotIn("data-zip", page())
        with mock.patch.dict(os.environ, {"CHATBOT_LOCATION_ZIP": "1"}):
            self.assertIn('data-zip="1" data-required="1"', page())
        for on in ("0", "1"):
            with mock.patch.dict(os.environ, {"CHATBOT_LOCATION_REQUIRED": "0", "CHATBOT_LOCATION": on}):
                self.assertNotIn("location_required.js", page()); self.assertNotIn("data-required", page()); self.assertEqual(self.c.get("/feature/location_required.js").status_code, 404); self.assertEqual(location.enabled(), on == "1")
                with Page(self.c) as p:
                    self.assertEqual(p.started["type"], "started"); p.send(type="end"); p.until("ended")


if __name__ == "__main__":
    unittest.main(verbosity=1)
