"""
Test helper (23 Dec): a FAKE Gemini and a throw-away recordings folder, so tests need no key, no internet, no quota and
never touch interview/out.  Used by test_baseline.py, test_location.py and test_custom.py.  Not used by the app.
"""
import array, asyncio, io, json, math, os, shutil, tempfile, wave
from pathlib import Path
from types import SimpleNamespace as NS

os.environ.setdefault("GEMINI_API_KEY", "fake-key-for-tests")

from google import genai                                              # noqa: E402
from interview import admin, captions, handsfree, recorder, session, web     # noqa: E402

BOT_PCM = b"\x10\x00" * 2400                     # 0.1 s of bot voice, 24 kHz
HEARD = "আজ সকালে আমি বাজারে গিয়েছিলাম অনেক ভিড় ছিল"
SAID = "বাজারে কী কী কিনলেন, একটু বলুন তো?"


ENDS = ("কথা বলতে চান?", "কথা বলব?", "চালিয়ে যেতে চান?", "बात करना चाहेंगे?", "बात करें?", "आगे बढ़ना चाहेंगे?", "আরেকটু এগোব?", "और आगे बढ़ें?")      # "end or continue?"


def tone(seconds, hz=440, amp=8000):
    """A voice stand-in: 16 kHz mono 16-bit sine (always the same bytes)."""
    n = int(seconds * 16000)
    return array.array("h", [int(amp * math.sin(2 * math.pi * hz * i / 16000)) for i in range(n)]).tobytes()


def quiet(seconds):
    return b"\x00\x00" * int(seconds * 16000)


def wav_bytes(pcm, rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm)
    return buf.getvalue()


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        return w.readframes(w.getnframes())


def _msg(**sc):
    base = dict(input_transcription=None, output_transcription=None, model_turn=None, interrupted=None, turn_complete=None)
    return NS(session_resumption_update=None, go_away=None, voice_activity=None, tool_call=None,
              server_content=NS(**{**base, **sc}) if sc else None)


class FakeLive:
    """One Gemini Live connection.  Voice, then ~0.4 s of quiet -> transcript + safety flag; our answer -> the reply."""
    def __init__(self, config, world):
        self.q, self.world = asyncio.Queue(), world
        world.configs.append(config)
        self.reads = config.realtime_input_config is None      # 24 Dec: custom mode's voice: it only reads lines aloud
        if self.reads:
            self.mute = "SILENT" in world.trouble and not world.trouble.remove("SILENT")
            return
        self._ws = NS(close=self._drop)
        det = config.realtime_input_config.automatic_activity_detection
        self.ptt = bool(det.disabled)
        self.asks = any(f.name == "report_turn" for t in config.tools or [] for f in t.function_declarations)      # custom mode on the live conversation
        self.voiced = self.silent = 0

    async def _drop(self, **kw):
        self.q.put_nowait(ConnectionError("1011 test drop"))

    def _reply(self):
        self.q.put_nowait(_msg(model_turn=NS(parts=[NS(inline_data=NS(data=BOT_PCM))])))
        self.q.put_nowait(_msg(output_transcription=NS(text=SAID)))
        self.q.put_nowait(_msg(turn_complete=True))

    # ---------- custom mode on the live conversation (custom_live.py): says the last line it is given, word for word ----------
    def _say(self, text):
        """world.live = what goes wrong with the next replies: "silent", "notext", "marks", "cut" ... (one word per reply)"""
        w = self.world
        if "ay nothing now" in text:
            return
        line = text.split("\n")[-1] if "\n" in text else SAID
        bad = w.live.pop(0) if w.live else ""
        for word, n in (("STALLONCE", 1), ("STALLALWAYS", 99)):          # the page tests ask for trouble in the question itself
            if word in line:
                w.asked[word] = w.asked.get(word, 0) + 1
                bad = "silent" if w.asked[word] <= n else ""
        if bad == "silent":
            return
        w.said.append(line)
        if bad == "cut":                                 # Gemini stops after its first words
            self.q.put_nowait(_msg(model_turn=NS(parts=[NS(inline_data=NS(data=BOT_PCM))])))
            self.q.put_nowait(_msg(output_transcription=NS(text="খুব ভালো")))
            self.q.put_nowait(_msg(generation_complete=True))
            return self.q.put_nowait(_msg(turn_complete=True))
        self.q.put_nowait(_msg(model_turn=NS(parts=[NS(inline_data=NS(data=BOT_PCM * 5))])))
        if bad != "notext":
            self.q.put_nowait(_msg(output_transcription=NS(text=f"<<{line}>> [SYSTEM NOTE]" if bad == "marks" else line)))
        if bad == "open":                                # its sound is still coming
            return
        self.q.put_nowait(_msg(generation_complete=True))
        self.q.put_nowait(_msg(turn_complete=True))

    def _report(self, demanded=False):
        w = self.world
        a = w.report(w.said[-1] if w.said else "")
        if a == "twice":
            a = {"category": "none", "result": "answered"}
            self._call(a)
        if a == "audio first":                           # its voice comes just before the report
            self.q.put_nowait(_msg(model_turn=NS(parts=[NS(inline_data=NS(data=BOT_PCM))])))
            self.q.put_nowait(_msg(output_transcription=NS(text="UNREPORTED")))
            a = {"category": "none", "result": "answered"}
        if a is None or (a == "late" and not demanded):  # it speaks without its report
            if not demanded:
                self.q.put_nowait(_msg(model_turn=NS(parts=[NS(inline_data=NS(data=BOT_PCM))])))
                self.q.put_nowait(_msg(output_transcription=NS(text="UNREPORTED")))
            return
        self._call({"category": "none", "result": "answered"} if a == "late" else a)

    def _call(self, args):
        m = _msg()
        m.tool_call = NS(function_calls=[NS(id="f1", name="report_turn", args=args)])
        self.q.put_nowait(m)

    async def send_client_content(self, turns=None, turn_complete=True):
        items = turns if isinstance(turns, list) else [turns]
        self.world.prompts += [p.text for t in items for p in t.parts]
        if getattr(self, "asks", False):
            text = items[-1].parts[0].text
            if turn_complete:
                self._report(demanded=True) if "Call report_turn" in text else self._say(text)
            return
        if self.reads:
            return self._read_aloud(items[0].parts[0].text)
        if turn_complete:
            self._reply()

    def _read_aloud(self, text):
        """A quiet clip of a believable length; world.trouble = what goes wrong with the next lines (one word per line)."""
        line = text.replace("<line>", "").replace("</line>", "")
        self.world.lines.append(line)
        bad = self.world.trouble.pop(0) if self.world.trouble and self.world.trouble[0] != "SILENT" else ""
        for word, n in (("CUTONCE", 1), ("CUTALWAYS", 99)):    # the page tests ask for trouble in the question itself
            if word in line and self.world.lines.count(line) <= n:
                bad = "cut"
        if bad == "drop":
            raise ConnectionError("1006 abnormal closure")
        if bad == "quota" or "QUOTA" in line:
            raise RuntimeError("1011 You exceeded your current quota, please check your plan")
        if bad == "late":                                      # what is left of the line before comes first
            self.q.put_nowait(_msg(turn_complete=True))
        pcm = b"\x10\x00" * int(24000 * len(line) / 22) if bad != "cut" else b"\x00\x20" * 24000 * 9
        if not self.mute:
            self.q.put_nowait(_msg(model_turn=NS(parts=[NS(inline_data=NS(data=pcm))])))
        self.q.put_nowait(_msg(output_transcription=NS(text="<line>I am a machine.</line>" if bad == "words" else text)))
        self.q.put_nowait(_msg(generation_complete=True))
        self.q.put_nowait(_msg(turn_complete=True))

    async def send_tool_response(self, function_responses):
        self.world.prompts.append(json.dumps(function_responses[0].response, ensure_ascii=False))
        if self.asks:
            text = function_responses[0].response["result"]
            return self._reply() if "FREE CONVERSATION" not in text and self.world.free else self._say(text)
        self._reply()

    async def send_realtime_input(self, audio=None, activity_start=None, activity_end=None, audio_stream_end=None):
        if self.ptt:
            if activity_end is not None:
                self.q.put_nowait(_msg(input_transcription=NS(text=HEARD)))
                self._reply()
            return
        if audio is None:
            return
        a = array.array("h", audio.data)
        if a and math.sqrt(sum(x * x for x in a) / len(a)) > 400:
            self.voiced, self.silent = self.voiced + 1, 0
        elif self.voiced:
            self.silent += 1
            if self.silent == 20:
                self.voiced = self.silent = 0
                if self.asks:
                    self.world.free = self.world.free or any("FREE CONVERSATION:" in p for p in self.world.prompts)
                    if self.world.heard:
                        self.q.put_nowait(_msg(input_transcription=NS(text=self.world.heard)))
                    return self._report()
                self.q.put_nowait(_msg(input_transcription=NS(text=HEARD)))
                m = _msg()
                m.tool_call = NS(function_calls=[NS(id="f1", name="report_safety", args={"category": "none", "language": "bn"})])
                self.q.put_nowait(m)

    async def receive(self):
        while True:
            m = await self.q.get()
            if isinstance(m, Exception):                 # the line breaks
                raise m
            yield m


class World:
    """What the fake saw, and how its text model answers (tests replace `answer`)."""
    def __init__(self):
        self.prompts, self.calls = [], 0
        self.configs, self.lines, self.trouble = [], [], []    # Live connections, lines read aloud, what goes wrong next
        self.said, self.live, self.asked, self.heard, self.free = [], [], {}, HEARD, False      # custom_live.py: see _say and _report
        self.report = lambda said: {"category": "none", "result": "wants_to_end" if any(said.endswith(x) for x in ENDS) else "answered"}
        self.answer = lambda contents: {"language": "bn", "kind": "answer", "topic_done": False, "wants_to_stop": False,
                                        "immediate_danger": False, "detail": "", "person_info": {}, "category": "none"}

    def client(self, *a, **k):
        world = self

        class CM:
            def __init__(self, config):
                self.config = config

            async def __aenter__(self):
                return FakeLive(self.config, world)

            async def __aexit__(self, *e):
                pass

        async def generate_content(model, contents, config=None):
            world.calls += 1
            world.prompts += [c for c in (contents if isinstance(contents, list) else [contents]) if isinstance(c, str)]
            r = world.answer(contents)
            if isinstance(r, Exception):
                raise r
            return NS(text=r if isinstance(r, str) else json.dumps(r, ensure_ascii=False))
        return NS(aio=NS(live=NS(connect=lambda model, config: CM(config)), models=NS(generate_content=generate_content)))


class Sandbox:
    """Every folder the app writes to points at a temporary folder; genai.Client is the fake."""
    def __enter__(self):
        self.out = Path(tempfile.mkdtemp(prefix="chatbot_test_"))
        self.world = World()
        s, h = self.out / "sessions", self.out / "sessions_hindi"
        (self.out / "audio_cache").mkdir()
        self._old = []
        for mod, name, val in [(recorder, "SESSIONS_DIR", s), (recorder, "SESSIONS_DIR_HI", h),
                               (session, "SESSIONS_DIR", s), (session, "SESSIONS_DIR_HI", h),
                               (web, "SESSIONS_DIR", s), (web, "SESSIONS_DIR_HI", h),
                               (web, "NAME_INDEX", self.out / "recording_names.csv"),
                               (session, "OUT_DIR", self.out), (session, "AUDIO_CACHE_DIR", self.out / "audio_cache"),
                               (captions, "CACHE_PATH", self.out / "caption_cache.json"),
                               (admin, "DIR", self.out / "admin"),       # NEVER the real admin account
                               (genai, "Client", self.world.client)]:
            self._old.append((mod, name, getattr(mod, name)))
            setattr(mod, name, val)
        for g in ("greeting|" + handsfree.GREETING, "greeting|" + handsfree.GREETING_HI,
                  handsfree.CHANGE_LEAD, handsfree.CHANGE_LEAD_HI):          # stored voice lines, as on the server
            session._cache_file(session.LIVE_MODEL, g).write_bytes(BOT_PCM)
        return self

    def __exit__(self, *e):
        for mod, name, val in self._old:
            setattr(mod, name, val)
        shutil.rmtree(self.out, ignore_errors=True)


class Page:
    """Plays the hands-free page over /ws_live."""
    def __init__(self, client, **start):
        self.ws, self.log = client.websocket_connect("/ws_live"), []
        self.start = {"type": "start", "lang": "bn", **start}

    def __enter__(self):
        self.ws.__enter__()
        self.ws.send_json(self.start)
        self.started = self.until("started", "error")
        return self

    def __exit__(self, *e):
        self.ws.__exit__(*e)

    def until(self, *kinds):
        """Read messages up to one of these types (everything read is kept in .log)."""
        while True:
            m = self.ws.receive()
            if m.get("bytes") is not None:
                self.log.append("audio"); continue
            if m.get("type") == "websocket.close":
                raise AssertionError(f"closed while waiting for {kinds}; saw {self.log}")
            d = json.loads(m["text"])
            self.log.append(d["type"])
            if d["type"] in kinds:
                return d

    def speak(self, seconds=1.2, hz=440):
        pcm = tone(seconds, hz) + quiet(0.6)
        for i in range(0, len(pcm), 640):
            self.ws.send_bytes(pcm[i:i + 640])

    def send(self, **m):
        self.ws.send_json(m)
