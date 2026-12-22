"""Satellite element sets from CelesTrak and visible-pass prediction with Skyfield (SGP4)."""
from __future__ import annotations

import csv
import io
import math
from datetime import datetime, timedelta, timezone

import warnings

import numpy as np
from skyfield.api import EarthSatellite, Loader, wgs84

from . import fetch
from .config import settings

# skyfield-data warns that its bundled Earth-orientation file has expired; Asteria uses the
# built-in timescale, so that file is never read.
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from skyfield_data import get_skyfield_data_path

    _loader = Loader(get_skyfield_data_path(), expire=False)
    ts = _loader.timescale(builtin=True)
    eph = _loader("de421.bsp")
EARTH, SUN = eph["earth"], eph["sun"]

GROUPS = {
    "stations": "Space stations",
    "visual": "Brightest 100+",
    "science": "Science",
    "weather": "Weather",
    "gnss": "Navigation (GNSS)",
    "starlink": "Starlink",
    "oneweb": "OneWeb",
    "geo": "Geostationary",
    "last-30-days": "Launched in the last 30 days",
    "amateur": "Amateur radio",
}

# Intrinsic (standard) magnitudes at 1000 km range and 50% illumination, where known.
STD_MAG = {25544: -1.8, 48274: -0.8, 20580: 2.2, 43013: 4.2, 27386: 3.5, 25994: 4.0, 28654: 4.0}

for g, label in GROUPS.items():
    fetch.register(f"celestrak:{g}", f"CelesTrak GP – {label}",
                   f"https://celestrak.org/NORAD/elements/gp.php?GROUP={g}&FORMAT=csv", "Satellites")


def parse_omm(text: str, group: str) -> list[dict]:
    """CelesTrak's CSV form of the CCSDS Orbit Mean-Elements Message.

    The classic TLE format has no room for the 6-digit catalogue numbers used since July 2026,
    so anything newer is only published this way.
    """
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        try:
            for k in ("MEAN_MOTION", "ECCENTRICITY", "INCLINATION", "BSTAR"):
                float(r[k])
            out.append({"name": r["OBJECT_NAME"].strip(), "norad": int(r["NORAD_CAT_ID"]), "group": group,
                        "omm": {k: r[k] for k in OMM_FIELDS}})
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
    return out


OMM_FIELDS = ("OBJECT_NAME", "OBJECT_ID", "EPOCH", "MEAN_MOTION", "ECCENTRICITY", "INCLINATION", "RA_OF_ASC_NODE",
              "ARG_OF_PERICENTER", "MEAN_ANOMALY", "EPHEMERIS_TYPE", "CLASSIFICATION_TYPE", "NORAD_CAT_ID",
              "ELEMENT_SET_NO", "REV_AT_EPOCH", "BSTAR", "MEAN_MOTION_DOT", "MEAN_MOTION_DDOT")
# What the browser needs to propagate: sent as a bare array, since Starlink alone is ~10,000 rows
WIRE_FIELDS = ("EPOCH", "MEAN_MOTION", "ECCENTRICITY", "INCLINATION", "RA_OF_ASC_NODE", "ARG_OF_PERICENTER",
               "MEAN_ANOMALY", "BSTAR", "MEAN_MOTION_DOT", "MEAN_MOTION_DDOT")


def wire(s: dict) -> dict:
    o = s["omm"]
    return {"name": s["name"], "norad": s["norad"], "group": s["group"],
            "el": [o["EPOCH"], *(float(o[k]) for k in WIRE_FIELDS[1:])]}


def build(s: dict) -> EarthSatellite:
    return EarthSatellite.from_omm(ts, s["omm"])


async def tle_group(group: str) -> dict:
    if group not in GROUPS:
        return fetch.unavailable("unknown group")

    async def produce():
        text = await fetch.get_text("https://celestrak.org/NORAD/elements/gp.php",
                                    params={"GROUP": group, "FORMAT": "csv"})
        sats = parse_omm(text, group)
        if not sats:
            raise ValueError("no element sets in response")
        return sats

    # CelesTrak asks clients not to re-download unchanged data more than every 2 hours
    return await fetch.safe(f"omm:{group}", 6 * 3600, produce, f"celestrak:{group}")


def _magnitude(norad: int, rng_km: float, phase_angle: float) -> float | None:
    std = STD_MAG.get(norad)
    if std is None:
        return None
    f = (math.sin(phase_angle) + (math.pi - phase_angle) * math.cos(phase_angle)) / math.pi
    if f <= 0:
        return None
    return round(std + 5 * math.log10(rng_km / 1000) - 2.5 * math.log10(f / (1 / math.pi)), 1)


def visible_arc(sat: EarthSatellite, topos, rise, sets, sun_dir) -> dict | None:
    """The part of a pass in sunlight: where a satellite fades in or out against Earth's shadow.

    `sun_dir` is the geocentric unit vector to the Sun; it barely moves during a pass."""
    n = max(2, int((sets - rise) * 8640) + 1)  # every 10 seconds
    t = ts.tt_jd(np.linspace(rise.tt, sets.tt, n))
    p = sat.at(t).position.km
    along = sun_dir @ p
    off_axis = np.linalg.norm(p - np.outer(sun_dir, along), axis=0)
    lit = np.flatnonzero((along > 0) | (off_axis > 6378.137))
    if len(lit) < 2:
        return None
    # the longest unbroken sunlit run
    runs = np.split(lit, np.flatnonzero(np.diff(lit) > 1) + 1)
    run = max(runs, key=len)
    if len(run) < 2:
        return None
    alt, az, dist = (sat - topos).at(t).altaz()
    pt = lambda i: {"time": t[int(i)].utc_iso(), "alt": round(float(alt.degrees[i]), 1), "az": round(float(az.degrees[i]), 1)}  # noqa: E731
    top = run[int(np.argmax(alt.degrees[run]))]
    return {"from": pt(run[0]), "until": pt(run[-1]), "top": pt(top), "top_t": t[int(top)],
            "enters_shadow": bool(run[-1] < n - 1), "leaves_shadow": bool(run[0] > 0)}


def compute_passes(sats: list[dict], lat: float, lon: float, elev: float, days: int,
                   min_alt: float, visible_only: bool = True) -> list[dict]:
    topos = wgs84.latlon(lat, lon, elevation_m=elev)
    observer = EARTH + topos
    t0 = ts.from_datetime(datetime.now(timezone.utc) - timedelta(minutes=10))
    t1 = ts.from_datetime(datetime.now(timezone.utc) + timedelta(days=days))
    out = []
    for s in sats:
        try:
            sat = build(s)
        except Exception:  # noqa: BLE001
            continue
        # Skip stale element sets (> 30 days from epoch) which give junk predictions
        if abs(t0 - sat.epoch) > 30:
            continue
        try:
            times, kinds = sat.find_events(topos, t0, t1, altitude_degrees=min_alt)
        except Exception:  # noqa: BLE001
            continue
        cur: dict = {}
        for t, k in zip(times, kinds):
            diff = sat - topos
            alt, az, dist = diff.at(t).altaz()
            point = {"time": t.utc_iso(), "alt": round(float(alt.degrees), 1), "az": round(float(az.degrees), 1)}
            if k == 0:
                cur = {"rise": point}
            elif k == 1 and cur:
                if "max" not in cur or point["alt"] > cur["max"]["alt"]:
                    cur["max"] = point
                    cur["_t"], cur["range_km"] = t, round(float(dist.km))
            elif k == 2 and "max" in cur:
                tm = cur.pop("_t")
                cur["set"] = point
                rise_t = ts.from_datetime(datetime.fromisoformat(cur["rise"]["time"].replace("Z", "+00:00")))
                cur["duration_s"] = int(round((t - rise_t) * 86400))
                sun_alt = float(observer.at(tm).observe(SUN).apparent().altaz()[0].degrees)
                cur["sun_alt"] = round(sun_alt, 1)
                arc = None
                if sun_alt < -6:
                    sun = EARTH.at(tm).observe(SUN).position.km
                    arc = visible_arc(sat, topos, rise_t, t, sun / np.linalg.norm(sun))
                cur["visible"] = cur["sunlit"] = arc is not None
                cur["mag"] = None
                if arc:
                    top_t = arc.pop("top_t")
                    cur["seen"] = arc
                    pos = sat.at(top_t).position.km
                    to_sun = EARTH.at(top_t).observe(SUN).position.km - pos
                    to_obs = -(sat - topos).at(top_t).position.km
                    rng = float(np.linalg.norm(to_obs))
                    cosang = float(to_sun @ to_obs) / (float(np.linalg.norm(to_sun)) * rng)
                    cur["mag"] = _magnitude(s["norad"], rng, math.acos(max(-1.0, min(1.0, cosang))))
                else:
                    cur["sunlit"] = bool(sat.at(tm).is_sunlit(eph))
                if cur["visible"] or not visible_only:
                    out.append({"name": s["name"], "norad": s["norad"], "group": s["group"], **cur})
                cur = {}
    out.sort(key=lambda p: p["rise"]["time"])
    return out


def ground_track(sat: dict, minutes: int = 95, step: int = 1) -> list[list[float]]:
    es = build(sat)
    now = datetime.now(timezone.utc)
    pts = []
    for m in range(-minutes // 2, minutes, step):
        t = ts.from_datetime(now + timedelta(minutes=m))
        sp = wgs84.subpoint_of(es.at(t))
        pts.append([round(float(sp.longitude.degrees), 3), round(float(sp.latitude.degrees), 3), m])
    return pts
