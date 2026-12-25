"""
Location in the ZIP and on the "saved" screen (24 Dec, CHATBOT_LOCATION_ZIP=1).  Fake Gemini; public places; temporary folder.
  .venv/bin/python -m interview.test_location_zip
"""
import io, json, os, time, unittest, zipfile

os.environ.update(CHATBOT_LOCATION="1", CHATBOT_LOCATION_ZIP="1")
from interview import custom, location, location_zip, test_custom, test_location, web      # noqa: E402

X, Y = (18.5204, 73.8567), (12.9716, 77.5946)           # Pune, Bengaluru
OLD_FILES = ["conversation_24k.wav", "person_16k.wav", "session.json"]


def at(place, accuracy=12, ago=0, **k):
    """What the page sends: a position from `ago` seconds before the recording started."""
    return {"status": "granted", "latitude": place[0], "longitude": place[1], "accuracy": accuracy, "captured_ms": int((time.time() - ago) * 1000), "age_s": ago, "consent": True, **k}


class Zip(test_location.Location):
    """The old location tests run again below (Old); here: what is new."""
    def setUp(self):
        os.environ["CHATBOT_LOCATION_ZIP"] = "1"
        super().setUp()

    def zip(self, sid):
        r = self.client.get(f"/api/session/{sid}/zip"); self.assertEqual(r.status_code, 200)
        z = zipfile.ZipFile(io.BytesIO(r.content))
        return {n.split("/")[1]: z.read(n) for n in z.namelist()}

    def txt(self, sid):
        return self.zip(sid)["location.txt"].decode("ascii").replace("\r\n", "\n")

    def after(self, body, **k):
        s, d = self.talk(during=lambda s: self.assertTrue(self.post(s, **body).json()["ok"]), **k)
        return s["session_id"], self.txt(s["session_id"])


for _n in dir(test_location.Location):                   # only the new tests in this class
    if _n.startswith("test_"):
        setattr(Zip, _n, None)


class New(Zip):
    def test_x_then_y(self):
        a, ta = self.after(at(X)); b, tb = self.after(at(Y))
        for t, city, state, c in ((ta, "Pune", "Maharashtra", "18.520400, 73.856700"), (tb, "Bengaluru", "Karnataka", "12.971600, 77.594600")):
            self.assertIn(f"City:          {city}\nState:         {state}\nCoordinates:   {c}\nAccuracy:      about 12 metres\nRecorded:      ", t)
            self.assertIn(f"https://www.google.com/maps?q={c.replace(' ', '')}\n", t); self.assertIn("(Indian time)", t); self.assertIn("GeoNames", t)
            for w in ("Approximate", "Older", "not certain", "Part "):
                self.assertNotIn(w, t)
        self.assertNotIn("Pune", tb); self.assertNotIn("Bengaluru", ta); self.assertEqual(self.txt(a), ta)      # X is still X after Y

    def test_same_place_is_one_table(self):
        """25 Dec: End and Continue in the same room: one location, not "Part 1" and "Part 2".  Another place: parts again."""
        a, t1 = self.after(at(X, 35)); _, t2 = self.after(at(X, 35), **{"continue": a}); self.assertNotIn("Part", t2); self.assertEqual(t2.count("City:"), 1); self.assertEqual(t2, t1)
        near = (X[0] + .0003, X[1]); _, t3 = self.after(at(near, 9), **{"continue": a}); self.assertNotIn("Part", t3); self.assertIn("about 9 metres", t3); self.assertEqual(t3.count("City:"), 1)      # 33 m away: the same room, a better position
        self.assertEqual(len(json.loads((self.box.out / "sessions" / a / "location.json").read_text())["captures"]), 3)      # the record itself keeps every part
        _, t4 = self.after(at(Y), **{"continue": a}); self.assertIn("Parts 1 to 3 of 4\nCity:          Pune", t4); self.assertIn("Part 4 of 4\nCity:          Bengaluru", t4)
        e = self.client.get(f"/api/location/{a}").json()["entries"]; self.assertEqual([x["part"] for x in e], ["Parts 1 to 3 of 4", "Part 4 of 4"]); self.assertNotIn("capture", json.dumps(e))

    def test_what_counts_as_the_same_place(self):
        c = lambda lat, acc: {"latitude": lat, "longitude": 73.8567, "accuracy_m": acc}
        for metres, acc, want in ((0, 10, True), (90, 10, True), (150, 10, False), (150, 80, True), (900, 5000, True), (1500, 5000, False)):
            self.assertEqual(location_zip._same(c(18.52, acc), c(18.52 + metres / 111195, acc)), want, (metres, acc))

    def test_other_files_are_exactly_the_same(self):
        s, _ = self.after(at(X)); new = self.zip(s); folder = self.box.out / "sessions" / s
        self.assertEqual(sorted(new), ["conversation_24k.wav", "location.txt", "person_16k.wav", "session.json"])
        os.environ["CHATBOT_LOCATION_ZIP"] = "0"; old = self.zip(s)
        self.assertEqual(sorted(old), OLD_FILES)
        for n in OLD_FILES:
            self.assertEqual(new[n], old[n]); self.assertEqual(new[n], (folder / n).read_bytes())
        self.assertFalse((folder / "location.txt").exists())      # made when asked, nothing new in the folder

    def test_approximate(self):
        self.assertNotIn("Approximate", self.after(at(X, 100))[1])
        _, t = self.after(at(X, 850)); self.assertIn("\nApproximate location\n", t); self.assertIn("about 850 metres", t)
        self.assertIn("about 3.2 km", self.after(at(X, 3210))[1])

    def test_older_position(self):
        _, t = self.after(at(X, 12, 8 * 60)); self.assertIn("\nOlder position\n", t); self.assertRegex(t, r"Position from: .*(AM|PM), 8 minutes before the recording started")
        s, t = self.after(at(X, 900, 599)); self.assertIn("Older position - Approximate location", t)
        for ago in (601, 86400):
            s, t = self.after(at(X, 12, ago)); self.assertIn("Location not available\nReason:        only a position more than 10 minutes old was available", t)
            self.assertNotIn("Coordinates", t); self.assertNotIn("18.52", (self.box.out / "sessions" / s / "location.json").read_text())      # a wrong place is not even kept
        body = at(X, 12, 3000); del body["age_s"]; self.assertIn("more than 10 minutes old", self.after(body)[1])      # the page did not say how old: we see it from the time

    def test_missing(self):
        for body, why in (({"status": "denied", "reason": "card"}, "permission denied"), ({"status": "denied", "reason": "browser"}, "permission denied in the browser"), ({"status": "timeout"}, "did not find its position in time"),
                          ({"status": "unavailable", "reason": "position_error"}, "could not find"), ({"status": "unavailable", "reason": "popup_not_answered"}, "was not answered"), ({"status": "unavailable"}, "not known")):
            _, t = self.after(body); self.assertIn("Location not available\nReason:        ", t); self.assertIn(why, t); self.assertIn("Recorded:", t); self.assertNotIn("Coordinates", t)

    def test_late(self):
        s, d = self.talk(); sid = s["session_id"]
        self.assertIn("still being found: please download again in a minute", self.txt(sid)); self.assertTrue(self.client.get(f"/api/location/{sid}").json()["wait"])
        self.assertTrue(self.post(s, **at(X)).json()["saved"]); self.assertIn("Pune", self.txt(sid)); self.assertFalse(self.client.get(f"/api/location/{sid}").json()["wait"])
        s, d = self.talk(); f = d / "location.json"; j = json.loads(f.read_text()); j["captures"][0]["started_at"] = "2026-12-24T05:00:00Z"; f.write_text(json.dumps(j))
        self.assertIn("the device did not send a location", self.txt(s["session_id"])); self.post(s, **at(X)); self.assertRegex(self.txt(s["session_id"]), r"Recorded:      24 Dec 2026, 10:30 AM \(Indian time\)\nPosition from: .* after the recording started")

    def test_continued_elsewhere(self):
        a, _ = self.after(at(X)); b, t = self.after(at(Y, 400), **{"continue": a}); self.assertEqual(a, b)
        one, two = t.split("Part 2 of 2"); self.assertIn("Part 1 of 2", one); self.assertIn("Pune", one); self.assertNotIn("Bengaluru", one); self.assertIn("Approximate location", two); self.assertIn("Karnataka", two)
        self.assertEqual(t.count("Recorded:"), 2)
        _, t = self.after({"status": "denied", "reason": "browser"}, **{"continue": a}); self.assertIn("Part 3 of 3\nLocation not available\nReason:        permission denied", t); self.assertIn("Pune", t)

    def test_recorded_before(self):
        os.environ["CHATBOT_LOCATION"] = "0"; s, d = self.talk(); os.environ["CHATBOT_LOCATION"] = "1"; sid = s["session_id"]
        self.assertFalse((d / "location.json").exists()); self.assertIn("recorded before this feature existed", self.txt(sid))
        _, t = self.after(at(Y), **{"continue": sid}); self.assertIn("Part 1 of 2\nLocation not available\nReason:        recorded before", t); self.assertIn("Part 2 of 2\nCity:          Bengaluru", t)
        os.environ["CHATBOT_LOCATION_ZIP"] = "0"             # made with location, but before the ZIP feature: also shown
        for ago, words in ((0, "City:          Pune"), (300, "Older position"), (900, "more than 10 minutes old")):
            s, _ = self.talk(during=lambda s: self.post(s, **at(X, 12, ago))); os.environ["CHATBOT_LOCATION_ZIP"] = "1"; self.assertIn(words, self.txt(s["session_id"])); os.environ["CHATBOT_LOCATION_ZIP"] = "0"

    def test_border_sea_abroad(self):
        self.assertIn("State:         Telangana (not certain, close to the border: it can also be Andhra Pradesh)", self.after(at((17.6688, 80.8936)))[1])
        for p in ((17, 69), (27.7172, 85.324)):
            t = self.after(at(p))[1]; self.assertIn("City:          not known\nState:         none: at sea or outside India", t); self.assertIn(f"{p[0]:.6f}, {p[1]:.6f}", t)
        self.assertIn("Nearest town:  Lonavla (about 5.9 km away)", self.after(at((18.70, 73.40)))[1])

    def test_nobody_can_change_it(self):
        s, d = self.talk(during=lambda s: self.post(s, **at(X))); before = (d / "location.json").read_bytes()
        self.assertFalse(self.post(s, **at(Y, 1)).json()["saved"]); self.post(s, status="denied"); sid = s["session_id"]
        for m in ("post", "put", "patch", "delete"):
            for u in (f"/api/location/{sid}", f"/api/session/{sid}/zip", f"/api/session/{sid}/file/location.json"):
                self.assertIn(getattr(self.client, m)(u).status_code, (404, 405))
        self.assertEqual(self.client.post("/api/location", json={**at(Y), "session_id": sid, "token": "x" * 43}).status_code, 404); self.assertEqual((d / "location.json").read_bytes(), before)
        self.assertEqual(self.client.get(f"/api/session/{sid}/file/location.json").status_code, 404)

    def test_broken_file_and_disk_problem(self):
        s, d = self.talk(during=lambda s: self.post(s, **at(X))); (d / "location.json").write_text("{broken"); sid = s["session_id"]
        self.assertIn("could not be read", self.txt(sid)); self.assertEqual(sorted(self.zip(sid)), sorted(OLD_FILES + ["location.txt"])); self.assertIn("could not be read", json.dumps(self.client.get(f"/api/location/{sid}").json()))
        old, location.save = location.save, lambda *a: (_ for _ in ()).throw(OSError("disk full")); self.addCleanup(setattr, location, "save", old)
        s, d = self.talk(); self.assertTrue((d / "person_16k.wav").is_file()); self.assertNotIn("18.5", self.printed.getvalue())

    def test_same_words_on_the_screen(self):
        sid, t = self.after(at(X, 300)); e = self.client.get(f"/api/location/{sid}").json()["entries"][0]
        self.assertEqual(e["title"], "Approximate location")
        for k, v in e["rows"]:
            self.assertIn(f"{k + ':':<15}{v}\n", t)
        for bad in ("ffffffffffff", "..", "x"):
            self.assertEqual(self.client.get(f"/api/location/{bad}").status_code, 404)

    def test_flags(self):
        sid, _ = self.after(at(X)); page = lambda: self.client.get("/").text
        self.assertIn('data-zip="1"', page()); self.assertIn("/feature/location_zip.js", page())
        for loc, z in (("1", "0"), ("0", "1"), ("0", "0")):
            os.environ.update(CHATBOT_LOCATION=loc, CHATBOT_LOCATION_ZIP=z)
            self.assertNotIn("data-zip", page()); self.assertNotIn("/feature/location_zip.js", page()); self.assertEqual(self.client.get(f"/api/location/{sid}").status_code, 404); self.assertEqual(self.client.get("/feature/location_zip.js").status_code, 404); self.assertEqual(sorted(self.zip(sid)), OLD_FILES)


class Custom(test_custom.Api):
    """Every custom-mode test runs again with this flag on, and:"""
    def setUp(self):
        os.environ["CHATBOT_LOCATION_ZIP"] = "1"
        super().setUp()

    def files(self, code=200):
        r = self.client.get(f"/api/custom/{self.sid}/zip"); self.assertEqual(r.status_code, code)
        if code == 200:
            z = zipfile.ZipFile(io.BytesIO(r.content)); return {n.split("/")[1]: z.read(n) for n in z.namelist()}

    def send(self, **body):
        return self.client.post("/api/location", json={"session_id": self.sid, "token": self.token, **body}).json()

    def test_custom_zip(self):
        self.start(["आप क्या काम करते हैं?", "Since when?", "Why?"], "hi"); self.assertTrue(self.v["ask_location"]); self.assertTrue(self.send(**at(X))["saved"])
        self.speak("मेरी चाय की दुकान है"); self.do("say", test_custom.yes("चाय की दुकान", "चाय की दुकान"), text="मेरी चाय की दुकान है"); self.do("skip")
        z = self.files(); self.assertEqual(sorted(z), ["location.txt", "person_16k.wav", "questions_and_answers.txt", "transcript.txt"])
        qa, tr = z["questions_and_answers.txt"].decode("utf-8-sig"), z["transcript.txt"].decode("utf-8-sig")
        self.assertIn("1. आप क्या काम करते हैं?\r\n   Answer: चाय की दुकान\r\n", qa); self.assertIn("2. Since when?\r\n   Answer: (skipped)", qa); self.assertIn("3. Why?\r\n   Answer: (not answered yet)", qa)
        self.assertIn("Bot: आप क्या काम करते हैं?\r\n", tr); self.assertIn("Person: मेरी चाय की दुकान है\r\n", tr); self.assertIn("Pune", z["location.txt"].decode())
        self.assertEqual(z["person_16k.wav"], (self.dir / "person_16k.wav").read_bytes())
        for secret in (self.token, self.saved()["token_sha256"]):
            self.assertNotIn(secret, "".join(v.decode("utf-8", "ignore") for v in z.values()))

    def test_custom_typed_and_continued_elsewhere(self):
        self.start(); self.send(**at(X)); self.assertNotIn("ask_location", self.get().json()); self.do("later")
        self.v = self.get(q="?resume=1").json(); self.assertTrue(self.v["ask_location"]); self.assertTrue(self.send(**at(Y))["saved"]); self.do("skip")
        z = self.files(); t = z["location.txt"].decode(); self.assertNotIn("person_16k.wav", z); self.assertLess(t.index("Pune"), t.index("Part 2 of 2")); self.assertLess(t.index("Part 2 of 2"), t.index("Bengaluru"))

    def test_custom_page_loaded_again_before_the_position_came(self):
        self.start(); self.send(status="timeout"); self.assertTrue(self.get().json()["ask_location"]); self.send(**at(X)); self.assertNotIn("ask_location", self.get().json())
        self.assertEqual(self.files()["location.txt"].decode().count("Recorded:"), 1)

    test_location_with_custom_voice = None               # without this flag the place is asked at the first spoken answer; with it at Start:

    def test_custom_place_is_asked_at_start(self):
        self.start(); self.assertTrue(self.v["ask_location"]); self.send(**at(X)); self.assertFalse(self.speak("hello")["ask_location"]); self.do("reply", test_custom.more(), text="hello")
        self.assertEqual(len(json.loads((self.dir / "location.json").read_text())["captures"]), 1); self.files()
        rest = "\n".join(self.box.world.prompts) + self.printed.getvalue() + (self.dir / "custom.json").read_text()       # never to Gemini, never in the log
        for w in ("18.52", "73.85", "Pune"):
            self.assertNotIn(w, rest)

    def test_custom_zip_flag(self):
        self.start(); sid = self.sid
        for self.sid in ("ffffffffffff", "x", "..%2f"):
            self.files(404)
        self.sid = sid; os.environ["CHATBOT_LOCATION_ZIP"] = "0"; self.files(404); self.start(); self.assertNotIn("ask_location", self.v)


if __name__ == "__main__":
    unittest.main()
