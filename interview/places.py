"""
Coordinates -> state and town in India, on our own server (24 Dec, for location.txt).  Nothing is sent to anybody.

  places/states.bin   borders of the 36 states and union territories (DataMeet, through geoBoundaries)
  places/towns.tsv    towns and larger villages with their number of people (GeoNames)
The map is only used to look a point up; it is never shown.  Credits and licences: places/CREDITS.md
"""
import array, functools, itertools, json, lzma, math, sys
from pathlib import Path

DIR = Path(__file__).resolve().parent / "places"
MAP_ERROR_KM = 1.0                                       # so near a border the map itself can be wrong
CHUNK = 128
CITY_PEOPLE = 10000                                      # smaller places are only named as the nearest town
KM = 111.32                                              # one degree of latitude


@functools.lru_cache(1)
def _borders():
    """[(state, xs, ys, [(from, to, box)])]: every border line, cut into short pieces with their box, to skip quickly."""
    head, _, raw = lzma.decompress((DIR / "states.bin").read_bytes()).partition(b"\n")
    head, steps = json.loads(head), array.array("i")
    steps.frombytes(raw)
    if sys.byteorder == "big":
        steps.byteswap()
    n, k, out, at = len(steps) // 2, head["scale"], [], 0
    xs, ys = (array.array("d", [v / k for v in itertools.accumulate(steps[a:a + n])]) for a in (0, n))
    for name, size in head["rings"]:
        x, y = xs[at:at + size], ys[at:at + size]
        at += size
        cuts = [(a, min(a + CHUNK, size - 1)) for a in range(0, size - 1, CHUNK)]
        out.append((name, x, y, [(a, b, min(x[a:b + 1]), min(y[a:b + 1]), max(x[a:b + 1]), max(y[a:b + 1])) for a, b in cuts]))
    return out


@functools.lru_cache(1)
def _towns():
    rows = (line.split("\t") for line in (DIR / "towns.tsv").read_text(encoding="utf-8").splitlines())
    return [(n, float(a), float(b), int(p), s) for n, a, b, p, s in rows]


def state_of(lat, lon):
    """The state whose border goes around this point, or None (sea, another country)."""
    odd = {}
    for name, x, y, cuts in _borders():
        c = 0
        for a, b, x0, y0, x1, y1 in cuts:
            if not y0 <= lat <= y1 or lon > x1:
                continue
            if lon < x0:                                 # the whole piece is to the right: only its two ends matter
                c += (y[a] > lat) != (y[b] > lat)
                continue
            for i in range(a, b):
                p, q = y[i], y[i + 1]
                if (p > lat) != (q > lat) and lon < (x[i + 1] - x[i]) * (lat - p) / (q - p) + x[i]:
                    c += 1
        odd[name] = odd.get(name, 0) + c
    return next((n for n, c in odd.items() if c % 2), None)


def borders_near(lat, lon, km):
    """{state: distance in km} of every state whose border comes within km."""
    kx, out = KM * math.cos(math.radians(lat)), {}
    dx, dy = km / max(kx, 1), km / KM
    for name, x, y, cuts in _borders():
        for a, b, x0, y0, x1, y1 in cuts:
            if x0 - dx > lon or x1 + dx < lon or y0 - dy > lat or y1 + dy < lat:
                continue
            for i in range(a, b):
                px, py = (x[i] - lon) * kx, (y[i] - lat) * KM
                vx, vy = (x[i + 1] - lon) * kx - px, (y[i + 1] - lat) * KM - py
                t = -(px * vx + py * vy) / ((vx * vx + vy * vy) or 1)
                t = min(1, max(0, t))
                d = math.hypot(px + t * vx, py + t * vy)
                if d <= km and d < out.get(name, 1e9):
                    out[name] = d
    return out


def _km(lat, lon, a, b):
    return math.hypot((a - lat) * KM, (b - lon) * KM * math.cos(math.radians(lat)))


def _reach(people):
    """About how far a town goes from its centre: 6,000 people on a square kilometre, at least 1 km."""
    return max(1, math.sqrt(people / 6000 / math.pi))


@functools.lru_cache(500)
def look_up(lat, lon, accuracy_m=0):
    """-> {"state", "maybe": [other states it can be], "outside": True (sea or another country), "city" or "nearest", "km"}"""
    unsure = MAP_ERROR_KM + min(accuracy_m, 50000) / 1000
    state, near = state_of(lat, lon), borders_near(lat, lon, unsure)
    out = {"state": state, "maybe": sorted((n for n in near if n != state), key=near.get), "outside": False}
    if state is None and not near:
        return {"state": None, "maybe": [], "outside": True}
    if state is None:                                    # just outside the line: a beach, a harbour, a border village
        out["state"], out["maybe"], out["edge"] = out["maybe"][0], out["maybe"][1:], True
    known = {out["state"], *out["maybe"]}
    towns = [(t, _km(lat, lon, t[1], t[2])) for t in _towns() if t[4] in known]
    if not towns:
        return out
    inside = [(d / _reach(t[3]), t, d) for t, d in towns if t[3] >= CITY_PEOPLE and d <= _reach(t[3]) and t[4] == out["state"] and accuracy_m / 1000 <= _reach(t[3])]
    if inside:
        _, t, d = min(inside)
        out["city"] = t[0]
    else:
        t, d = min(towns, key=lambda x: x[1])
        out["nearest"], out["nearest_state"] = t[0], t[4]
    out["km"] = round(d, 1)
    return out
