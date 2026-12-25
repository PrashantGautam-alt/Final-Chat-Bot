"""
The location in the ZIP and on the "saved" screen (24 Dec).  Flag: CHATBOT_LOCATION_ZIP=1, together with CHATBOT_LOCATION=1.

Whoever can download a recording's ZIP also gets its location: do not turn it on on a live site without a login.
Read-only: everything here is made from location.json when somebody asks; nothing is changed or stored.
City and state are looked up on this server (places.py).
"""
import asyncio, datetime, io, json, math, time, zipfile

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from interview import location, places, recorder

NAME = "location.txt"
ROUGH_M = 100                                            # less exact than this = "Approximate location"
SAME_M, SAME_MOST_M = 100, 1000                          # parts closer than this were made at the same place (see _same)
WAIT_S = 90                                              # the page searches for up to 60 s
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
CREDIT = "City and state: GeoNames (CC BY 4.0), DataMeet through geoBoundaries (CC BY 2.5 IN)."
WHY = {("denied", "card"): "permission denied (\"Not now\" was tapped)", ("denied", "browser"): "permission denied in the browser",
       ("denied", None): "permission denied", ("timeout", None): "the device did not find its position in time",
       ("unavailable", "card_not_answered"): "the question about the location was not answered",
       ("unavailable", "popup_not_answered"): "the browser's question about the location was not answered",
       ("unavailable", "not_supported"): "this browser or web address cannot give a location",
       ("unavailable", "position_error"): "the device could not find its position",
       ("unavailable", "only_old_position"): "only a position more than 10 minutes old was available"}
BEFORE = "recorded before this feature existed, or while it was switched off"
router = APIRouter()


def _time(utc):
    return datetime.datetime.strptime(utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)


def _say(t):
    t = t.astimezone(IST)
    return f"{t.day} {t:%b %Y}, {t.hour % 12 or 12}:{t:%M %p}"


def _length(m):
    return f"about {max(1, round(m))} metres" if m < 1000 else f"about {m / 1000:.1f} km"


def _minutes(s):
    n = max(1, round(s / 60))
    return f"{n} minute{'s' * (n > 1)}"


def _place(lat, lon, accuracy):
    p = places.look_up(round(lat, 5), round(lon, 5), round(accuracy))
    if p["outside"]:
        return [["City", "not known"], ["State", "none: at sea or outside India"]]
    state = p["state"]
    if p["maybe"]:
        state += f" (not certain, close to the border: it can also be {' or '.join(p['maybe'])})"
    elif p.get("edge"):
        state += " (not certain: just outside the border on our map)"
    if "city" in p:
        return [["City", p["city"]], ["State", state]]
    if "nearest" not in p:
        return [["City", "not known"], ["State", state]]
    other = f", {p['nearest_state']}" if p["nearest_state"] != p["state"] else ""
    return [["Nearest town", f"{p['nearest']}{other} (about {p['km']:g} km away)"], ["State", state]]


def _entry(c, now):
    """One part of the recording -> {"title", "rows": [[label, words]], "wait"}"""
    status, started = c.get("status"), _time(c["started_at"]) if "started_at" in c else None
    if status != "granted":
        waiting = status == "pending" and now - started.timestamp() < WAIT_S
        why = "still being found: please download again in a minute" if waiting else "the device did not send a location" if status == "pending" \
            else WHY.get((status, c.get("reason"))) or WHY.get((status, None)) or "not known"
        t = started or _time(c["received_at"])
        return {"title": "Location not available", "rows": [["Reason", why], ["Recorded", _say(t) + " (Indian time)"]], "wait": waiting}
    taken, lat, lon, acc = _time(c["captured_at"]), c["latitude"], c["longitude"], c["accuracy_m"]
    # recordings from before this feature: no start time; a position that arrived much later than it was taken was an old one
    age = c.get("age_at_start_s", 0) if started else (_time(c["received_at"]) - taken).total_seconds()
    if not started and age <= 120:
        age = 0
    if age > location.OLDEST_S:
        return {"title": "Location not available", "rows": [["Reason", WHY["unavailable", "only_old_position"]], ["Recorded", _say(_time(c["received_at"])) + " (Indian time)"]], "wait": False}
    started = started or (_time(c["received_at"]) if age else taken)
    title = " - ".join(["Older position"] * bool(age) + ["Approximate location"] * (acc > ROUGH_M))
    rows = _place(lat, lon, acc) + [["Coordinates", f"{lat:.6f}, {lon:.6f}"], ["Accuracy", _length(acc)], ["Recorded", _say(started) + " (Indian time)"]]
    if age:
        rows.append(["Position from", f"{_say(taken)}, {_minutes(age)} before the recording started"])
    elif (taken - started).total_seconds() > 120:
        rows.append(["Position from", f"{_say(taken)}, {_minutes((taken - started).total_seconds())} after the recording started"])
    return {"title": title, "rows": rows + [["Map", f"https://www.google.com/maps?q={lat:.6f},{lon:.6f}"]], "wait": False}


def _json(f):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _metres(a, b):
    la, lb = math.radians(a["latitude"]), math.radians(b["latitude"])
    h = math.sin((la - lb) / 2) ** 2 + math.cos(la) * math.cos(lb) * math.sin(math.radians(a["longitude"] - b["longitude"]) / 2) ** 2
    return 2 * 6371000 * math.asin(min(1, math.sqrt(h)))


def _same(a, b):
    """Two parts at one place?  A phone never gives exactly the same position twice, so their accuracies count, up to SAME_MOST_M."""
    return _metres(a, b) <= max(SAME_M, min(SAME_MOST_M, a["accuracy_m"] + b["accuracy_m"]))


def _one_place(group):
    """Parts made at the same place -> one entry: the most exact position, and when the first of them was recorded."""
    best = min(group, key=lambda x: ("Older" in x["title"], x["capture"]["accuracy_m"]))
    rows = best["rows"]
    if best is not group[0] and not any(k == "Position from" for k, _ in rows):
        first = next(v for k, v in group[0]["rows"] if k == "Recorded")
        rows = [[k, first if k == "Recorded" else v] for k, v in rows]
    return {**best, "rows": rows}


def entries(folder):
    """Where this recording was made.  25 Dec: parts ("Continue") made at the same place are ONE entry without a "part"; only if the
    place changed, or is not known for a part, every entry says which part it is.  location.json keeps every part as it was."""
    all_, groups = _parts(folder), []
    for i, e in enumerate(all_):
        known = any(k == "Coordinates" for k, _ in e["rows"])
        if known and groups and "capture" in groups[-1][0] and _same(groups[-1][0]["capture"], e["capture"]):
            groups[-1].append(e)
        else:
            groups.append([{k: v for k, v in e.items() if known or k != "capture"}])
    out, n = [], 0
    for g in groups:
        first, n = n + 1, n + len(g)
        e = {k: v for k, v in (_one_place(g) if len(g) > 1 else g[0]).items() if k != "capture"}
        if len(groups) > 1:
            e["part"] = f"Part {n} of {len(all_)}" if len(g) == 1 else f"Parts {first} {'and' if len(g) == 2 else 'to'} {n} of {len(all_)}"
        out.append(e)
    return out


def _parts(folder):
    """One entry for each part of the recording."""
    found = [{**_entry(c, time.time()), "capture": c} for c in _json(folder / location.FILE).get("captures", [])]
    parts = 1 + len(_json(folder / "session.json").get("earlier_parts") or [])
    old = [{"title": "Location not available", "rows": [["Reason", BEFORE]], "wait": False}] * max(0, parts - len(found))
    return old + found


def text(folder):
    """location.txt.  Never an error: a problem here must not cost anybody the ZIP."""
    try:
        all_, out = entries(folder), [f"Location of recording {folder.name}", ""]
        for e in all_:
            out += [e["part"]] if "part" in e else []
            out += [e["title"]] * bool(e["title"]) + [f"{k + ':':<15}{v}" for k, v in e["rows"]] + [""]
        if any(r[0] == "Coordinates" for e in all_ for r in e["rows"]):
            out += ["The coordinates are the exact record. City and state are looked up from them.", CREDIT, ""]
    except Exception as e:
        print(f"location: location.txt could not be made ({type(e).__name__})", flush=True)
        out = [f"Location of recording {folder.name}", "", "Location not available", "Reason:        the saved location could not be read", ""]
    return "\r\n".join(out)


def _folder(sid):
    base = recorder.SESSIONS_DIR
    if recorder.SAFE_ID.match(sid):
        for root in (base, recorder.SESSIONS_DIR_HI, base.parent / "sessions_custom"):
            if (root / sid).is_dir():
                return root / sid


@router.get("/api/location/{sid}")
async def saved_location(sid: str):
    """The same details for the "saved" screen."""
    d = _folder(sid) if location.zip_enabled() else None
    if d is None:
        return JSONResponse({"error": "Not found"}, status_code=404)
    try:
        e = await asyncio.to_thread(entries, d)
    except Exception as x:
        print(f"location: could not be shown ({type(x).__name__})", flush=True)
        e = [{"title": "Location not available", "rows": [["Reason", "the saved location could not be read"]], "wait": False}]
    return JSONResponse({"entries": e, "wait": any(x["wait"] for x in e), "credit": CREDIT}, headers={"Cache-Control": "no-store"})


# ---------- custom mode ----------
def interview_zip(folder):
    d, sid, buf = json.loads((folder / "custom.json").read_text(encoding="utf-8")), folder.name, io.BytesIO()
    state = {"skipped by user": "(skipped)", "pending": "(not answered yet)"}
    qa, talk = [f"Interview {sid}", ""], [f"Transcript of interview {sid}", ""]
    for i, q in enumerate(d["questions"]):
        qa += [f"{i + 1}. {q['text']}", f"   Answer: {q['answer'] or state.get(q['status'], '(no answer)')}", ""]
    talk += [f"{'Bot' if m['who'] == 'bot' else 'Person'}: {m['text']}" for m in d["messages"]]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if (folder / "person_16k.wav").is_file():
            z.write(folder / "person_16k.wav", f"{sid}/person_16k.wav")
        for name, lines in (("questions_and_answers.txt", qa), ("transcript.txt", talk + [""])):
            z.writestr(f"{sid}/{name}", "\r\n".join(lines).encode("utf-8-sig"))       # the mark lets every Windows show Hindi
        z.writestr(f"{sid}/{NAME}", text(folder))
    return buf.getvalue()
