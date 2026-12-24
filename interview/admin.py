"""
Admin login (24 Dec).  Flag: CHATBOT_ADMIN_QUESTIONS=1 (off by default), only together with CHATBOT_FIXED_QUESTIONS=1.
It protects ONLY the change of the custom mode questions (admin_questions.py), NOT recordings, downloads or locations.

    python -m interview.admin_account        the ONLY way to create or reset the one admin account (hidden input, terminal)

Everything is in DIR = interview/out/admin/ (outside interview/web, ignored by git, only readable by the server's user):
    account.json     username + salted scrypt hash.  No file = nobody can log in.  There is no default password.
    active.json, backups/     see admin_questions.py
    admin_log.jsonl  time + what happened; never a password, a typed name or an address

Sessions are in memory only: a restart logs everybody out.  A new password does too (the account's id changes).
"""
import asyncio, hashlib, hmac, ipaddress, json, math, os, secrets, time, unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from interview.custom import Refused

DIR = Path(__file__).resolve().parent / "out" / "admin"
COOKIE, DEVICE = "__Host-admin", "__Host-admin-device"   # __Host-: the browser insists on Secure, this host only, path /
IDLE_S, MOST_S, DEVICE_S = 30 * 60, 8 * 3600, 180 * 86400
MIN_PASSWORD, MAX_FIELD = 12, 200
SCRYPT = {"n": 2 ** 17, "r": 8, "p": 1}                  # 128 MB and ~0.2 s for every guess
WRONG = "Wrong username or password."
SESSIONS = {}                                            # sha256(token) -> {created, seen, account, csrf, draft}
router = APIRouter()
now = time.time


def enabled():
    return os.environ.get("CHATBOT_ADMIN_QUESTIONS") == "1" and os.environ.get("CHATBOT_FIXED_QUESTIONS") == "1"


# ---------- files ----------
def write_safely(path, data):
    """The whole new file, or the old one: a crash can never leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.part")
    try:
        with os.fdopen(os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    d = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(d)
    finally:
        os.close(d)


def log(what, **more):
    """admin_log.jsonl.  A problem here never stops anything."""
    try:
        DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        p = DIR / "admin_log.jsonl"
        if p.exists() and p.stat().st_size > 1_000_000:
            os.replace(p, DIR / "admin_log.old.jsonl")
        with os.fdopen(os.open(p, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600), "a", encoding="utf-8") as f:
            f.write(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "what": what, **more}, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"admin: log {type(e).__name__}", flush=True)


# ---------- the account ----------
def _hash(password, salt, n, r, p):
    return hashlib.scrypt(unicodedata.normalize("NFKC", password).encode("utf-8", "replace"), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32)


def account():
    """The account, or None (none yet, or the file is damaged: then nobody can log in)."""
    try:
        a = json.loads((DIR / "account.json").read_text(encoding="utf-8"))
        bytes.fromhex(a["salt"]), bytes.fromhex(a["hash"]), bytes.fromhex(a["device_key"])
        return a if a["username"] and a["id"] and all(isinstance(a[k], int) for k in SCRYPT) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def set_account(username, password):
    """Create or replace the one account.  Every session and every known browser of the old one ends."""
    username = unicodedata.normalize("NFKC", username).strip()
    if not 3 <= len(username) <= 50 or not username.isprintable():
        raise ValueError("The username needs 3 to 50 characters.")
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"The password needs at least {MIN_PASSWORD} characters.")
    if len(password) > MAX_FIELD:
        raise ValueError(f"The password may have at most {MAX_FIELD} characters.")
    if len(set(password)) < 5 or username.lower() in password.lower() and len(password) < len(username) + 8:
        raise ValueError("This password is too easy to guess. Please choose another one.")
    salt = secrets.token_bytes(16)
    write_safely(DIR / "account.json", json.dumps({"version": 1, "id": secrets.token_hex(16), "username": username, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 **SCRYPT, "salt": salt.hex(), "hash": _hash(password, salt, **SCRYPT).hex(), "device_key": secrets.token_hex(32)}, indent=1).encode())
    log("account_set")


def matches(a, username, password):
    """Always the full work, so the time does not tell whether the username exists."""
    ok = hmac.compare_digest(_hash(password, bytes.fromhex(a["salt"]), **{k: a[k] for k in SCRYPT}), bytes.fromhex(a["hash"]))
    same = hmac.compare_digest(unicodedata.normalize("NFKC", username).strip().encode("utf-8", "replace"), a["username"].encode())
    return ok and same


# ---------- repeated wrong attempts: slower and slower, never locked ----------
class Throttle:
    FREE, MOST, FORGET, KEEP = 5, 30, 15 * 60, 5000

    def __init__(self):
        self.d = {}                                      # who -> [attempts, wait until, last attempt]

    def start(self, who):
        """-> seconds to wait (then nothing is checked), or 0: go on.  Counted as wrong at once, so many at the same time do not help."""
        t = now()
        n, until, last = self.d.get(who, (0, 0, 0))
        if t < until:
            return math.ceil(until - t)
        n = 1 if t - last > self.FORGET else n + 1
        if len(self.d) >= self.KEEP:
            for k in sorted(self.d, key=lambda k: self.d[k][2])[:self.KEEP // 5]:
                del self.d[k]
        self.d[who] = (n, t + min(self.MOST, 2 ** (n - self.FREE + 1)) if n >= self.FREE else 0, t)
        return 0

    def ok(self, who):
        self.d.pop(who, None)


THROTTLE, CHECKS = Throttle(), {"known": asyncio.Semaphore(1), "new": asyncio.Semaphore(2)}
WAITING = {"known": 0, "new": 0}


def _sign(a, nonce):
    return hmac.new(bytes.fromhex(a["device_key"]), nonce.encode(), "sha256").hexdigest()


def who_is(request, a):
    """Whose attempts are counted together.  A browser in which the admin has logged in before has its own count: a stranger behind
    the same address (one Wi-Fi, one mobile network) cannot slow it down.  Everybody else: the visitor's address, which Cloudflare's
    tunnel gives in CF-Connecting-IP (believed only from this computer: the tunnel runs here)."""
    nonce, _, sign = request.cookies.get(DEVICE, "").partition(".")
    if nonce and hmac.compare_digest(_sign(a, nonce).encode(), sign.encode()):
        return "known", "device " + nonce
    peer = request.client.host if request.client else ""
    try:
        if ipaddress.ip_address(peer).is_loopback:
            peer = request.headers.get("cf-connecting-ip", peer)
        ip = ipaddress.ip_address(peer)
        return "new", str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)      # one home has a whole /64
    except ValueError:
        return "new", "unknown"


# ---------- requests ----------
def same_page(request):
    """CSRF, part 1: only our own page may send a change.  Part 2 is the session's secret in X-Admin-Token."""
    site, origin = request.headers.get("sec-fetch-site"), request.headers.get("origin", "")
    if site != "same-origin" if site else not origin or urlsplit(origin).netloc != request.headers.get("host"):
        raise Refused(403, "This request did not come from the chatbot page.")


def _key(token):
    return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()


def session_of(request):
    key, a, t = _key(request.cookies.get(COOKIE, "")), account(), now()
    s = SESSIONS.get(key)
    if s and not (a and s["account"] == a["id"] and 0 <= t - s["seen"] <= IDLE_S and 0 <= t - s["created"] <= MOST_S):
        del SESSIONS[key]
        s = None
    if not s:
        raise Refused(401, "Please log in.")
    s["seen"] = t
    return s


def still_open(s):
    """After a long wait (translation): the session may have ended meanwhile."""
    if not any(x is s for x in SESSIONS.values()):
        raise Refused(401, "Please log in.")
    s["seen"] = now()


async def body(request, most):
    raw = b""
    async for part in request.stream():
        raw += part
        if len(raw) > most:
            break                                        # the caller refuses it; the rest is not read
    return raw


async def json_of(request):
    raw = await body(request, 4096)
    try:
        b = json.loads(raw) if len(raw) <= 4096 else None
    except ValueError:
        b = None
    if not isinstance(b, dict):
        raise Refused(400, "Bad request")
    return b


def api(login=True):
    """EVERY admin address goes through here: flag, login, CSRF, and errors without details."""
    def deco(fn):
        async def wrapped(request: Request):
            try:
                if not enabled():
                    raise Refused(404, "Not found")
                s = session_of(request) if login else None
                if request.method != "GET":
                    same_page(request)
                    if login and not hmac.compare_digest(request.headers.get("x-admin-token", "").encode(), s["csrf"].encode()):
                        raise Refused(403, "Please reload the page and try again.")
                r = await fn(request, s)
                r = r if isinstance(r, Response) else JSONResponse(r)
            except Refused as e:
                r = JSONResponse({"error": e.message, **getattr(e, "more", {})}, status_code=e.status)
            except Exception as e:
                log("error", where=fn.__name__, kind=type(e).__name__)
                r = JSONResponse({"error": "Something went wrong. Nothing was changed. Please try again."}, status_code=500)
            r.headers["Cache-Control"] = "no-store"
            return r
        return wrapped
    return deco


def _cookie(r, name, value, age):
    r.set_cookie(name, value, max_age=age, path="/", secure=True, httponly=True, samesite="strict")


@router.post("/api/admin/login")
@api(login=False)
async def login(request, _):
    a = account()
    if not a:
        raise Refused(503, "Admin login is off: no admin account is set up on this server.")
    b = await json_of(request)
    name, password = b.get("username"), b.get("password")
    if not all(isinstance(x, str) and len(x) <= MAX_FIELD for x in (name, password)):
        raise Refused(400, WRONG)
    kind, who = who_is(request, a)
    wait = THROTTLE.start(who)
    if wait or WAITING[kind] >= 10:
        raise Refused(429, f"Too many attempts. Please wait {wait or 5} seconds and try again.")
    WAITING[kind] += 1
    try:
        async with CHECKS[kind]:
            ok = await asyncio.to_thread(matches, a, name, password)
    finally:
        WAITING[kind] -= 1
    if not ok:
        log("login_failed")
        raise Refused(401, WRONG)
    THROTTLE.ok(who)
    SESSIONS.pop(_key(request.cookies.get(COOKIE, "")), None)
    t = now()
    for k in [k for k, s in SESSIONS.items() if t - s["seen"] > IDLE_S or t - s["created"] > MOST_S]:
        del SESSIONS[k]
    token, nonce = secrets.token_urlsafe(32), secrets.token_hex(16)
    SESSIONS[_key(token)] = {"created": t, "seen": t, "account": a["id"], "csrf": secrets.token_urlsafe(32), "draft": None}
    log("login")
    r = JSONResponse({"ok": True})
    _cookie(r, COOKIE, token, MOST_S)
    _cookie(r, DEVICE, f"{nonce}.{_sign(a, nonce)}", DEVICE_S)
    return r


@router.post("/api/admin/logout")
@api()
async def logout(request, s):
    SESSIONS.pop(_key(request.cookies.get(COOKIE, "")), None)
    log("logout")
    r = JSONResponse({"ok": True})
    r.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return r
