#!/usr/bin/env python3
"""Build Asteria's compact sky catalogues from d3-celestial (BSD-3, Olaf Frohn).

Usage: python3 scripts/build_catalog.py [source_dir]
Fetches the source JSON from GitHub if source_dir is not given.
Outputs into frontend/static/data/.
"""
import json
import os
import sys
import urllib.request

BASE = "https://raw.githubusercontent.com/ofrohn/d3-celestial/master/data/"
FILES = [
    "stars.8.json", "starnames.json", "constellations.json",
    "constellations.lines.json", "messier.json", "dsos.6.json",
    "dsonames.json", "mw.json",
]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "frontend", "static", "data")


def load(src, name):
    if src:
        with open(os.path.join(src, name), encoding="utf-8") as fh:
            return json.load(fh)
    with urllib.request.urlopen(BASE + name) as r:
        return json.load(r)


def ra(lon):
    return round(lon % 360, 4)


def dump(name, obj):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, separators=(",", ":"), ensure_ascii=False)
    print(f"{name}: {os.path.getsize(path) / 1024:.0f} KiB")


def clean(s):
    return (s or "").replace(" ", " ").strip()


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else None

    # Stars: [ra, dec, mag, bv, hip], sorted by brightness
    stars = []
    for f in load(src, "stars.8.json")["features"]:
        lon, lat = f["geometry"]["coordinates"]
        bv = f["properties"].get("bv")
        try:
            bv = round(float(bv), 2)
        except (TypeError, ValueError):
            bv = 0.6
        stars.append([ra(lon), round(lat, 4), round(f["properties"]["mag"], 2), bv, f["id"]])
    stars.sort(key=lambda s: s[2])
    # Naked-eye stars load first so the sky paints immediately; fainter ones stream in after
    dump("stars-bright.json", [x for x in stars if x[2] <= 6.0])
    dump("stars-deep.json", [x for x in stars if x[2] > 6.0])

    # Star names (only stars with a proper name or Bayer/Flamsteed designation)
    names = {}
    for hip, p in load(src, "starnames.json").items():
        if p.get("name") or p.get("bayer") or p.get("flam"):
            names[hip] = {
                "n": clean(p.get("name")),
                "b": clean(p.get("bayer")),
                "f": clean(p.get("flam")),
                "c": p.get("c", ""),
            }
    dump("starnames.json", names)

    # Constellations with stick figures
    lines = {f["id"]: f["geometry"]["coordinates"] for f in load(src, "constellations.lines.json")["features"]}
    cons = []
    for f in load(src, "constellations.json")["features"]:
        p = f["properties"]
        lon, lat = f["geometry"]["coordinates"]
        cons.append({
            "id": f["id"], "name": p.get("en") or p.get("name"), "gen": p.get("gen"),
            "rank": int(p.get("rank", 3)), "ra": ra(lon), "dec": round(lat, 3),
            "lines": [[[ra(a), round(b, 3)] for a, b in seg] for seg in lines.get(f["id"], [])],
        })
    dump("constellations.json", cons)

    # Deep sky: Messier catalogue plus named bright NGC/IC objects
    dsonames = load(src, "dsonames.json")
    dsos, seen = [], set()
    for f in load(src, "messier.json")["features"]:
        p = f["properties"]
        lon, lat = f["geometry"]["coordinates"]
        dsos.append({"id": f["id"], "name": p.get("alt") or "", "desig": p.get("desig", ""),
                     "type": p.get("type", ""), "mag": p.get("mag"), "dim": p.get("dim", ""),
                     "ra": ra(lon), "dec": round(lat, 3)})
        seen.add(p.get("desig", "").replace(" ", ""))
    for f in load(src, "dsos.6.json")["features"]:
        p = f["properties"]
        desig = p.get("desig", "")
        key = desig.replace(" ", "")
        if key in seen or desig.startswith("M "):
            continue
        name = dsonames.get(desig.split(" ")[-1], {}).get("name") if desig.startswith("NGC") else ""
        try:
            mag = float(p.get("mag"))
        except (TypeError, ValueError):
            continue
        if not name and mag > 8.5:
            continue
        lon, lat = f["geometry"]["coordinates"]
        dsos.append({"id": desig, "name": name or "", "desig": desig, "type": p.get("type", ""),
                     "mag": mag, "dim": p.get("dim", ""), "ra": ra(lon), "dec": round(lat, 3)})
    dump("dsos.json", dsos)

    # Milky Way outline: 5 brightness levels, decimated
    mw = []
    for f in load(src, "mw.json")["features"]:
        polys = []
        for poly in f["geometry"]["coordinates"]:
            ring = poly[0]
            step = 2 if len(ring) > 60 else 1
            pts = [[round(lon % 360, 2), round(lat, 2)] for lon, lat in ring[::step]]
            if len(pts) >= 4:
                polys.append(pts)
        mw.append(polys)
    dump("milkyway.json", mw)


if __name__ == "__main__":
    main()
