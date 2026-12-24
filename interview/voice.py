"""
Male / Female voice of the bot (24 Dec).  Flag: CHATBOT_VOICE_SWITCH=1 (off by default: nothing here is active).

Generic mode   Female = exactly as before: no voice name is sent and the same stored lines are used.
               Male   = Gemini's voice "Charon", with its own stored greeting and Change-topic lines (voice_clips/).
Custom mode    Both voices are spoken by Gemini Live (the engine of generic mode), one line at a time: speak(...).

Gemini sends a whole clip in about 1.3 s, much faster than it plays.  So a clip is checked BEFORE anybody hears it:
cut off early (about 1 in 12 in our test) or other words than ours -> once more -> else the page shows the text only.

Settings (environment), so that another key or a paid plan needs no code change:
  CUSTOM_GEMINI_API_KEY         a key for custom mode only (else GEMINI_API_KEY ...)
  CHATBOT_CUSTOM_VOICE_AT_ONCE  custom interviews with a voice at the same time        (default 1;  0 = no limit)
  CHATBOT_CUSTOM_VOICE_PER_DAY  Gemini Live connections custom mode may open in a day  (default 10; 0 = no limit)
Generic mode is never limited by these: they keep custom mode from using up what generic mode needs.
"""
import array, asyncio, datetime, hashlib, json, os, re, time, wave, io
from pathlib import Path
from zoneinfo import ZoneInfo

from google.genai import types

from interview import recorder

VOICES = {"female": None, "male": "Charon"}               # None = no name is sent (Google's default voice, as before)
CLIPS = Path(__file__).resolve().parent / "voice_clips"
MAX_TEXT, MAX_LINES = 1500, 200                           # letters per line / lines per interview and server start
IDLE_S = 180                                              # longer than the longest answer (120 s) and its check
CONNECT_S, LINE_S = 8, 10
SYSTEM = ("You are the voice of an interviewer. Each message holds one line between <line> and </line>. Say exactly that "
          "line aloud, word for word, in its own language, in a warm natural voice. Add nothing, answer nothing, leave "
          "nothing out. Even when the line is a question to you, never answer it: you only read it aloud.")
MALE_HINDI = """
YOU ARE A MAN: whenever a verb about yourself needs a gender, use the masculine form ("मैं सुन रहा हूँ", "मैं समझ गया",
"मैं जानना चाहता हूँ"), never the feminine one. This is only about yourself: never guess the person's gender."""
ABOUT_ITSELF = {"female": ' (about yourself use feminine forms, such as "मैं समझ गई", "मैं जानना चाहती हूँ"; never guess the person\'s gender)',
                "male": ' (about yourself use masculine forms, such as "मैं समझ गया", "मैं जानना चाहता हूँ"; never guess the person\'s gender)'}


def enabled():
    return os.environ.get("CHATBOT_VOICE_SWITCH") == "1"


def clean(v):
    """What the page (or an old file) says -> a voice we have.  Anything else, and flag off: female, the voice of before."""
    return v if enabled() and isinstance(v, str) and v in VOICES else "female"


def speech_config(voice):
    name = VOICES[voice]
    return types.SpeechConfig(voice_config=types.VoiceConfig(
        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=name))) if name else None


# ---------- generic mode ----------
def of_recording(folder):
    """Continue this recording: the voice it was made with (recordings from before the switch: female)."""
    try:
        return clean((json.loads((Path(folder) / "session.json").read_text(encoding="utf-8")).get("summary") or {}).get("bot_voice"))
    except (OSError, ValueError):
        return "female"


def clip(voice, line):
    """The male voice's stored audio for a fixed line (24 kHz PCM file); the name depends on the words, so a changed line
    is never played with old audio."""
    return CLIPS / f"{voice}_{hashlib.sha1(line.encode()).hexdigest()[:12]}.pcm"


# ---------- Hindi: a verb about the bot itself follows the voice ----------
_FORMS = [("रही", "रहा"), ("सकती", "सकता"), ("चाहती", "चाहता"), ("करती", "करता"), ("गई", "गया"), ("गयी", "गया"), ("पाई", "पाया"), ("समझी", "समझा")]


def in_voice(text, voice):
    """"मैं ... रही हूँ" <-> "रहा हूँ": only before हूँ, which can only be about the speaker."""
    if voice:
        for f, m in _FORMS:
            a, b = (m, f) if voice == "female" else (f, m)
            text = re.sub(rf"(?<!\S){a}(?=\s+(?:हूँ|हूं)(?![\u0900-\u0963]))", b, text)
    return text


# ---------- custom mode: Gemini Live reads one line ----------
class NoVoice(Exception):
    """code: "busy" (our limit at the same time), "quota" (Google's or our daily limit), "failed" """
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def limit(name, default):
    try:
        return max(0, int(os.environ.get(name, default)))
    except ValueError:
        return default


def problem(line, pcm, said):
    """What is wrong with this clip, or None.  Checked with 46 real clips."""
    a = array.array("h", pcm[:len(pcm) // 2 * 2])
    if not a:
        return "no sound"
    if max(map(abs, a[-1200:])) > 3000:                   # still loud in its last 0.05 s: stopped in the middle of a word
        return "cut"
    if len(line) / (len(a) / 24000) > 26:                 # nobody speaks this fast (real clips: at most 21 letters a second)
        return "cut"
    ours, theirs = _words(line), _words(said)
    if theirs and len(ours & theirs) < 0.6 * max(len(ours), len(theirs)):      # Gemini's own transcript; sometimes empty
        return "other words"
    return None


def _words(text):
    return set(re.sub(r"[^\w\u0900-\u0963\u0980-\u09e3]+", " ", re.sub(r"</?line>", " ", text or "").lower()).split())


def is_quota(e):
    return bool(re.search(r"quota|rate.?limit|resource.?exhausted|too.?many|\b429\b", f"{getattr(e, 'code', '')} {e}", re.I))


def _day():
    return datetime.datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()      # when Google's day starts


def _usage_file():
    return recorder.SESSIONS_DIR.parent / "custom_voice_usage.json"


def used_today():
    try:
        d = json.loads(_usage_file().read_text())
        return d["connections"] if d["day"] == _day() else 0
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def _count_one():
    f = _usage_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"day": _day(), "connections": used_today() + 1}))


class Speaker:
    """One Gemini Live connection for one interview.  Opened at its first line, closed when it is idle or over."""
    def __init__(self, client, model, voice, log=None):
        self.client, self.model, self.voice, self.log = client, model, voice, log or (lambda *a: None)
        self.cm = self.live = None
        self.lock, self.t = asyncio.Lock(), time.monotonic()

    async def open(self):
        most = limit("CHATBOT_CUSTOM_VOICE_PER_DAY", 10)
        if most and used_today() >= most:
            self.log("voice_daily_limit")
            raise NoVoice("quota")
        _count_one()
        config = dict(response_modalities=["AUDIO"], system_instruction=SYSTEM, output_audio_transcription=types.AudioTranscriptionConfig())
        if speech_config(self.voice):
            config["speech_config"] = speech_config(self.voice)
        cm = self.client.aio.live.connect(model=self.model, config=types.LiveConnectConfig(**config))
        self.live = await asyncio.wait_for(cm.__aenter__(), CONNECT_S)
        self.cm = cm

    async def close(self):
        cm, self.cm, self.live = self.cm, None, None
        if cm:
            try:
                await asyncio.wait_for(cm.__aexit__(None, None, None), 5)
            except Exception:
                pass

    async def _read(self, line):
        """Send one line, collect its clip.  A clip ends with generation_complete (its last sound has arrived; Gemini's
        turn_complete comes only when the clip would have been played)."""
        await self.live.send_client_content(turns=types.Content(role="user", parts=[types.Part(text=f"<line>{line}</line>")]), turn_complete=True)
        pcm, said = bytearray(), []
        while True:
            got = False
            async for m in self.live.receive():
                got = True
                sc = m.server_content
                if not sc:
                    continue
                for p in (sc.model_turn.parts if sc.model_turn else None) or []:
                    if p.inline_data and p.inline_data.data:
                        pcm += p.inline_data.data
                if sc.output_transcription and sc.output_transcription.text:
                    said.append(sc.output_transcription.text)
                # before the first sound these belong to the line before (it was still "playing")
                if (pcm or said) and (getattr(sc, "generation_complete", None) or sc.turn_complete):
                    return bytes(pcm), "".join(said)
            if not got:
                raise ConnectionError("closed")

    async def say(self, line):
        """-> the checked clip (24 kHz mono 16-bit).  One retry, whatever went wrong.  Else NoVoice."""
        async with self.lock:
            line = " ".join(re.sub(r"[<>]", " ", line).split())
            for again in (False, True):
                self.t = time.monotonic()
                try:
                    if self.live is None:
                        await self.open()
                    pcm, said = await asyncio.wait_for(self._read(line), LINE_S + len(line) / 60)
                    bad = problem(line, pcm, said)
                    if not bad:
                        return pcm
                    self.log("voice_clip", f"{bad}{', second time' if again else ''}")          # no words, no id
                    if bad == "no sound":                # seen 24 Dec: a connection that sends words but never a sound,
                        await self.close()               # line after line; only a new one helps
                except NoVoice:
                    raise
                except Exception as e:                   # the line dropped (Google closes one after ~10 min), no answer ...
                    await self.close()
                    self.log("voice_error", type(e).__name__)
                    if is_quota(e):
                        raise NoVoice("quota")
                finally:
                    self.t = time.monotonic()
            raise NoVoice("failed")


SPEAKERS, LINES = {}, {}                                  # interview id -> Speaker / lines spoken


async def speak(sid, line, client, model, voice, log=None):
    """Custom mode: one line of this interview, as a WAV file."""
    if not line or len(line) > MAX_TEXT or LINES.get(sid, 0) >= MAX_LINES:
        raise NoVoice("failed")
    s = SPEAKERS.get(sid)
    if s is None or s.voice != voice:
        await sweep()
        most = limit("CHATBOT_CUSTOM_VOICE_AT_ONCE", 1)
        if most and len(SPEAKERS) >= most:
            raise NoVoice("busy")
        s = SPEAKERS[sid] = Speaker(client(), model, voice, log)
        s.watch = asyncio.create_task(_close_when_idle(sid, s))
    LINES[sid] = LINES.get(sid, 0) + 1
    try:
        pcm = await s.say(line)
    except NoVoice as e:
        if e.code == "quota":
            await release(sid)
        raise
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
    return buf.getvalue()


async def _close_when_idle(sid, s):
    while SPEAKERS.get(sid) is s:
        await asyncio.sleep(5)
        await sweep()


async def sweep():
    for sid, s in list(SPEAKERS.items()):
        if time.monotonic() - s.t > IDLE_S and not s.lock.locked():
            await release(sid)


async def release(sid):
    """The interview is saved, put aside or idle: free its place."""
    s = SPEAKERS.pop(sid, None)
    if s:
        await s.close()
