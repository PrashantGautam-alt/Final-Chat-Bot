"""
24 Dec: makes interview/places/ (states.bin, towns.tsv) for the city and state in location.txt.  Needed only to renew the data.
  1. geoBoundaries IND ADM1 (geojson)  https://www.geoboundaries.org/api/current/gbOpen/IND/ADM1/     -> adm1.geojson
  2. GeoNames India                    https://download.geonames.org/export/dump/IN.zip               -> IN.zip
  python field_tools/make_places.py <folder with both files>
Licences and credits: interview/places/CREDITS.md
"""
import array, json, lzma, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from interview import places                             # noqa: E402

TODAY = {"Andaman & Nicobar": "Andaman and Nicobar Islands", "Jammu & Kashmir": "Jammu and Kashmir"}      # the names used today
SCALE = 10000                                            # 0.0001 degree = about 11 m
SKIP = {"PPLX", "PPLL", "PPLF", "PPLH", "PPLQ", "PPLW", "PPLCH"}      # parts of a town, single farms, places that no longer exist
KEEP = {"Navi Mumbai"}                                   # a city of its own, listed there as a part of Mumbai
WRONG = {"Rasapudipalem", "Hanjishart"}                  # villages listed with more than a million people
PEOPLE = {n: "50000" for n in ("Kallakurichi", "Nowrangapur", "Mulugu", "Kushinagar", "Kanayannur", "Punasa", "Bilimora", "Ranipet")}   # listed with their district's
RENAMED = {"Port Blair": "Sri Vijaya Puram (Port Blair)", "Panjim": "Panaji", "Ahmednagar": "Ahilyanagar (Ahmednagar)", "Osmanabad": "Dharashiv (Osmanabad)"}
MIN_PEOPLE = 500


def states(src):
    rings, xs, ys = [], [], []
    for f in json.loads((src / "adm1.geojson").read_text(encoding="utf-8"))["features"]:
        name, g = f["properties"]["shapeName"].strip(), f["geometry"]
        for part in g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]:
            for ring in part:                            # outer line and holes alike: inside = crossed an odd number of times
                pts = [(round(p[0] * SCALE), round(p[1] * SCALE)) for p in ring]
                pts = [p for i, p in enumerate(pts) if not i or p != pts[i - 1]]
                if len(pts) > 3:
                    rings.append([TODAY.get(name, name), len(pts)]); xs += [p[0] for p in pts]; ys += [p[1] for p in pts]
    step = lambda a: array.array("i", [a[0]] + [b - c for b, c in zip(a[1:], a)])
    out = [step(xs), step(ys)]
    if sys.byteorder == "big":
        [a.byteswap() for a in out]
    head = json.dumps({"scale": SCALE, "rings": rings}).encode()
    (places.DIR / "states.bin").write_bytes(lzma.compress(head + b"\n" + out[0].tobytes() + out[1].tobytes(), preset=9))
    print("states:", len({r[0] for r in rings}), "points:", len(xs))


def towns(src):
    rows = []
    for line in zipfile.ZipFile(src / "IN.zip").read("IN.txt").decode("utf-8").splitlines():
        c = line.split("\t")
        if c[6] == "P" and (c[7] not in SKIP or c[2] in KEEP) and c[2] not in WRONG and int(c[14] or 0) >= MIN_PEOPLE:
            lat, lon = float(c[4]), float(c[5])
            s = places.state_of(lat, lon)
            if s:
                name = c[2].strip()
                if (name, s) == ("Aurangabad", "Maharashtra"):
                    name = "Chhatrapati Sambhajinagar (Aurangabad)"
                rows.append((RENAMED.get(name, name), f"{lat:.4f}", f"{lon:.4f}", PEOPLE.get(name, c[14]), s))
    rows.sort(key=lambda r: -int(r[3]))
    (places.DIR / "towns.tsv").write_text("".join("\t".join(r) + "\n" for r in rows), encoding="utf-8")
    print("towns:", len(rows))


if __name__ == "__main__":
    places.DIR.mkdir(exist_ok=True)
    states(Path(sys.argv[1])); towns(Path(sys.argv[1]))
