"""
The admin's own questions for custom mode (24 Dec).  Flag and login: admin.py.

    upload (.txt)  ->  checks of questions_file.py  ->  Hindi + Bengali + easier versions (custom_live.prepare)  ->  check screen
    "Make active"  ->  every NEW custom interview of every user asks these questions, all of them, in a random order

interview/out/admin/active.json      the active set; no file = the default questions (fixed_questions.json), which are never touched
interview/out/admin/backups/         every set that was replaced, the newest 30.  To bring one back: copy it over active.json
An upload that is not made active is only in memory.  Running and continued interviews keep the questions in their own folder.
"""
import asyncio, json, re, secrets, time, unicodedata
from urllib.parse import unquote

from fastapi import APIRouter

from interview import admin, custom, custom_live, questions_file
from interview.custom import MAX_Q_CHARS, MAX_QUESTIONS, Refused

BACKUPS = 30
router = APIRouter()
# The default lines speak about a trip.  An uploaded set can be about anything, so these say the same without the trip.
LINES = {
    "greeting": {"en": "Hello! Let's talk a little, and I will ask you a few questions. Our conversation is being recorded, and any question can be skipped.",
                 "hi": "नमस्ते! चलिए, थोड़ी बातें करते हैं, और साथ में कुछ सवाल भी होंगे। हमारी बातचीत रिकॉर्ड हो रही है, और कोई भी सवाल छोड़ा जा सकता है।",
                 "bn": "নমস্কার! চলুন, একটু গল্প করি, সঙ্গে কয়েকটা প্রশ্নও থাকবে। আমাদের কথাবার্তা রেকর্ড হচ্ছে, আর যে কোনো প্রশ্ন বাদ দেওয়া যায়।"},
    "goodbye": {"en": "Thank you very much for talking with me. I enjoyed it. Goodbye, and take care!",
                "hi": "मुझसे बात करने के लिए बहुत-बहुत धन्यवाद। बहुत अच्छा लगा। नमस्ते, अपना ध्यान रखिए!",
                "bn": "আমার সঙ্গে কথা বলার জন্য অনেক ধন্যবাদ। খুব ভালো লাগল। ভালো থাকবেন!"}}
PROMPT_WORDS = {"a friendly chat about a trip the person is going to make": "a friendly chat with a few questions",
                "worried about their trip or their papers": "worried"}
ABOUT = "Friendly chat: the admin's questions in a random order."


# ---------- the active set ----------
def usable(d):
    qs = d["questions"]
    return (1 <= len(qs) <= MAX_QUESTIONS and len({q["id"] for q in qs}) == len(qs) and d["id"] and d["since"]
            and all(isinstance(t, str) and t.strip() for q in qs for t in (q["original"], *(q[l][k] for l in ("hi", "bn") for k in ("text", "easier")))))


def active():
    """-> {"id", "source": "default" | "uploaded", "since", ...}.  A damaged file: the default, and "problem" for the admin."""
    try:
        d = json.loads((admin.DIR / "active.json").read_text(encoding="utf-8"))
        if d["source"] == "default" and d["id"] or d["source"] == "uploaded" and usable(d):
            return d
    except FileNotFoundError:
        return {"id": "default", "source": "default", "since": None}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    print("admin: active.json cannot be used, the default questions are asked", flush=True)
    return {"id": "damaged", "source": "default", "since": None, "problem": True}


def uploaded_active():
    return admin.enabled() and active()["source"] == "uploaded"


def page_flag():
    """Told to fixed.js in its script tag: the home screen must not promise a chat about a trip."""
    return ' data-own="1"' if uploaded_active() else ""


def info(d=None):
    """What the admin sees about the active set."""
    from interview import fixed_questions
    d = d or active()
    out = {"id": d["id"], "source": d["source"], "since": d["since"], "problem": bool(d.get("problem"))}
    if d["source"] == "uploaded":
        return {**out, "file": d["file"], "n": len(d["questions"]), "asked": len(d["questions"])}
    try:
        x = fixed_questions.load()
        return {**out, "n": len(x["questions"]), "asked": x["how_many"]}
    except fixed_questions.BadFile:
        return {**out, "n": 0, "asked": 0, "problem": True}


def for_interview(data, saved):
    """data = the default questions and lines; saved = questions.json of a recording that goes on.  -> what this interview uses."""
    lines = {**data["lines"], **LINES}
    if saved:                                            # its questions come from its own folder, whatever is active now
        kept = saved.get("question_set")
        return {**data, "lines": lines, "set": kept} if (kept or {}).get("source") == "uploaded" else {**data, "set": kept}
    if not admin.enabled():
        return data
    d = active()
    if d["source"] != "uploaded":
        return {**data, "set": {"source": "default"}}
    both = lambda x: {"text": x, "easier": x}
    return {"lines": lines, "how_many": len(d["questions"]), "set": {"source": "uploaded", "id": d["id"], "since": d["since"]},
            "questions": [{"id": q["id"], "en": both(q["original"]), "hi": q["hi"], "bn": q["bn"]} for q in d["questions"]]}


def prompt(text):
    for a, b in PROMPT_WORDS.items():
        text = text.replace(a, b)
    return text


def save(d, expect):
    """One safe step.  First the backup of what was active; any problem = nothing has changed."""
    old = active()
    if expect != old["id"]:
        e = Refused(409, "Another admin has changed the questions in the meantime. Please look at what is active now and decide again.")
        e.more = {"active": info(old)}
        raise e
    d = {"version": 1, "id": secrets.token_hex(8), "since": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **d}
    path, folder = admin.DIR / "active.json", admin.DIR / "backups"
    try:
        if path.exists():
            admin.write_safely(folder / f"{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{time.time_ns() % 10 ** 9:09d}.json", path.read_bytes())
        admin.write_safely(path, json.dumps(d, ensure_ascii=False, indent=1).encode())
    except OSError as e:
        admin.log("save_failed", kind=type(e).__name__)
        raise Refused(500, "The questions could not be saved. The active questions stay as they were.")
    try:
        for f in sorted(folder.glob("*.json"))[:-BACKUPS]:
            f.unlink()
    except OSError:
        pass
    return info(d)


# ---------- the panel ----------
@router.get("/api/admin/state")
@admin.api()
async def state(request, s):
    return {"active": info(), "token": s["csrf"], "draft": s["draft"]}


@router.post("/api/admin/upload")
@admin.api()
async def upload(request, s):
    """A .txt file -> all versions, for the check screen.  Changes nothing."""
    raw = await admin.body(request, questions_file.MAX_BYTES)
    name = unquote(request.headers.get("x-file-name", ""))
    try:
        qs = questions_file.parse(raw, name, MAX_QUESTIONS, MAX_Q_CHARS)
    except questions_file.BadFile as e:
        admin.log("upload_refused", why=e.code)
        raise Refused(e.status, e.message("en"))
    async def one(lang):
        async with custom.LLM_SLOTS:
            return await custom_live.prepare(custom.client(), qs, lang, custom.log)
    hi, bn = await asyncio.gather(one("hi"), one("bn"), return_exceptions=True)
    admin.still_open(s)
    if not isinstance(hi, list) or not isinstance(bn, list):
        admin.log("translation_failed")
        raise Refused(502, "The questions could not be translated just now. The active questions stay as they were. Please try again.")
    ver = lambda x: {"text": x["text"], "easier": x["easy"]}
    name = "".join(c for c in re.split(r"[/\\]", name)[-1] if unicodedata.category(c)[0] != "C").strip()[-100:]
    s["draft"] = {"id": secrets.token_hex(8), "file": name, "questions": [{"id": i + 1, "original": h["original"], "hi": ver(h), "bn": ver(b)} for i, (h, b) in enumerate(zip(hi, bn))]}
    admin.log("upload_checked", questions=len(qs))
    return {"draft": s["draft"], "active": info()}


@router.post("/api/admin/activate")
@admin.api()
async def activate(request, s):
    """Exactly what the check screen showed: the page sends only its number, never the questions."""
    b = await admin.json_of(request)
    if not s["draft"] or b.get("draft") != s["draft"]["id"]:
        raise Refused(409, "This check screen is out of date. Please upload the file again.")
    r = save({"source": "uploaded", "file": s["draft"]["file"], "questions": s["draft"]["questions"]}, b.get("expect"))
    s["draft"] = None
    admin.log("questions_changed", to="uploaded", set=r["id"], questions=r["n"])
    return {"active": r}


@router.post("/api/admin/default")
@admin.api()
async def use_default(request, s):
    from interview import fixed_questions
    b = await admin.json_of(request)
    try:
        fixed_questions.load()
    except fixed_questions.BadFile:
        raise Refused(500, "The default questions cannot be read. The active questions stay as they were.")
    r = save({"source": "default"}, b.get("expect"))
    admin.log("questions_changed", to="default", set=r["id"])
    return {"active": r}


@router.post("/api/admin/cancel")
@admin.api()
async def cancel(request, s):
    s["draft"] = None
    return {"active": info()}
