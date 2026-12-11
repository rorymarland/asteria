"""Satellite element sets from CelesTrak and visible-pass prediction with Skyfield (SGP4)."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import warnings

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
                   f"https://celestrak.org/NORAD/elements/gp.php?GROUP={g}&FORMAT=tle", "Satellites")


def parse_tle(text: str, group: str) -> list[dict]:
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    out = []
    i = 0
    while i + 2 < len(lines):
        name, l1, l2 = lines[i].strip(), lines[i + 1], lines[i + 2]
        if l1.startswith("1 ") and l2.startswith("2 "):
            out.append({"name": name, "norad": int(l1[2:7]), "l1": l1, "l2": l2, "group": group})
            i += 3
        else:
            i += 1
    return out


async def tle_group(group: str) -> dict:
    if group not in GROUPS:
        return fetch.unavailable("unknown group")

    async def produce():
        text = await fetch.get_text("https://celestrak.org/NORAD/elements/gp.php",
                                    params={"GROUP": group, "FORMAT": "tle"})
        sats = parse_tle(text, group)
        if not sats:
            raise ValueError("no element sets in response")
        return sats

    # CelesTrak asks clients not to re-download unchanged data more than every 2 hours
    return await fetch.safe(f"tle:{group}", 6 * 3600, produce, f"celestrak:{group}")


def _magnitude(norad: int, rng_km: float, phase_angle: float) -> float | None:
    std = STD_MAG.get(norad)
    if std is None:
        return None
    f = (math.sin(phase_angle) + (math.pi - phase_angle) * math.cos(phase_angle)) / math.pi
    if f <= 0:
        return None
    return round(std + 5 * math.log10(rng_km / 1000) - 2.5 * math.log10(f / (1 / math.pi)), 1)


def compute_passes(sats: list[dict], lat: float, lon: float, elev: float, days: int,
                   min_alt: float, visible_only: bool = True) -> list[dict]:
    topos = wgs84.latlon(lat, lon, elevation_m=elev)
    observer = EARTH + topos
    t0 = ts.from_datetime(datetime.now(timezone.utc) - timedelta(minutes=10))
    t1 = ts.from_datetime(datetime.now(timezone.utc) + timedelta(days=days))
    out = []
    for s in sats:
        try:
            sat = EarthSatellite(s["l1"], s["l2"], s["name"], ts)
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
                cur["max"] = point
                cur["range_km"] = round(float(dist.km))
                sunlit = bool(sat.at(t).is_sunlit(eph))
                sun_alt = observer.at(t).observe(SUN).apparent().altaz()[0].degrees
                cur["sunlit"] = sunlit
                cur["sun_alt"] = round(float(sun_alt), 1)
                cur["visible"] = bool(sunlit and float(sun_alt) < -6)
                # phase angle Sun–satellite–observer
                sat_pos = (EARTH + sat).at(t)
                to_sun = sat_pos.observe(SUN).position.km
                to_obs = -diff.at(t).position.km
                cosang = sum(a * b for a, b in zip(to_sun, to_obs)) / (
                    math.dist((0, 0, 0), to_sun) * math.dist((0, 0, 0), to_obs))
                cur["mag"] = _magnitude(s["norad"], float(dist.km), math.acos(max(-1, min(1, cosang))))
            elif k == 2 and "max" in cur:
                cur["set"] = point
                cur["duration_s"] = int(round((t - ts.from_datetime(
                    datetime.fromisoformat(cur["rise"]["time"].replace("Z", "+00:00")))) * 86400))
                if cur["visible"] or not visible_only:
                    out.append({"name": s["name"], "norad": s["norad"], "group": s["group"], **cur})
                cur = {}
    out.sort(key=lambda p: p["rise"]["time"])
    return out


def ground_track(sat: dict, minutes: int = 95, step: int = 1) -> list[list[float]]:
    es = EarthSatellite(sat["l1"], sat["l2"], sat["name"], ts)
    now = datetime.now(timezone.utc)
    pts = []
    for m in range(-minutes // 2, minutes, step):
        t = ts.from_datetime(now + timedelta(minutes=m))
        sp = wgs84.subpoint_of(es.at(t))
        pts.append([round(float(sp.longitude.degrees), 3), round(float(sp.latitude.degrees), 3), m])
    return pts
