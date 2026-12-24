"""
Location as metadata on voice recordings (23 Dec).  Flag: CHATBOT_LOCATION=1 (off by default: nothing here is active).

    <recording folder>/location.json     next to person_16k.wav, one entry in "captures" per part of the recording
                                         ("Continue this recording" adds a second one)

Rules:
  - Separate from the voice: the page sends the location in its own request, after the recording has started.  Nothing
    here can delay, change or lose a recording; if the location never comes, the recording simply has no location.json
    (as every recording made before today).
  - location.json is refused by the download links and left out of the ZIP (web.py uses PRIVATE_FILES).  The website
    never gives a location back, unless CHATBOT_LOCATION_ZIP=1 (24 Dec, location_zip.py): then every ZIP has a
    location.txt.  A saved position can never be changed, with either flag.
  - A recording id is not enough to write: the page also needs the secret token it got at Start.  We keep only the
    token's SHA-256.
  - Never sent to Gemini, never in a prompt, never in a log.
"""
import datetime, hashlib, hmac, json, math, os, secrets, threading, time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

FILE = "location.json"
PRIVATE_FILES = {FILE, "custom.json"}            # never served by the download links, whatever the flags say
STATUSES = ("granted", "denied", "unavailable", "timeout")
REASONS = ("card", "browser", "card_not_answered", "popup_not_answered", "not_supported", "position_error",
           "only_old_position")
OPEN_MAX_AGE_S = 12 * 3600                       # a token can add its location this long after Start
MAX_BODY = 4000
OLDEST_S = 600                                   # CHATBOT_LOCATION_ZIP: an older position is no position: a wrong place is worse
OPEN = {}                                        # recording id -> {"hash", "dir", "t", "index"}
_LOCK = threading.Lock()
router = APIRouter()


def enabled():
    return os.environ.get("CHATBOT_LOCATION") == "1" or required()


def required():
    """24 Dec: nobody starts or continues a recording without the browser's location permission (web/location_required.js)."""
    return os.environ.get("CHATBOT_LOCATION_REQUIRED") == "1"


NOT_ALLOWED = "To proceed, you need to allow location. Please reload the page and allow it."


def refused(said):
    """The page says that the permission is there.  Only for a page that forgot to ask: the server cannot see the permission itself."""
    return required() and said is not True


def zip_enabled():
    return enabled() and os.environ.get("CHATBOT_LOCATION_ZIP") == "1"


def page_flags():
    """Told to location.js in its script tag (web.py)."""
    return (' data-zip="1"' if zip_enabled() else "") + (' data-required="1"' if required() else "")


def token_hash(token):
    return hashlib.sha256(str(token or "").encode()).hexdigest()


def token_ok(token, stored_hash):
    return isinstance(token, str) and bool(token) and hmac.compare_digest(token_hash(token), stored_hash or "")


def register(sid, folder, token):
    """A recording has started: this token may add ONE location to it."""
    now = time.time()
    for k in [k for k, v in OPEN.items() if now - v["t"] > OPEN_MAX_AGE_S]:
        OPEN.pop(k, None)
    OPEN[sid] = {"hash": token_hash(token), "dir": Path(folder), "t": now, "index": None}
    if zip_enabled():                                    # so location.txt can say what is missing, and when this part started
        try:
            save(OPEN[sid], {"status": "pending", "started_at": _utc(now)})
        except Exception as e:                           # the recording goes on
            print(f"location: could not be prepared ({type(e).__name__})", flush=True)


def wanted(sid):
    """This recording part has no position yet (the page was loaded again: it may ask once more)."""
    return zip_enabled() and sid in OPEN and not OPEN[sid].get("granted")


def started_fields(recorder):
    """Extra fields for the page's "started" message: none at all when the flag is off."""
    if not enabled() or recorder is None:
        return {}
    token = secrets.token_urlsafe(32)
    register(recorder.session_id, recorder.dir, token)
    return {"location_token": token}


def _number(v, low, high):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not low <= v <= high:
        raise ValueError("number out of range")
    return v


def _utc(seconds):
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _connection(c):
    """navigator.connection as the browser reports it; only known fields, nothing guessed."""
    if not isinstance(c, dict) or not c.get("supported"):
        return {"supported": False}
    out = {"supported": True}
    for k in ("effectiveType", "type"):
        if isinstance(c.get(k), str) and c[k].isascii() and len(c[k]) <= 12:
            out[k] = c[k]
    for k in ("downlink", "rtt"):
        try:
            out[k] = _number(c.get(k), 0, 1e6)
        except ValueError:
            pass
    if isinstance(c.get("saveData"), bool):
        out["saveData"] = c["saveData"]
    return out


def clean(body, started=None):
    """What the page sent -> exactly what we store.  ValueError if it is not usable."""
    status = body.get("status")
    if status not in STATUSES:
        raise ValueError("status")
    cap = {"status": status}
    if status == "granted":
        cap["latitude"] = _number(body.get("latitude"), -90, 90)
        cap["longitude"] = _number(body.get("longitude"), -180, 180)
        cap["accuracy_m"] = round(_number(body.get("accuracy"), 0, 1e8), 1)
        cap["captured_at"] = _utc(_number(body.get("captured_ms"), 1.5e12, 4e12) / 1000)
        if zip_enabled():                                # how old the position was when the recording started
            age = _number(body["age_s"], 0, 1e9) if "age_s" in body else max(0, (started or 0) - body["captured_ms"] / 1000)
            if age > OLDEST_S:
                cap = {"status": "unavailable", "reason": "only_old_position"}
            elif age > 5:
                cap["age_at_start_s"] = round(age)
    elif body.get("reason") in REASONS:
        cap["reason"] = body["reason"]
    cap["received_at"] = _utc(time.time())
    if body.get("consent") is True and status != "denied":        # no consent -> nothing about the connection either
        cap["connection"] = _connection(body.get("connection"))
    return cap


def save(entry, cap):
    """Add this recording part's capture.  Later news may replace it only while it has no position."""
    with _LOCK:
        f = entry["dir"] / FILE
        data = {"version": 1, "captures": []}
        if f.exists():
            data = json.loads(f.read_text(encoding="utf-8"))
        i = entry["index"]
        if i is None:
            data["captures"].append(cap)
            i = len(data["captures"]) - 1
        elif data["captures"][i].get("status") == "granted":
            return False
        else:
            old = data["captures"][i]
            data["captures"][i] = {"started_at": old["started_at"], **cap} if "started_at" in old else cap
        tmp = f.with_suffix(".json.part")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, f)
        entry["index"], entry["granted"] = i, cap["status"] == "granted"
        return True


@router.post("/api/location")
async def post_location(request: Request):
    no = JSONResponse({"error": "Not found"}, status_code=404)     # same answer for flag off / unknown id / wrong token
    if not enabled():
        return no
    try:
        raw = await request.body()
        body = json.loads(raw) if len(raw) <= MAX_BODY else None
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return JSONResponse({"error": "Bad request"}, status_code=400)
    entry = OPEN.get(str(body.get("session_id")))
    if entry is None or not token_ok(body.get("token"), entry["hash"]) or not entry["dir"].is_dir():
        return no
    try:
        cap = clean(body, entry["t"])
    except (ValueError, OverflowError):
        print("location: rejected (bad values)", flush=True)       # no values, no id
        return JSONResponse({"error": "Bad location"}, status_code=400)
    try:
        return {"ok": True, "saved": save(entry, cap)}
    except Exception as e:
        print(f"location: could not be saved ({type(e).__name__})", flush=True)
        return JSONResponse({"error": "Not saved"}, status_code=500)
