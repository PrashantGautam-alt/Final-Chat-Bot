"""
Custom mode (23 Dec): a guided interview with the user's own questions.  Flag: CHATBOT_CUSTOM=1 (off by default).
Skip button: CHATBOT_CUSTOM_SKIP (on unless "0").

    interview/out/sessions_custom/<id>/custom.json      questions, answers, replies, state (after every step)
                                       person_16k.wav   all voice replies in one file, in order (only if they spoke)
                                       location.json    only with CHATBOT_LOCATION=1

THIS code owns the interview: the current question is always the first one still "pending", and a question stops being
pending in exactly one place, CustomInterview._close(): answered, or skipped by the user.  The model (custom_llm.py)
only judges a reply.  Generic mode's code and folders are not used or changed.
A session needs its id AND its secret token (we keep the token's SHA-256 only); without it every address says 404.
"""
import asyncio, json, os, re, secrets, time, wave
from pathlib import Path
from urllib.parse import unquote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from google import genai

from interview import custom_llm, location, location_zip, questions_file, recorder, voice
from interview.precheck import precheck
from interview.prompts import EMERGENCY_LINE, FIXED_CAPTIONS
from interview.run_interview import CHATBOT_DIR, load_key, load_keys
from interview.session import LIVE_MODEL

FILE = "custom.json"
MAX_QUESTIONS, MAX_Q_CHARS, MAX_REPLY_CHARS = 20, 500, 4000
MAX_AUDIO_BYTES, MAX_VOICE_S = 20_000_000, 300
AUDIO = {"to_pcm16k": None, "pcm_check": None}      # web.py gives its own two functions (same checks as generic mode)
LLM_SLOTS = asyncio.Semaphore(int(os.environ.get("CHATBOT_CUSTOM_LLM_SLOTS", "3")))   # never crowd out generic mode
LOCKS, CLIENTS, TURN = {}, {}, {"n": 0}
router = APIRouter()


def enabled():
    return os.environ.get("CHATBOT_CUSTOM") == "1"


def skip_allowed():
    return os.environ.get("CHATBOT_CUSTOM_SKIP", "1") != "0"


def root():
    return recorder.SESSIONS_DIR.parent / "sessions_custom"


def log(kind, detail=""):
    print(f"custom: {kind} {detail}".rstrip(), flush=True)     # never ids, words or answers


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


# ---------- the interview itself: no web, no model, no files ----------
class CustomInterview:
    """states: asking -> checking -> asking | confirm | check_failed ... -> review -> saved"""
    def __init__(self, data):
        self.d = data

    @classmethod
    def new(cls, sid, questions, lang, token, bot_voice=None):
        qs = [{"id": f"q{i + 1}", "text": t, "status": "pending", "answer": None, "edited_by_user": False, "replies": []}
              for i, t in enumerate(questions)]
        it = cls({"version": 1, "session_id": sid, "lang": lang, "created": _now(), "updated": _now(), "state": "asking",
                  "current": "q1", "rev": 0, "saved_for_later": False, "questions": qs, "voice": [], "messages": [],
                  "token_sha256": location.token_hash(token), **({"bot_voice": bot_voice} if bot_voice else {})})
        it._ask()
        return it

    @property
    def state(self):
        return self.d["state"]

    @property
    def bot_voice(self):
        """Chosen before the start and never changed.  None = no switch then (or the flag is off): the browser's voice."""
        return self.d.get("bot_voice") if voice.enabled() else None

    @property
    def q(self):
        """The current question: the first one still pending (None = all done)."""
        return next((q for q in self.d["questions"] if q["status"] == "pending"), None)

    def _need(self, *states):
        if self.state not in states:
            raise Refused(409, "That is not possible right now")

    def _say(self, who, text, q=None):
        self.d["messages"].append({"who": who, "text": text, "q": (q or self.q or {}).get("id")})

    def _ask(self, lead=""):
        """Put the current question on screen, or go to the review when none is left.  lead = the warm sentence before it."""
        q = self.q
        self.d["current"] = q["id"] if q else None
        if q is None:
            self.d["state"] = "review"
        elif q.get("suggestion"):                        # an earlier reply seems to answer it: the person decides
            self._say("bot", f"{lead} {q['text']}".strip())
            q["proposed"] = q.pop("suggestion")
            self.d["state"] = "confirm"
        else:
            self._say("bot", f"{lead} {q['text']}".strip())
            self.d["state"] = "asking"

    def _close(self, status, answer=None, edited=False, lead=""):
        """THE ONLY PLACE where a question ends and the next one starts."""
        q = self.q
        q.update(status=status, answer=answer, edited_by_user=edited)
        q.pop("proposed", None); q.pop("suggestion", None)
        self._ask(lead)

    def reply(self, text, voice_turn=None):
        self._need("asking", "check_failed")
        r = {"by": "voice" if voice_turn else "text", "sent_text": text}
        if voice_turn:
            r["turn"], r["transcript"] = voice_turn, self.voice(voice_turn).get("transcript", "")
        self.q["replies"].append(r)
        self._say("you", text)
        self.d["state"] = "checking"

    def said(self, text, voice_turn=None):
        """Spoken interview: a reply, or the spoken yes / no to "I understood ..., is that right?".  -> does it need a check?"""
        if self.state == "confirm":
            if voice_turn:
                self.voice(voice_turn)
            w = custom_llm.squash(text)
            if w in custom_llm.YES or w in custom_llm.NO:
                self._say("you", text)
                self.confirm(self.q["proposed"]) if w in custom_llm.YES else self.reject()
                return False
            self.q.pop("proposed", None)                 # they said it again in other words: judge that
            self.d["state"] = "asking"
        self.reply(text, voice_turn)
        return True

    def voice(self, turn):
        v = next((v for v in self.d["voice"] if v["turn"] == turn), None)
        if v is None or v["question"] != self.q["id"]:
            raise Refused(400, "Unknown voice message")
        return v

    def question_for_model(self):
        q = self.q
        return {"question": q["text"], "replies": [r["sent_text"] for r in q["replies"]],
                "asked": [r["follow_up"] for r in q["replies"] if r.get("follow_up")],
                "others": {o["id"]: o["text"] for o in self.d["questions"] if o["status"] == "pending" and o is not q},
                "lang": self.d["lang"], "voice": self.bot_voice}

    def judged(self, v):
        """The model's (validated) opinion about the last reply."""
        self._need("checking")
        q = self.q
        q["replies"][-1]["result"] = v["verdict"]
        lead = self.d["reaction"] = v.get("reaction") or ""
        for o in self.d["questions"]:
            if o is not q and o["status"] == "pending" and o["id"] in v["suggestions"]:
                o["suggestion"] = v["suggestions"][o["id"]]
        if v["verdict"] == "answered":
            self._close("answered", v["answer"], lead=lead)
        elif v["verdict"] == "confirm":
            q["proposed"] = v["answer"]
            self.d["state"] = "confirm"
        else:
            q["replies"][-1].update(missing=v["missing"], follow_up=v["follow_up"])
            self._say("bot", f"{lead} {v['follow_up']}".strip())
            self.d["state"] = "asking"

    def judge_failed(self):
        self._need("checking")
        self.q["replies"][-1]["result"] = "check failed"
        self.d["state"] = "check_failed"                 # the reply is kept; same question; the person may retry

    def retry(self):
        self._need("check_failed")
        self.d["state"] = "checking"

    def confirm(self, text):
        self._need("confirm")
        self._close("answered", text, edited=text != self.q["proposed"])

    def reject(self):
        """"No, ask me again": same question."""
        self._need("confirm")
        q = self.q
        q.pop("proposed", None)
        n = sum(1 for m in self.d["messages"] if m["q"] == q["id"] and m["who"] == "bot")
        f = custom_llm.FALLBACK[self.d["lang"]]
        self._say("bot", f[n % len(f)].format(q=q["text"]))
        self.d["state"] = "asking"

    def skip(self):
        self._need("asking", "check_failed", "confirm")
        self._close("skipped by user")

    def edit(self, qid, text):
        self._need("review")
        q = next((q for q in self.d["questions"] if q["id"] == qid), None)
        if q is None:
            raise Refused(400, "Unknown question")
        if text != q["answer"]:
            q.update(answer=text, status="answered", edited_by_user=True)

    def save(self):
        self._need("review")
        self.d["state"] = "saved"

    def view(self):
        """What the page may see."""
        q = self.q
        return {"session_id": self.d["session_id"], "state": self.state, "lang": self.d["lang"], "rev": self.d["rev"],
                "allow_skip": skip_allowed(), "current": self.d["current"], "proposed": q.get("proposed") if q else None,
                **({"bot_voice": self.bot_voice} if self.bot_voice else {}), "messages": self.d["messages"], "reaction": self.d.get("reaction", ""), "saved_for_later": self.d["saved_for_later"],
                "questions": [{k: x[k] for k in ("id", "text", "status", "answer", "edited_by_user")} for x in self.d["questions"]]}


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ---------- files ----------
def store(it):
    d = root() / it.d["session_id"]
    it.d["rev"] += 1
    it.d["updated"] = _now()
    tmp = d / (FILE + ".part")
    tmp.write_text(json.dumps(it.d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, d / FILE)


def load_only(sid, token):
    if not enabled() or not isinstance(sid, str) or not recorder.SAFE_ID.match(sid):
        raise Refused(404, "Not found")
    try:
        data = json.loads((root() / sid / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refused(404, "Not found")
    if not location.token_ok(token, data.get("token_sha256")):
        raise Refused(404, "Not found")
    return CustomInterview(data)


def load(sid, token):
    it = load_only(sid, token)
    if it.state == "checking":                           # we hold the session's lock, so no check is running: the
        it.judge_failed()                                # server stopped in the middle of one.  The reply is there.
    return it


def append_voice(folder, pcm):
    """Add one voice reply to person_16k.wav (same format and gaps as generic mode) -> (start_s, end_s)."""
    f, old = Path(folder) / recorder.AUDIO_FILE, b""
    if f.exists():
        with wave.open(str(f), "rb") as w:
            old = w.readframes(w.getnframes()) + b"\x00\x00" * int(recorder.GAP_SECONDS * 16000)
    tmp = f.with_suffix(".wav.part")
    recorder.write_wav(tmp, old + pcm, 16000)
    os.replace(tmp, f)
    return round(len(old) / 32000, 2), round((len(old) + len(pcm)) / 32000, 2)


# ---------- the model ----------
def client():
    """CUSTOM_GEMINI_API_KEY (environment or .env) if there is one: then custom mode cannot use up generic mode's limit."""
    key = os.environ.get("CUSTOM_GEMINI_API_KEY", "").strip()
    env = CHATBOT_DIR / ".env"
    if not key and env.exists():
        m = re.search(r"^CUSTOM_GEMINI_API_KEY=(.+)$", env.read_text(), re.M)
        key = m.group(1).strip().strip("\"'") if m else ""
    if not key:
        keys = load_keys() or [load_key()]
        key = keys[TURN["n"] % len(keys)]
        TURN["n"] += 1
    if key not in CLIENTS:
        CLIENTS[key] = genai.Client(api_key=key, http_options={"api_version": "v1beta"})
    return CLIENTS[key]


async def run_check(it):
    try:
        async with LLM_SLOTS:
            m = it.question_for_model()
            it.judged(await custom_llm.check(client(), m["question"], m["replies"], m["others"], m["lang"], m["asked"], log=log, voice=m["voice"]))
    except Exception as e:
        log("check_failed", type(e).__name__)
        it.judge_failed()


async def read_voice(request, limit_s=MAX_VOICE_S):
    data = await request.body()
    if len(data) < 1000:
        raise Refused(400, "That recording was too short")
    if len(data) > MAX_AUDIO_BYTES:
        raise Refused(413, "That recording is too long")
    try:
        pcm = await asyncio.to_thread(AUDIO["to_pcm16k"], data)
    except Exception:
        raise Refused(400, "Could not read the recording")
    problem = AUDIO["pcm_check"](pcm)
    if problem:
        raise Refused(400, problem)
    return pcm[:limit_s * 32000]


async def to_text(pcm):
    import io
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm)
    try:
        async with LLM_SLOTS:
            return await custom_llm.transcribe(client(), buf.getvalue(), log=log)
    except Exception as e:
        log("transcribe_failed", type(e).__name__)
        return ""


# ---------- web addresses ----------
def text_of(v, limit, what):
    t = v.strip() if isinstance(v, str) else ""
    if not t:
        raise Refused(400, f"Please give {what}")
    if len(t) > limit:
        raise Refused(400, f"Too long (at most {limit} letters)")
    return t


def answer(fn):
    """Errors -> clean JSON; nothing personal in the log."""
    async def wrapped(request: Request):
        try:
            return await fn(request)
        except Refused as e:
            return JSONResponse({"error": e.message}, status_code=e.status)
        except Exception as e:
            log("error", f"{fn.__name__} {type(e).__name__}")
            return JSONResponse({"error": "Something went wrong. Please try again."}, status_code=500)
    return wrapped


async def json_body(request):
    try:
        b = await request.json()
    except ValueError:
        b = None
    if not isinstance(b, dict):
        raise Refused(400, "Bad request")
    return b


@router.post("/api/custom/transcribe")
@answer
async def api_transcribe(request):
    """A question spoken while making the list: text only, the audio is not kept."""
    if not enabled():
        raise Refused(404, "Not found")
    return {"text": await to_text(await read_voice(request, 120))}


def page_flags():
    """Told to custom.js in its script tag (web.py)."""
    return ' data-questions-file="1"' if questions_file.enabled() else ""


@router.post("/api/custom/questions")
@answer
async def api_questions(request):
    """A .txt file -> its questions, for the person to check.  Starts nothing and keeps nothing.
    The file name comes in a header: an address would end up in web.log."""
    if not enabled() or not questions_file.enabled():
        raise Refused(404, "Not found")
    raw = b""
    async for part in request.stream():
        raw += part
        if len(raw) > questions_file.MAX_BYTES:          # do not read the rest of a huge file
            break
    try:
        return {"questions": questions_file.parse(raw, unquote(request.headers.get("x-file-name", "")), MAX_QUESTIONS, MAX_Q_CHARS)}
    except questions_file.BadFile as e:
        log("file_refused", e.code)
        raise Refused(e.status, e.message(request.query_params.get("lang")))


@router.post("/api/custom/start")
@answer
async def api_start(request):
    if not enabled():
        raise Refused(404, "Not found")
    b = await json_body(request)
    if location.refused(b.get("location_allowed")):
        raise Refused(403, location.NOT_ALLOWED)
    qs = b.get("questions")
    if not isinstance(qs, list) or not 1 <= len(qs) <= MAX_QUESTIONS:
        raise Refused(400, f"Please give 1 to {MAX_QUESTIONS} questions")
    qs = [text_of(q, MAX_Q_CHARS, "a question") for q in qs]
    sid, token = secrets.token_hex(6), secrets.token_urlsafe(32)
    (root() / sid).mkdir(parents=True)
    it = CustomInterview.new(sid, qs, b.get("lang") if b.get("lang") in custom_llm.LANG else "en", token,
                             voice.clean(b.get("bot_voice")) if voice.enabled() else None)
    store(it)
    if location.zip_enabled():                           # each sitting asks for its place at once, also when nothing is spoken
        location.register(sid, root() / sid, token)
    return {**it.view(), "token": token, **asks_place(sid)}


def asks_place(sid):
    return {"ask_location": True} if location.wanted(sid) else {}


@router.get("/api/custom/{sid}")
@answer
async def api_get(request):
    sid = request.path_params["sid"]
    async with LOCKS.setdefault(sid, asyncio.Lock()):
        it = load(sid, request.headers.get("x-session-token"))
        if request.query_params.get("resume") == "1" and it.d["saved_for_later"]:
            it.d["saved_for_later"] = False
            location.OPEN.pop(sid, None)                 # a new sitting: its next voice reply gets its own location
            store(it)
            if location.zip_enabled():
                location.register(sid, root() / sid, request.headers.get("x-session-token"))
        return {**it.view(), **asks_place(sid)}


@router.get("/api/custom/{sid}/zip")
@answer
async def api_zip(request):
    """24 Dec, CHATBOT_LOCATION_ZIP=1: the interview in one file, for whoever has its id (as in generic mode)."""
    sid = request.path_params["sid"]
    d = root() / sid
    if not enabled() or not location.zip_enabled() or not recorder.SAFE_ID.match(sid) or not (d / FILE).is_file():
        raise Refused(404, "Not found")
    return Response(await asyncio.to_thread(location_zip.interview_zip, d), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="interview_{sid}.zip"', "Cache-Control": "no-store"})


@router.post("/api/custom/{sid}/voice")
@answer
async def api_voice(request):
    """One spoken reply: saved FIRST, then transcribed.  The page shows the words for correction before sending them."""
    sid, token = request.path_params["sid"], request.headers.get("x-session-token")
    async with LOCKS.setdefault(sid, asyncio.Lock()):
        load(sid, token)._need("asking", "check_failed", "confirm")
    pcm = await read_voice(request)
    async with LOCKS.setdefault(sid, asyncio.Lock()):
        it = load(sid, token)
        it._need("asking", "check_failed", "confirm")
        start, end = await asyncio.to_thread(append_voice, root() / sid, pcm)
        v = {"turn": len(it.d["voice"]) + 1, "question": it.q["id"], "start_s": start, "end_s": end, "transcript": ""}
        it.d["voice"].append(v)
        store(it)
        new_place = location.enabled() and sid not in location.OPEN
        if new_place:
            location.register(sid, root() / sid, token)
        v["transcript"] = await to_text(pcm)
        store(it)
        return {"turn": v["turn"], "transcript": v["transcript"], "rev": it.d["rev"], "ask_location": new_place}


@router.post("/api/custom/{sid}/speech")
@answer
async def api_speech(request):
    """One line in the interview's voice -> WAV.  Changes nothing in the interview; without a voice the page shows the text."""
    sid = request.path_params["sid"]
    it = load_only(sid, request.headers.get("x-session-token"))
    if not it.bot_voice:
        raise Refused(404, "Not found")
    text = (await json_body(request)).get("text")
    try:
        wav = await voice.speak(sid, text.strip() if isinstance(text, str) else "", client, LIVE_MODEL, it.bot_voice, log)
    except voice.NoVoice as e:
        log("no_voice", e.code)
        return JSONResponse({"error": "No voice", "code": e.code}, status_code={"busy": 503, "quota": 429}.get(e.code, 502))
    return Response(wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.post("/api/custom/{sid}/{action}")
@answer
async def api_action(request):
    sid, action = request.path_params["sid"], request.path_params["action"]
    token = request.headers.get("x-session-token")
    b = await json_body(request)
    async with LOCKS.setdefault(sid, asyncio.Lock()):
        it = load(sid, token)
        if b.get("rev") != it.d["rev"]:                  # double tap / old tab: show the real state, change nothing
            return JSONResponse({"error": "The page was not up to date", "view": it.view()}, status_code=409)
        extra = {}
        it.d["reaction"] = ""                            # it belongs to one reply only
        if action in ("reply", "say"):
            text = text_of(b.get("text"), MAX_REPLY_CHARS, "an answer")
            check = it.said(text, b.get("turn")) if action == "say" else it.reply(text, b.get("turn")) or True
            if precheck(text)["category"] == "danger":
                extra["danger"] = FIXED_CAPTIONS[EMERGENCY_LINE][it.d["lang"]]
            if check:
                store(it)                                # on disk before the model is asked
                await run_check(it)
        elif action == "retry":
            it.retry()
            await run_check(it)
        elif action == "confirm":
            it.confirm(text_of(b.get("text"), MAX_REPLY_CHARS, "an answer"))
        elif action == "reject":
            it.reject()
        elif action == "skip":
            if not skip_allowed():
                raise Refused(403, "Skip is switched off")
            it.skip()
        elif action == "edit":
            it.edit(b.get("question"), text_of(b.get("text"), MAX_REPLY_CHARS, "an answer"))
        elif action == "save":
            it.save()
            await voice.release(sid)
        elif action == "later":
            it.d["saved_for_later"] = True
            await voice.release(sid)
        else:
            raise Refused(404, "Not found")
        store(it)
        return {**it.view(), **extra}
