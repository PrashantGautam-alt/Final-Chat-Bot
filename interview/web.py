"""
Voice page for the interview engine (D25) with our own design (no Gradio).  Runs on this Mac only.

  cd chatbot && .venv/bin/python -m interview.web      -> open http://127.0.0.1:7861

How it works (simple):
  - The page (interview/web/index.html) records the answer in the browser (webm/opus) and POSTs it here.
  - We convert it with ffmpeg to 16 kHz mono PCM and call the SAME engine as the terminal test:
    Interview.answer_audio().  The reply comes back as text + voice (WAV, base64) + session stats (D33).
  - The page plays the voice, animates the orb, and shows the conversation, session panel and summary.
  - FastAPI runs on one event loop, so the engine's live connection simply stays open between requests.
    A lock makes sure only one turn runs at a time.  One conversation at a time (local use).
  - Robustness round (D28/D29, 26 Nov): observer captions (/api/translate, Hindi or English), silent/short
    recordings caught here without calling Gemini, per-stage timing in every reply, what the code decided
    (not Bengali / did not make sense / danger) sent to the page, computer voice in Bengali, Hindi or English.
FICTIONAL data only (free-tier API).  Fallback page: interview/page.py (Gradio).
"""
import array, asyncio, base64, io, json, math, os, re, shutil, struct, subprocess, time, unicodedata, wave, zipfile
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response

from google import genai

from interview.session import Interview
from interview.handsfree import HandsFree, SILENCE_MS
from interview.prompts import TOPICS
from interview.captions import translate
from interview.recorder import SESSIONS_DIR, SESSIONS_DIR_HI, SAFE_ID, SAFE_NAME, recover
from interview.run_interview import load_key, load_keys, speak_to_pcm16k, has_computer_voice
from interview import admin, admin_questions, custom, custom_live, fixed_questions, location, location_zip, storage, voice      # 23-24 Dec: CHATBOT_CUSTOM, _CUSTOM_LIVE, _FIXED_QUESTIONS, _LOCATION, _LOCATION_ZIP, _VOICE_SWITCH (off by default)

HERE = Path(__file__).resolve().parent
app = FastAPI()
app.include_router(location.router)
app.include_router(location_zip.router)
app.include_router(custom_live.router)                  # before custom.router: its addresses are more general
app.include_router(custom.router)
app.include_router(admin.router)
app.include_router(admin_questions.router)              # 24 Dec: CHATBOT_ADMIN_QUESTIONS (off by default)
LOCK = asyncio.Lock()
STATE = {"iv": None}
CAPTION_CLIENT = {"c": None, "clients": {}, "n": 0}     # 7 Dec: captions rotate over all keys (was key 1 only)
VOICES = {"bn": "Piya", "hi": "Lekha", "en": "Rishi"}   # macOS voices, for testing without a speaker
MIN_SECONDS = 0.5                                       # shorter than this = not an answer
SILENCE_RMS = 60                                        # 16-bit level; quieter than this = nothing was said


def pcm_check(pcm):
    """Catch empty / too short / silent recordings HERE: no API call, instant, clear message (edge cases E1, E2)."""
    seconds = len(pcm) / 32000
    if seconds < MIN_SECONDS:
        return f"That recording was too short ({seconds:.1f} s). Keep the mic on while you speak."
    samples = array.array("h", pcm[: len(pcm) // 2 * 2])
    rms = math.sqrt(sum(s * s for s in samples[::4]) / max(1, len(samples[::4])))
    if rms < SILENCE_RMS:
        return "I could not hear anything. Please check the microphone and speak a little louder."
    return None


def wav_b64(pcm24k):
    """Gemini's reply voice (24 kHz mono 16-bit PCM) -> WAV file -> base64 text for the page."""
    if not pcm24k:
        return None
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm24k)
    return base64.b64encode(buf.getvalue()).decode()


def to_pcm16k(data):
    """Browser recording (webm/opus or any format ffmpeg reads) -> 16 kHz mono 16-bit PCM."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "s16le", "-ar", "16000", "-ac", "1", "pipe:1"],
                       input=data, capture_output=True, check=True)
    return r.stdout


def topics_meta():
    return [{"id": k, "en": en, "personal": personal} for k, (en, _, personal) in TOPICS.items() if not k.startswith("r_")]


def error(msg, code=502):
    return JSONResponse({"error": msg}, status_code=code)


async def close():
    iv, STATE["iv"] = STATE["iv"], None
    if iv:
        if not iv.done:                               # abandoned (restart / new conversation): still keep the recordings
            iv.stop_reason = iv.stop_reason or "left before the end"
            iv.finish_recording()
        try:
            await iv.__aexit__(None, None, None)
        except Exception:
            pass


async def turn(pcm, via=None, t_req=None, prep_s=None, original=None, content_type=None, source="mic"):
    """One answer -> engine -> reply (+ closing and summary when the engine decides to stop)."""
    iv = STATE["iv"]
    if iv is None or iv.done:
        return error("No conversation is running. Press Start", 409)
    try:
        r = await iv.answer_audio(pcm, original=original, content_type=content_type, source=source)
    except asyncio.TimeoutError:
        return error("The assistant took too long to answer (free tier busy). Please answer again.", 504)
    except Exception as e:
        return error(f"The assistant did not answer ({type(e).__name__})")
    out = {"heard": r["heard"], "said": r["said"], "stats": r["stats"],
           "turn": iv.turn_no, "done": r["done"], "via": via, "events": r["events"], "language": r["language"],
           "kind": r["kind"], "ignored": r["ignored"], "danger": r["danger"], "replaced": r["replaced"],
           "profile": r.get("profile")}
    audio = r["audio"]
    if r["done"]:
        out.update(closing=r["closing"], summary=r["summary"], stop_reason=iv.stop_reason)
        audio += r["closing_audio"]
        await close()
    out["audio"] = wav_b64(audio)
    timing = dict(r.get("timing") or {})
    if prep_s is not None:
        timing["prep_s"] = prep_s                     # ffmpeg / computer voice on our side
    if t_req is not None:
        timing["server_total_s"] = round(time.perf_counter() - t_req, 2)
    out["timing"] = timing
    return out


@app.get("/")
async def index():
    """demo_conversational: the same page; hands-free by default, ?mode=ptt = push-to-talk (decided in the page)."""
    # no-cache: phones must not keep showing an old copy of the page after an update (field report 7 Dec)
    page = HERE / "web" / "index.html"
    extra = [name for name, on in FEATURE_SCRIPTS.items() if on()]
    if extra:                                            # 23 Dec: new features switched on: the same page + their scripts
        tags = "".join(f'<script src="/feature/{name}?v={page_build()}"{SCRIPT_FLAGS.get(name, str)()}></script>\n' for name in extra)
        return Response(page.read_text(encoding="utf-8").replace("</body>", tags + "</body>"),
                        media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})
    return FileResponse(page, headers={"Cache-Control": "no-cache"})


SCRIPT_FLAGS = {"fixed.js": admin_questions.page_flag, "custom.js": custom.page_flags, "location.js": location.page_flags}
FEATURE_SCRIPTS = {"location.js": location.enabled, "location_required.js": location.required, "location_zip.js": location.zip_enabled, "voice.js": voice.enabled, "custom_live.js": lambda: custom_live.enabled() or fixed_questions.enabled(),
                   "fixed.js": fixed_questions.enabled, "admin.js": admin.enabled, "custom.js": lambda: custom.enabled() and not fixed_questions.enabled()}   # script -> is its flag on?
custom.AUDIO.update(to_pcm16k=to_pcm16k, pcm_check=pcm_check)


@app.get("/feature/{name}")
async def feature_script(name: str):
    if name not in FEATURE_SCRIPTS or not FEATURE_SCRIPTS[name]():
        return error("Not found", 404)
    return FileResponse(HERE / "web" / name, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/topics")
async def topics():
    return {"topics": topics_meta()}


@app.post("/api/start")
async def start(location_allowed: str = ""):
    if location.refused(location_allowed == "1"):        # 24 Dec: CHATBOT_LOCATION_REQUIRED
        return error(location.NOT_ALLOWED, 403)
    async with LOCK:
        await close()
        try:
            t0 = time.perf_counter()
            iv = Interview(load_key(), log_name="web_chat")
            await iv.__aenter__()
            connect_s = round(time.perf_counter() - t0, 2)     # opening the Gemini Live connection
            STATE["iv"] = iv
            r = await iv.start()
        except Exception as e:
            await close()
            return error(f"Could not connect to the assistant ({type(e).__name__})")
    timing = dict(r.get("timing") or {}, connect_s=connect_s)
    return {"said": r["said"], "audio": wav_b64(r["audio"]), "stats": r["stats"], "timing": timing,
            "session_id": iv.session_id, **location.started_fields(iv.recorder)}


@app.post("/api/page_timing")
async def page_timing(request: Request):
    """The wait the PERSON felt, measured in the browser (finished speaking -> bot's voice starts).  Saved next to the
    recording as page_timing.jsonl, so latency is measured from real use, not only on the server."""
    body = await request.json()
    d = session_dir(str(body.get("session_id") or ""))
    if d is None:
        return error("No such session", 404)
    row = {k: body.get(k) for k in ("turn", "felt_s", "request_s", "decode_s", "via", "kind")}
    with open(d / "page_timing.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {"ok": True}


@app.post("/api/answer")
async def answer(request: Request):
    t_req = time.perf_counter()
    data = await request.body()
    if len(data) < 1000:
        return error("That recording was too short", 400)
    try:
        pcm = await asyncio.to_thread(to_pcm16k, data)
    except subprocess.CalledProcessError:
        return error("Could not read the recording", 400)
    problem = pcm_check(pcm)
    if problem:
        return error(problem, 400)
    prep = round(time.perf_counter() - t_req, 2)
    async with LOCK:
        return await turn(pcm, t_req=t_req, prep_s=prep, original=data,
                          content_type=request.headers.get("content-type"), source="mic")


@app.post("/api/answer_tts")
async def answer_tts(request: Request):
    """Backup when nobody speaks Bengali: the Mac Bengali voice speaks the text, and that AUDIO is sent."""
    t_req = time.perf_counter()
    body = await request.json()
    text = (body.get("text") or "").strip()
    lang = body.get("voice") if body.get("voice") in VOICES else "bn"
    if not text:
        return error("Type a sentence first", 400)
    if not has_computer_voice():
        return error("The computer voice works only on macOS. Use the microphone.", 501)
    pcm = await asyncio.to_thread(speak_to_pcm16k, text, VOICES[lang])
    prep = round(time.perf_counter() - t_req, 2)
    async with LOCK:
        if STATE["iv"]:
            STATE["iv"]._note("computer_voice_text", {"text": text, "voice": VOICES[lang]})   # log what was typed
        via = "computer voice" + ("" if lang == "bn" else f" ({'Hindi' if lang == 'hi' else 'English'})")
        return await turn(pcm, via=via, t_req=t_req, prep_s=prep, source=f"computer voice ({VOICES[lang]})")


# ---------- recordings (step 2, D34): served by strict name only, no path tricks ----------
def session_dir(sid):
    if not SAFE_ID.match(sid or ""):
        return None
    for root in (SESSIONS_DIR, SESSIONS_DIR_HI):         # Bengali and Hindi conversations live in separate folders
        d = root / sid
        if d.is_dir():
            return d
    return None


@app.get("/api/session/{sid}/status")
async def session_status(sid: str):
    """7 Dec: after the page lost its connection it asks whether the conversation was saved (no personal data)."""
    d = session_dir(sid)
    if d is None:
        return error("No such session", 404)
    meta = d / "session.json"
    if not meta.is_file():
        return {"finished": False}
    try:
        m = json.loads(meta.read_text(encoding="utf-8"))
    except Exception:
        return {"finished": False}
    return {"finished": True, "ok": bool((m.get("files") or {}).get("person")), "session_id": sid,
            "person_seconds": m.get("real_speech_seconds", 0), "language": "hi" if d.parent == SESSIONS_DIR_HI else "bn",
            "conversation": bool((m.get("files") or {}).get("conversation"))}


@app.get("/api/session/{sid}/file/{name}")
async def session_file(sid: str, name: str):
    d = session_dir(sid)
    if d is None or not SAFE_NAME.match(name) or name in location.PRIVATE_FILES or not (d / name).is_file():
        return error("No such recording", 404)
    return FileResponse(d / name)


NAME_INDEX = SESSIONS_DIR.parent / "recording_names.csv"   # 11 Dec: every name given at the end (sid, folder, name)
RESERVED = {"person_16k", "conversation_24k", "session", "page_timing"}


def clean_name(text):
    """11 Dec: the name the person typed -> a safe file name (any script: Bengali, Hindi, English; no paths)."""
    s = unicodedata.normalize("NFC", str(text or ""))
    s = re.sub(r"\.wav\s*$", "", s.strip(), flags=re.IGNORECASE)
    out = "".join(ch if unicodedata.category(ch)[0] in "LMN" or ch in "-_" else ("_" if ch.isspace() or ch in ".,()" else "")
                  for ch in s)
    out = re.sub(r"_+", "_", out).strip("_-")[:60]
    return out + "_rec" if out.lower() in RESERVED else out


@app.post("/api/session/{sid}/name")
async def name_recording(sid: str, request: Request):
    """11 Dec (field): at the end the person may name their recording.  The server keeps person_16k.wav and adds the
    same file under the chosen name (a hard link: no extra space), notes it in session.json and recording_names.csv.
    The page then downloads it to the phone under that name."""
    d = session_dir(sid)
    if d is None:
        return error("No such session", 404)
    meta_f, src = d / "session.json", d / "person_16k.wav"
    if not meta_f.is_file() or not src.is_file():
        return error("The recording is not saved yet", 409)
    try:
        body = await request.json()
    except Exception:
        body = {}
    name = clean_name(body.get("name"))
    if not name:
        return error("Please type a name (letters or numbers)", 400)
    m = json.loads(meta_f.read_text(encoding="utf-8"))
    dst = d / f"{name}.wav"
    old = m.get("recording_file")
    if old and old != dst.name and Path(old).stem not in RESERVED and (d / old).is_file() and "/" not in old:
        (d / old).unlink()
    if not dst.exists():
        try:
            os.link(src, dst)
        except OSError:
            shutil.copyfile(src, dst)
    m["recording_name"], m["recording_file"] = name, dst.name
    m.setdefault("files", {})["named"] = dst.name
    m["named_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    tmp = meta_f.with_suffix(".json.part")
    tmp.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, meta_f)
    new_index = not NAME_INDEX.exists()
    with open(NAME_INDEX, "a", encoding="utf-8") as f:
        if new_index:
            f.write("named_at,session_id,folder,name,file\n")
        f.write(f'{m["named_at"]},{sid},{d.parent.name},"{name}",{dst.name}\n')
    print(f"recording named: {sid} -> {dst.name}", flush=True)
    return {"ok": True, "name": name, "file": dst.name}


@app.get("/api/session/{sid}/zip")
async def session_zip(sid: str):
    """Everything from one conversation in one file (to hand over to the lab)."""
    d = session_dir(sid)
    if d is None:
        return error("No such session", 404)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(d.iterdir()):
            if f.is_file() and SAFE_NAME.match(f.name) and f.name not in location.PRIVATE_FILES:
                z.write(f, f"{sid}/{f.name}")
        if (d / "questions_and_answers.txt").is_file():  # 24 Dec: an interview of custom mode (custom_live.py)
            z.write(d / "questions_and_answers.txt", f"{sid}/questions_and_answers.txt")
        if location.zip_enabled():                       # 24 Dec: all other files stay the same
            z.writestr(f"{sid}/{location_zip.NAME}", await asyncio.to_thread(location_zip.text, d))
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="session_{sid}.zip"'})


@app.post("/api/translate")
async def translate_api(request: Request):
    """Observer captions (D28): {"texts": [...], "lang": "hi"|"en"} -> {"captions": [...]}.  Runs outside the
    conversation lock, in parallel with the voice playing; on failure the page simply shows no caption."""
    body = await request.json()
    texts = [str(t or "") for t in (body.get("texts") or [])][:40]
    lang = body.get("lang", "hi")
    if lang not in ("hi", "en"):
        return error("lang must be hi or en", 400)
    # 7 Dec: the free tier limits text requests per key's project; captions for everyone used to land on key 1 and
    # starve key 1's conversations' safety checks (429s in the human test).  Rotate over all keys instead.
    keys = load_keys() or [load_key()]
    key = keys[CAPTION_CLIENT["n"] % len(keys)]
    CAPTION_CLIENT["n"] += 1
    client = CAPTION_CLIENT["clients"].get(key)
    if client is None:
        client = CAPTION_CLIENT["clients"][key] = genai.Client(api_key=key, http_options={"api_version": "v1beta"})
    try:
        return {"captions": await translate(client, texts, lang)}
    except Exception as e:
        return error(f"Captions unavailable ({type(e).__name__})")


def page_build():
    """7 Dec: the build tag written in index.html (PAGE_BUILD = '...').  Phones keep old copies of the page in open
    tabs; the page compares this tag with its own and reloads, and the server refuses to start an old copy."""
    try:
        m = re.search(r"PAGE_BUILD\s*=\s*'([^']+)'", (HERE / "web" / "index.html").read_text(encoding="utf-8"))
        return m.group(1) if m else ""
    except OSError:
        return ""


OLD_PAGE_MSG = ("This page is an old copy. Please RELOAD it (pull down, or the browser's ⟳ button), then press Start. "
                "পেজটি পুরনো, রিলোড করুন। · पेज पुराना है, रीलोड करें।")


@app.get("/api/info")
async def info():
    return {"computer_voice": has_computer_voice(), "page_build": page_build()}


@app.post("/api/end")
async def end():
    async with LOCK:
        await close()
    return {"ok": True}


# ---------- streaming (D37): one live connection per page ----------
# page -> server: {"type":"start"} | {"type":"answer","mime":...} followed by one binary message (the recording)
#                 | {"type":"answer_tts","text":...,"voice":...} | {"type":"end"}
# server -> page: binary messages = pieces of the bot's voice (24 kHz 16-bit mono PCM), as early as safely possible
#                 (held until the safety gate allows), then ONE json message: started / result / error / ended
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    alive = {"ok": True}

    async def send_audio(piece):
        """Never raises: a closed page must not look like a Gemini failure to the engine (that would reconnect)."""
        if alive["ok"] and piece:
            try:
                await ws.send_bytes(piece)
            except Exception:
                alive["ok"] = False

    async def send_json(obj):
        if alive["ok"]:
            try:
                await ws.send_json(obj)
            except Exception:
                alive["ok"] = False

    async def ws_turn(pcm, via=None, t_req=None, prep_s=None, original=None, content_type=None, source="mic"):
        iv = STATE["iv"]
        if iv is None or iv.done:
            return await send_json({"type": "error", "status": 409, "error": "No conversation is running. Press Start"})
        try:
            r = await iv.answer_audio(pcm, original=original, content_type=content_type, source=source, stream=send_audio)
        except asyncio.TimeoutError:
            return await send_json({"type": "error", "status": 504,
                                    "error": "The assistant took too long to answer (free tier busy). Please answer again."})
        except Exception as e:
            return await send_json({"type": "error", "status": 502, "error": f"The assistant did not answer ({type(e).__name__})"})
        out = {"type": "result", "heard": r["heard"], "said": r["said"], "stats": r["stats"], "turn": iv.turn_no,
               "done": r["done"], "via": via, "events": r["events"], "language": r["language"], "kind": r["kind"],
               "ignored": r["ignored"], "danger": r["danger"], "replaced": r["replaced"], "profile": r.get("profile"),
               "streamed": r.get("streamed")}
        if r["done"]:
            out.update(closing=r["closing"], summary=r["summary"], stop_reason=iv.stop_reason)
            await close()
        timing = dict(r.get("timing") or {})
        if prep_s is not None:
            timing["prep_s"] = prep_s
        if t_req is not None:
            timing["server_total_s"] = round(time.perf_counter() - t_req, 2)
        out["timing"] = timing
        await send_json(out)

    pending = None
    try:
        while alive["ok"]:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if msg.get("text"):
                m = json.loads(msg["text"])
                kind = m.get("type")
                if kind == "start":
                    async with LOCK:
                        await close()
                        try:
                            t0 = time.perf_counter()
                            iv = Interview(load_key(), log_name="web_chat")
                            await iv.__aenter__()
                            connect_s = round(time.perf_counter() - t0, 2)
                            STATE["iv"] = iv
                            r = await iv.start()
                        except Exception as e:
                            await close()
                            await send_json({"type": "error", "status": 502,
                                             "error": f"Could not connect to the assistant ({type(e).__name__})"})
                            continue
                    await send_audio(r["audio"])
                    await send_json({"type": "started", "said": r["said"], "stats": r["stats"], "session_id": iv.session_id,
                                     "timing": dict(r.get("timing") or {}, connect_s=connect_s)})
                elif kind == "answer":
                    pending = m                       # the recording follows as a binary message
                elif kind == "answer_tts":
                    t_req = time.perf_counter()
                    text = (m.get("text") or "").strip()
                    lang = m.get("voice") if m.get("voice") in VOICES else "bn"
                    if not text or not has_computer_voice():
                        await send_json({"type": "error", "status": 400, "error": "Type a sentence first (computer voice: macOS only)"})
                        continue
                    pcm = await asyncio.to_thread(speak_to_pcm16k, text, VOICES[lang])
                    prep = round(time.perf_counter() - t_req, 2)
                    async with LOCK:
                        if STATE["iv"]:
                            STATE["iv"]._note("computer_voice_text", {"text": text, "voice": VOICES[lang]})
                        via = "computer voice" + ("" if lang == "bn" else f" ({'Hindi' if lang == 'hi' else 'English'})")
                        await ws_turn(pcm, via=via, t_req=t_req, prep_s=prep, source=f"computer voice ({VOICES[lang]})")
                elif kind == "end":
                    async with LOCK:
                        await close()
                    await send_json({"type": "ended"})
            elif msg.get("bytes") is not None and pending is not None:
                t_req = time.perf_counter()
                data, mime, pending = msg["bytes"], pending.get("mime"), None
                if len(data) < 1000:
                    await send_json({"type": "error", "status": 400, "error": "That recording was too short"})
                    continue
                try:
                    pcm = await asyncio.to_thread(to_pcm16k, data)
                except subprocess.CalledProcessError:
                    await send_json({"type": "error", "status": 400, "error": "Could not read the recording"})
                    continue
                problem = pcm_check(pcm)
                if problem:
                    await send_json({"type": "error", "status": 400, "error": problem})
                    continue
                prep = round(time.perf_counter() - t_req, 2)
                async with LOCK:
                    await ws_turn(pcm, t_req=t_req, prep_s=prep, original=data, content_type=mime, source="mic")
    except WebSocketDisconnect:
        pass


# ---------- hands-free (D40): the microphone streams continuously; Gemini notices turn ends ----------
# page -> server: binary = microphone, 16 kHz mono 16-bit PCM (small pieces, only when the page lets it through)
#                 json {"type":"start"} | {"type":"barge","turn":id,"played_ms":ms} (person talked over the bot)
#                 | {"type":"played","turn":id,"played_ms":ms} (after Gemini's own interruption)
#                 | {"type":"tts","text":...,"voice":"bn|hi|en"} (computer voice, for testing) | {"type":"end"}
# server -> page: binary = 4-byte turn id (little-endian) + reply voice (24 kHz mono 16-bit PCM)
#                 json started / person_speaking / heard_partial / thinking / interrupted / turn / bot_line /
#                 tts_done / notice / error / ended
# Field use (several people at once, e.g. through the public tunnel): every page connection has its OWN conversation.
# One person pressing Start no longer closes anybody else's.  max_live() caps how many run at the same time (they all
# share one Google project's limits); the next person gets a clear "all lines busy" message instead of a broken call.
MAX_PER_KEY = int(os.environ.get("CHATBOT_MAX_PER_KEY", "4"))   # free tier: 15 text requests/min per model per project


def max_live():
    """CHATBOT_MAX_SESSIONS if set, else 4 per key (keys from different Google projects)."""
    fixed = os.environ.get("CHATBOT_MAX_SESSIONS")
    return int(fixed) if fixed else MAX_PER_KEY * len(load_keys())
LIVE = {"n": 0}                                         # conversations open now (counted before connecting: no race)
OPEN_SIDS = {}                                          # 17 Dec: recording id -> {"close": fn, "done": Event} (open now)
CONTINUE_MAX_AGE_S = int(os.environ.get("CHATBOT_CONTINUE_MAX_AGE_S", str(6 * 3600)))


def folder_of(sid, lang):
    return (SESSIONS_DIR_HI if lang == "hi" else SESSIONS_DIR) / sid


def continue_problem(sid, lang):
    """17 Dec: "Continue this recording" - only an existing, recently saved recording of this language that has no
    conversation open now.  Returns what is wrong (for the page), or None."""
    if not isinstance(sid, str) or not SAFE_ID.match(sid):
        return "This recording cannot be continued."
    meta = folder_of(sid, lang) / "session.json"
    try:
        recover(meta.parent)                             # 25 Dec: the server was killed during this custom interview
    except Exception as e:                               # its files are damaged: leave them as they are
        print(f"a stopped interview could not be prepared for Continue ({type(e).__name__})", flush=True)
        return "This recording cannot be continued."
    if not meta.exists():
        return "This recording cannot be continued (not found)."
    if (meta.parent / "questions.json").exists():        # 24 Dec: an interview of custom mode: never go on with generic questions
        problem = fixed_questions.continue_problem(meta.parent)
        if problem:
            return problem
    if time.time() - meta.stat().st_mtime > CONTINUE_MAX_AGE_S:
        return "This recording is too old to continue. Please start a new conversation."
    return None
KEY_USE = {}                                            # key -> conversations on it now (several keys: least-busy first)



async def close_hf(hf):
    """Close one hands-free conversation; an unfinished one still keeps its recording (saved off the event loop)."""
    if hf is None:
        return
    if not hf.done:
        hf.stop_reason = hf.stop_reason or "left before the end"
        hf.done = True
        try:
            await asyncio.to_thread(hf.finish_recording)
        except Exception:
            pass
    try:
        await hf.__aexit__(None, None, None)
    except Exception:
        pass


@app.get("/api/load")
async def load():
    """How many conversations are running now (for the operator; no personal data)."""
    return {"live": LIVE["n"], "max": max_live(), "keys": len(load_keys()),
            "per_key": sorted(KEY_USE.values(), reverse=True)}


@app.websocket("/ws_live")
async def ws_live(ws: WebSocket):
    await ws.accept()
    alive = {"ok": True}
    me = {"hf": None, "tts": None, "slot": False, "key": None}

    async def release():
        """Close this page's conversation (once) and free its place."""
        hf, me["hf"] = me["hf"], None
        sid = getattr(hf, "session_id", None)
        entry = OPEN_SIDS.get(sid) if sid else None
        if entry is not None and entry["close"] is not release:
            entry = None
        if me["slot"]:
            me["slot"] = False
            LIVE["n"] -= 1
        if me["key"] is not None:
            KEY_USE[me["key"]] = max(0, KEY_USE.get(me["key"], 1) - 1)
            me["key"] = None
        await close_hf(hf)
        if entry is not None:                            # its files are written now: it may be continued
            if OPEN_SIDS.get(sid) is entry:
                OPEN_SIDS.pop(sid, None)
            entry["done"].set()

    async def out_audio(turn_id, pcm):
        if alive["ok"] and pcm:
            try:
                await ws.send_bytes(struct.pack("<I", turn_id) + pcm)
            except Exception:
                alive["ok"] = False

    async def out_json(obj):
        if alive["ok"]:
            try:
                await ws.send_json(obj)
            except Exception:
                alive["ok"] = False
        if obj.get("type") == "ended" and me["hf"] is not None:
            asyncio.ensure_future(release())

    async def speak_tts(hf, text, lang):
        """Computer voice in place of the microphone (the page pauses its mic meanwhile), streamed at real speed,
        then 2 s of silence so Gemini notices the end of the turn."""
        pcm = await asyncio.to_thread(speak_to_pcm16k, text, VOICES[lang])
        hf.input_source = f"computer voice ({VOICES[lang]})"
        hf._note("computer_voice_text", {"text": text, "voice": VOICES[lang]})
        pcm += b"\x00\x00" * 32000
        t_next = time.perf_counter()
        for i in range(0, len(pcm), 640):
            await hf.feed(pcm[i:i + 640])
            t_next += 0.02
            await asyncio.sleep(max(0, t_next - time.perf_counter()))
        hf.input_source = "mic"
        await out_json({"type": "tts_done"})

    try:
        while alive["ok"]:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            hf = me["hf"]
            if msg.get("bytes") is not None:
                if hf is not None and not hf.closed:
                    await hf.feed(msg["bytes"])
                continue
            if not msg.get("text"):
                continue
            m = json.loads(msg["text"])
            kind = m.get("type")
            if kind == "ping":                           # 7 Dec: the page's heartbeat (detects a dead phone connection)
                await out_json({"type": "pong"})
                continue
            if kind == "start":
                lang = m.get("lang") if m.get("lang") in ("bn", "hi") else "bn"   # 7 Dec: Bengali or Hindi
                ua = ws.headers.get("user-agent") or ""
                if "Mozilla" in ua and m.get("page") != page_build():
                    # an old copy of the page (kept by the phone's browser): it lacks the new buttons -> reload first
                    print(f"refused start from an old page copy (page={m.get('page')!r}): {ua[:90]}", flush=True)
                    await out_json({"type": "error", "error": OLD_PAGE_MSG, "reload": True})
                    continue
                if location.refused(m.get("location_allowed")):      # 24 Dec: CHATBOT_LOCATION_REQUIRED
                    await out_json({"type": "error", "error": location.NOT_ALLOWED})
                    continue
                await release()                          # this page's previous conversation only
                cont = m.get("continue")                 # 17 Dec: "Continue this recording" (same folder)
                items = custom_live.items_from_page(m["custom"]) if "custom" in m and custom_live.enabled() and not fixed_questions.enabled() else None      # 24 Dec: custom mode
                if "custom" in m and (items is None or cont):
                    await out_json({"type": "error", "error": "These questions could not be used. Please choose the file again."})
                    continue
                fixed = m.get("fixed") is True and not cont        # 24 Dec: custom mode with the fixed questions
                if fixed:
                    try:
                        if not fixed_questions.enabled():
                            raise fixed_questions.BadFile("switched off")
                        fixed_questions.load()
                    except fixed_questions.BadFile as e:
                        print(f"fixed_questions.json: {e}", flush=True)
                        await out_json({"type": "error", "error": "Custom mode is not ready just now. Please use Generic, or tell the person in charge."})
                        continue
                if cont:
                    old = OPEN_SIDS.get(cont) if isinstance(cont, str) else None
                    if old is not None:                  # still open (the phone lost its line and the server has not
                        # noticed) or still saving: close it, wait for its files
                        # 24 Dec, new modes only: a reload asks for the end first; while that is being saved, only wait
                        if not (old["hf"].done and (fixed_questions.enabled() or location.required())):
                            await old["close"]()
                        try:
                            await asyncio.wait_for(old["done"].wait(), 60)
                        except asyncio.TimeoutError:
                            await out_json({"type": "error", "error": "The recording is still being saved. Please try "
                                                                      "again in a minute.", "continue_failed": True})
                            continue
                    problem = continue_problem(cont, lang)
                    if problem:
                        await out_json({"type": "error", "error": problem, "continue_failed": True})
                        continue
                if (fixed or cont and (folder_of(cont, lang) / "questions.json").exists()) and not storage.room(folder_of("", lang)):
                    print("storage: a custom interview was refused, the disk is (almost) full", flush=True)      # 25 Dec
                    await out_json({"type": "error", "error": storage.NO_ROOM})
                    continue
                if LIVE["n"] >= max_live():
                    await out_json({"type": "error", "error": "All lines are busy right now. Please try again in a "
                                                              "few minutes."})
                    continue
                LIVE["n"] += 1
                me["slot"] = True
                folder = (SESSIONS_DIR_HI if lang == "hi" else SESSIONS_DIR) / cont if cont else None
                bot_voice = voice.of_recording(folder) if cont else voice.clean(m.get("bot_voice"))
                hf = None
                try:
                    t0 = time.perf_counter()
                    # least-busy key first; a key that cannot connect (revoked, quota used up) -> the next key
                    for i, key in enumerate(sorted(load_keys(), key=lambda k: KEY_USE.get(k, 0))):
                        try:
                            if fixed or cont and (folder / "questions.json").exists():
                                hf = fixed_questions.FixedLive(key, out_audio, out_json, folder=folder, lang=lang, resume_id=cont or None, bot_voice=bot_voice)
                            elif items:
                                hf = custom_live.CustomLive(key, out_audio, out_json, items=items, lang=lang, bot_voice=bot_voice)
                            else:
                                hf = HandsFree(key, out_audio, out_json, lang=lang, resume_id=cont or None, bot_voice=bot_voice)
                            await hf.__aenter__()
                            break
                        except Exception:
                            if hf is not None:
                                try:
                                    await hf.__aexit__(None, None, None)
                                except Exception:
                                    pass
                                try:
                                    if not cont:
                                        hf.recorder.dir.rmdir()  # never connected: drop its empty recording folder
                                except Exception:
                                    pass
                                hf = None
                            if i == len(load_keys()) - 1:
                                raise
                    me["key"] = key
                    KEY_USE[key] = KEY_USE.get(key, 0) + 1
                    connect_s = round(time.perf_counter() - t0, 2)
                    me["hf"] = hf
                    OPEN_SIDS[hf.session_id] = {"close": release, "done": asyncio.Event(), "hf": hf}
                    r = await hf.start()
                except Exception as e:
                    me["hf"] = me["hf"] or hf
                    await release()
                    await out_json({"type": "error", "error": f"Could not connect to the assistant ({type(e).__name__})"})
                    continue
                await out_json({"type": "started", "said": r["said"], "stats": r["stats"], "session_id": hf.session_id,
                                "continued": bool(r.get("continued")), "topic": r.get("topic"),
                                "silence_ms": SILENCE_MS, "timing": {"connect_s": connect_s}, "lang": hf.lang,
                                **location.started_fields(hf.recorder)})
            elif hf is None:
                await out_json({"type": "error", "error": "No conversation is running. Press Start"})
            elif kind == "barge":
                hf.barge(int(m.get("turn", -1)), m.get("played_ms"))
            elif kind == "played":
                hf.played(int(m.get("turn", -1)), m.get("played_ms"))
            elif kind == "tts":
                text = (m.get("text") or "").strip()
                lang = m.get("voice") if m.get("voice") in VOICES else "bn"
                if text and has_computer_voice() and not (me["tts"] and not me["tts"].done()):
                    me["tts"] = asyncio.create_task(speak_tts(hf, text, lang))
            elif kind == "end":
                if not hf.done:
                    await hf.end()
            elif kind == "mic":                          # 7 Dec: the page saw the phone stop / restart the microphone
                hf._note("page_mic", {"state": str(m.get("state"))[:20]})
            elif kind == "reply_now":                    # 7 Dec: the person / operator asks the bot to answer now
                await out_json({"type": "reply_now", "ok": await hf.reply_now()})
            elif kind == "pause":                        # 14 Dec: Pause: mic + bot stop, the voice is saved at once
                saved = await hf.pause()
                await out_json({"type": "paused", "ok": saved is not None, "saved_s": saved or 0.0,
                                "stats": hf.stats()})
            elif kind == "resume":                       # Continue after Pause: the bot welcomes them back
                await out_json({"type": "resumed", "ok": await hf.resume()})
            elif kind == "change_topic":                 # 10 Dec: "Change topic" button: a random new topic, noted
                label = await hf.change_topic(force_key=m.get("topic") if os.environ.get("CHATBOT_TEST_HOOKS") == "1" else None)
                await out_json({"type": "topic_changed", "ok": bool(label), "topic": label})
            elif kind in ("next_question", "retry") and isinstance(hf, custom_live.CustomLive):      # 24 Dec: custom mode's own buttons
                await out_json({"type": kind, "ok": await (hf.next_question() if kind == "next_question" else hf.retry_pressed())})
            elif kind == "test_goaway" and os.environ.get("CHATBOT_TEST_HOOKS") == "1":
                hf.go_away = True                        # test only: as if Gemini sent go_away (recover after the turn)
            elif kind == "test_hindi" and os.environ.get("CHATBOT_TEST_HOOKS") == "1":
                hf._test_hindi = True                    # lang_test --guard only: next reply is told to be Hindi
            elif kind == "test_drop" and os.environ.get("CHATBOT_TEST_HOOKS") == "1":
                await hf.drop_for_test(m.get("mode", "expired"))   # test only: simulate a dropped Gemini connection
    except WebSocketDisconnect:
        pass
    finally:
        alive["ok"] = False
        await release()                                  # page closed / phone locked / network gone: keep the recording


# ---------- phones (D47): https with a certificate we make ourselves, only when HTTPS=1 ----------
# Phones allow the microphone only on https pages (localhost is the one exception), so a phone on the same Wi-Fi needs
# https.  The certificate is self-signed: the phone warns once ("not private"), the person taps Advanced -> Proceed.
CERT_DIR = HERE / "out" / "cert"                        # git-ignored (out/): the private key never leaves this laptop


def lan_ip():
    """This laptop's address on the Wi-Fi.  connect() on a UDP socket sends no packet: it only asks the OS which
    network interface it would use."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def ensure_cert(ip):
    """Make (once) a self-signed certificate for localhost + this laptop's Wi-Fi address; remade if the address changed."""
    key, crt, ips = CERT_DIR / "key.pem", CERT_DIR / "cert.pem", CERT_DIR / "ips.txt"
    want = " ".join(sorted({"127.0.0.1"} | ({ip} if ip else set())))
    if key.exists() and crt.exists() and ips.exists() and ips.read_text().strip() == want:
        return key, crt
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    san = ",".join(["DNS:localhost"] + [f"IP:{x}" for x in want.split()])
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "825", "-subj",
                    "/CN=bengali-chat-local", "-addext", f"subjectAltName={san}", "-keyout", str(key), "-out", str(crt)],
                   check=True, capture_output=True)
    key.chmod(0o600)
    ips.write_text(want)
    return key, crt


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "7861"))       # PORT=7862 for a second copy (tests) next to a running one
    if os.environ.get("HTTPS") == "1":               # phones (D47): reachable on the Wi-Fi, https
        ip = lan_ip()
        key, crt = ensure_cert(ip)
        print(f"Laptop: https://localhost:{port}", flush=True)
        print(f"Phone (same Wi-Fi): https://{ip}:{port}" if ip else "No Wi-Fi address found: is the laptop online?", flush=True)
        print("The phone warns that the certificate is not trusted (we made it ourselves). "
              "Chrome: Advanced -> Proceed.  iPhone Safari: Show Details -> visit this website.", flush=True)
        uvicorn.run(app, host="0.0.0.0", port=port, ssl_keyfile=str(key), ssl_certfile=str(crt), log_level="warning")
    else:
        print(f"Open http://127.0.0.1:{port}")
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
