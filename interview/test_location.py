"""
Location metadata (23 Dec).  Fake Gemini; made-up coordinates; temporary folder.
  .venv/bin/python -m interview.test_location
"""
import contextlib, io, json, os, sys, time, unittest, zipfile

os.environ["CHATBOT_LOCATION"] = "1"
from starlette.testclient import TestClient                          # noqa: E402

from interview import location, web                                   # noqa: E402
from interview.fake_gemini import Page, Sandbox, read_wav             # noqa: E402

LAT, LON = 12.345678, 98.765432                                      # fictional
GOOD = {"status": "granted", "latitude": LAT, "longitude": LON, "accuracy": 24.96, "captured_ms": 1798020902000, "consent": True,
        "connection": {"supported": True, "effectiveType": "4g", "downlink": 8.5, "rtt": 100, "saveData": False, "ssid": "home"}}


class Location(unittest.TestCase):
    def setUp(self):
        os.environ["CHATBOT_LOCATION"] = "1"
        self.box = Sandbox().__enter__(); self.addCleanup(self.box.__exit__)
        web.LIVE["n"] = 0; web.KEY_USE.clear(); web.OPEN_SIDS.clear(); web.STATE["iv"] = None; location.OPEN.clear()
        self.printed = io.StringIO()
        r = contextlib.redirect_stdout(self.printed); r.__enter__(); self.addCleanup(r.__exit__, None, None, None)
        self.client = TestClient(web.app).__enter__(); self.addCleanup(self.client.__exit__, None, None, None)

    def post(self, started, **body):
        return self.client.post("/api/location", json={"session_id": started["session_id"], "token": started.get("location_token"), **body})

    def talk(self, during=None, after=None, **start):
        with Page(self.client, **start) as p:
            p.speak()
            if during:
                during(p.started)
            p.until("voice_saved"); p.send(type="end"); p.until("ended")
        if after:
            after(p.started)
        return p.started, self.box.out / "sessions" / p.started["session_id"]

    def caps(self, d):
        return json.loads((d / "location.json").read_text(encoding="utf-8"))["captures"]

    def test_granted_is_saved_beside_the_audio(self):
        _, d = self.talk(during=lambda s: self.assertEqual(self.post(s, **GOOD).json(), {"ok": True, "saved": True}))
        c = self.caps(d)[0]
        self.assertTrue(c.pop("received_at").endswith("Z"))
        self.assertEqual(c, {"status": "granted", "latitude": LAT, "longitude": LON, "accuracy_m": 25.0,
                             "captured_at": "2026-12-23T10:15:02Z",
                             "connection": {"supported": True, "effectiveType": "4g", "downlink": 8.5, "rtt": 100, "saveData": False}})
        self.assertTrue((d / "person_16k.wav").is_file())
        self.assertEqual((d / "location.json").stat().st_mode & 0o077, 0)      # readable by the server account only

    def test_other_statuses(self):
        for body in ({"status": "denied", "reason": "card"}, {"status": "denied", "reason": "browser"}, {"status": "timeout"},
                     {"status": "unavailable", "reason": "position_error"}):
            _, d = self.talk(during=lambda s: self.assertTrue(self.post(s, **{**GOOD, **body}).json()["ok"]))
            c = self.caps(d)[0]
            self.assertEqual(c["status"], body["status"])
            self.assertFalse({"latitude", "longitude", "accuracy_m", "captured_at"} & set(c))
            self.assertEqual("connection" in c, body["status"] != "denied")

    def test_recording_same_with_every_location_outcome(self):
        """Never sent / broken / granted / flag off: the same audio bytes and the same session.json fields."""
        _, plain = self.talk()
        _, broken = self.talk(during=lambda s: self.assertEqual(self.post(s, status="granted", latitude="x").status_code, 400))
        _, good = self.talk(during=lambda s: self.post(s, **GOOD))
        os.environ["CHATBOT_LOCATION"] = "0"
        s, off = self.talk()
        self.assertNotIn("location_token", s)
        want = (off / "person_16k.wav").read_bytes()
        for d in (plain, broken, good):
            self.assertEqual((d / "person_16k.wav").read_bytes(), want)
            self.assertEqual(sorted(json.loads((d / "session.json").read_text())), sorted(json.loads((off / "session.json").read_text())))
        for d in (plain, broken, off):
            self.assertFalse((d / "location.json").exists())

    def test_disk_problem_does_not_touch_the_recording(self):
        old, location.save = location.save, lambda *a: (_ for _ in ()).throw(OSError(f"disk full {LAT}"))
        self.addCleanup(setattr, location, "save", old)
        _, d = self.talk(during=lambda s: self.assertEqual(self.post(s, **GOOD).status_code, 500))
        self.assertGreater(len(read_wav(d / "person_16k.wav")), 32000)
        self.assertIn("OSError", self.printed.getvalue()); self.assertNotIn(str(LAT), self.printed.getvalue())

    def test_late_location_after_the_end(self):
        _, d = self.talk(after=lambda s: self.assertTrue(self.post(s, **GOOD).json()["saved"]))
        self.assertEqual(self.caps(d)[0]["status"], "granted")

    def test_later_news_replaces_only_a_missing_position(self):
        def go(s):
            self.assertTrue(self.post(s, status="unavailable", reason="popup_not_answered").json()["saved"])
            self.assertTrue(self.post(s, **GOOD).json()["saved"])
            self.assertFalse(self.post(s, **{**GOOD, "latitude": 1}).json()["saved"])      # a saved position stays
        _, d = self.talk(during=go)
        self.assertEqual([c.get("latitude") for c in self.caps(d)], [LAT])

    def test_continue_adds_a_second_capture(self):
        s, d = self.talk(during=lambda s: self.post(s, **GOOD))
        s2, _ = self.talk(during=lambda s: self.post(s, **{**GOOD, "latitude": -5.5}), **{"continue": s["session_id"]})
        self.assertNotEqual(s["location_token"], s2["location_token"])
        self.assertEqual([c["latitude"] for c in self.caps(d)], [LAT, -5.5])

    def test_id_alone_is_not_enough(self):
        s, d = self.talk()
        other, _ = self.talk()
        for tok in (None, "", "x" * 43, other["location_token"], 5, [], {}):
            self.assertEqual(self.client.post("/api/location", json={**GOOD, "session_id": s["session_id"], "token": tok}).status_code, 404)
        self.assertEqual(self.client.post("/api/location", json={**GOOD, "session_id": "ffffffffffff", "token": s["location_token"]}).status_code, 404)
        self.assertFalse((d / "location.json").exists())
        self.assertNotIn(s["location_token"], "".join(f.read_text(errors="ignore") for f in self.box.out.rglob("*.json*")))
        self.assertIn(self.client.get("/api/location").status_code, (404, 405))                 # no way to read it back

    def test_bad_values(self):
        def go(s):
            for bad in ({"latitude": 91}, {"longitude": -181}, {"accuracy": -1}, {"latitude": True}, {"latitude": None},
                        {"captured_ms": 5}, {"status": "maybe"}, {"longitude": "98"}):
                self.assertEqual(self.post(s, **{**GOOD, **bad}).status_code, 400, bad)
            for raw in (b"nope", b"[]", b'{"a":"' + b"x" * 5000 + b'"}', b"\xff"):
                self.assertEqual(self.client.post("/api/location", content=raw).status_code, 400)
            nan = json.dumps({"session_id": s["session_id"], "token": s["location_token"], **{**GOOD, "latitude": float("nan")}})
            self.assertEqual(self.client.post("/api/location", content=nan).status_code, 400)
        _, d = self.talk(during=go)
        self.assertFalse((d / "location.json").exists())

    def test_never_in_downloads(self):
        s, d = self.talk(during=lambda s: self.post(s, **GOOD))
        sid = s["session_id"]
        (d / "custom.json").write_text("{}")
        for flag in ("1", "0"):                          # also after the feature is switched off again
            os.environ["CHATBOT_LOCATION"] = flag
            for name in ("location.json", "custom.json", "Location.json", "location.json.part"):
                self.assertEqual(self.client.get(f"/api/session/{sid}/file/{name}").status_code, 404)
            z = zipfile.ZipFile(io.BytesIO(self.client.get(f"/api/session/{sid}/zip").content))
            self.assertEqual(sorted(n.split("/")[1] for n in z.namelist()), ["conversation_24k.wav", "person_16k.wav", "session.json"])

    def test_never_in_logs_prompts_or_other_files(self):
        _, d = self.talk(during=lambda s: self.post(s, **GOOD))
        time.sleep(0.2)
        everything = "\n".join(self.box.world.prompts) + self.printed.getvalue()
        for f in self.box.out.rglob("*"):
            if f.is_file() and f.name != "location.json":
                everything += f.read_bytes().decode("utf-8", "ignore")
        for v in (str(LAT), str(LON), "12.34", "98.76"):
            self.assertNotIn(v, everything)

    def test_old_recording_without_location(self):
        s, d = self.talk()
        self.assertFalse((d / "location.json").exists())
        self.assertTrue(self.client.get(f"/api/session/{s['session_id']}/status").json()["ok"])
        self.assertEqual(self.client.get(f"/api/session/{s['session_id']}/zip").status_code, 200)

    def test_push_to_talk_too(self):
        r = self.client.post("/api/start").json()
        self.assertTrue(self.post(r, **GOOD).json()["saved"])
        self.client.post("/api/end")

    def test_flag_off(self):
        os.environ["CHATBOT_LOCATION"] = "0"
        self.assertEqual(self.client.get("/").content, (web.HERE / "web" / "index.html").read_bytes())
        self.assertEqual(self.client.get("/feature/location.js").status_code, 404)
        self.assertEqual(self.client.post("/api/location", json=GOOD).status_code, 404)
        os.environ["CHATBOT_LOCATION"] = "1"
        self.assertIn('/feature/location.js', self.client.get("/").text)
        self.assertEqual(self.client.get("/feature/location.js").status_code, 200)
        self.assertEqual(self.client.get("/feature/web.py").status_code, 404)


if __name__ == "__main__":
    unittest.main(verbosity=1)
