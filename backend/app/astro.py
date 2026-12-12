"""Solar-system calculations using Astronomy Engine (the same library the browser uses).

Positions are topocentric and of-date, with standard refraction for altitudes.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

import astronomy as ae

from .config import settings

PLANETS = [
    ae.Body.Mercury, ae.Body.Venus, ae.Body.Mars, ae.Body.Jupiter,
    ae.Body.Saturn, ae.Body.Uranus, ae.Body.Neptune,
]
BODIES = [ae.Body.Sun, ae.Body.Moon, *PLANETS]

BODY_INFO = {
    "Sun": {"wiki": "Sun", "colour": "#ffd27a", "radius_km": 695700},
    "Moon": {"wiki": "Moon", "colour": "#e8e4d8", "radius_km": 1737.4},
    "Mercury": {"wiki": "Mercury_(planet)", "colour": "#b9b2a6", "radius_km": 2439.7},
    "Venus": {"wiki": "Venus", "colour": "#fff2c8", "radius_km": 6051.8},
    "Mars": {"wiki": "Mars", "colour": "#ff8a5c", "radius_km": 3389.5},
    "Jupiter": {"wiki": "Jupiter", "colour": "#f3d9b1", "radius_km": 69911},
    "Saturn": {"wiki": "Saturn", "colour": "#f0d68a", "radius_km": 58232},
    "Uranus": {"wiki": "Uranus", "colour": "#a6e3ef", "radius_km": 25362},
    "Neptune": {"wiki": "Neptune", "colour": "#7ea6ff", "radius_km": 24622},
}

AU_KM = 149_597_870.7


def iso(t: ae.Time | None) -> str | None:
    if t is None:
        return None
    return t.Utc().replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def to_time(dt: datetime) -> ae.Time:
    dt = dt.astimezone(timezone.utc)
    return ae.Time.Make(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second + dt.microsecond / 1e6)


def observer(lat: float, lon: float, elev: float) -> ae.Observer:
    return ae.Observer(lat, lon, elev)


def horizontal(body: ae.Body, t: ae.Time, obs: ae.Observer) -> tuple[float, float, ae.EquatorialCoordinates]:
    eq = ae.Equator(body, t, obs, True, True)
    hor = ae.Horizon(t, obs, eq.ra, eq.dec, ae.Refraction.Normal)
    return hor.altitude, hor.azimuth, eq


def moon_phase_name(angle: float) -> str:
    names = [
        (11.25, "New Moon"), (78.75, "Waxing Crescent"), (101.25, "First Quarter"),
        (168.75, "Waxing Gibbous"), (191.25, "Full Moon"), (258.75, "Waning Gibbous"),
        (281.25, "Last Quarter"), (348.75, "Waning Crescent"), (360.1, "New Moon"),
    ]
    for limit, name in names:
        if angle < limit:
            return name
    return "New Moon"


def body_state(body: ae.Body, t: ae.Time, obs: ae.Observer) -> dict:
    alt, az, eq = horizontal(body, t, obs)
    j2000 = ae.Equator(body, t, obs, False, True)
    dist_km = eq.dist * AU_KM
    name = body.name
    out = {
        "id": name.lower(), "name": name, "alt": round(alt, 3), "az": round(az, 3),
        "ra": round(j2000.ra * 15, 4), "dec": round(j2000.dec, 4),
        "ra_date": round(eq.ra * 15, 4), "dec_date": round(eq.dec, 4),
        "distance_km": round(dist_km), "distance_au": round(eq.dist, 6),
        "constellation": ae.Constellation(j2000.ra, j2000.dec).name,
        "colour": BODY_INFO[name]["colour"],
        "angular_diameter_arcsec": round(2 * math.degrees(math.atan(BODY_INFO[name]["radius_km"] / dist_km)) * 3600, 2),
    }
    if body != ae.Body.Sun:
        ill = ae.Illumination(body, t)
        out["mag"] = round(ill.mag, 2)
        out["illumination"] = round(ill.phase_fraction, 4)
        out["phase_angle"] = round(ill.phase_angle, 2)
        out["elongation"] = round(ae.AngleFromSun(body, t), 2)
    else:
        out["mag"] = -26.74
    if body == ae.Body.Moon:
        ang = ae.MoonPhase(t)
        out["phase"] = round(ang, 2)
        out["phase_name"] = moon_phase_name(ang)
        prev_new = ae.SearchMoonPhase(0, t.AddDays(-30), 30)
        out["age_days"] = round(t.ut - prev_new.ut, 2) if prev_new else None
    if body == ae.Body.Saturn:
        out["ring_tilt"] = round(ae.Illumination(body, t).ring_tilt, 2)
    return out


def rise_transit_set(body: ae.Body, obs: ae.Observer, start: ae.Time, limit: float = 1.2) -> dict:
    """Next rise after `start`, then the transit and set that follow that rise.

    If the body is already up at `start`, the transit and set of the current pass are used.
    """
    r = ae.SearchRiseSet(body, obs, ae.Direction.Rise, start, limit)
    up_now = horizontal(body, start, obs)[0] > 0
    anchor = start if (up_now or r is None) else r
    s = ae.SearchRiseSet(body, obs, ae.Direction.Set, anchor, limit)
    tr = ae.SearchHourAngle(body, obs, 0, anchor, +1)
    return {
        "rise": iso(r), "set": iso(s),
        "transit": iso(tr.time), "transit_alt": round(tr.hor.altitude, 2),
    }


def ephemeris(lat: float, lon: float, elev: float, when: datetime) -> dict:
    t = to_time(when)
    obs = observer(lat, lon, elev)
    out = []
    for b in BODIES:
        st = body_state(b, t, obs)
        st.update(rise_transit_set(b, obs, t.AddDays(-0.5)))
        out.append(st)
    sun_alt = out[0]["alt"]
    return {"time": iso(t), "sun_alt": sun_alt, "sky": sky_state(sun_alt), "bodies": out}


def sky_state(sun_alt: float) -> str:
    if sun_alt > -0.833:
        return "day"
    if sun_alt > -6:
        return "civil twilight"
    if sun_alt > -12:
        return "nautical twilight"
    if sun_alt > -18:
        return "astronomical twilight"
    return "night"


@lru_cache(maxsize=1)
def messier() -> list[dict]:
    path = settings.catalog_dir / "dsos.json"
    try:
        data = json.loads(path.read_text())
    except OSError:
        return []
    return [d for d in data if d["id"].startswith("M") and d["id"][1:].isdigit()]


def _search_alt(obs, direction, start, alt):
    return ae.SearchAltitude(ae.Body.Sun, obs, direction, start, 1.0, alt)


def horizon_at(profile: list[float] | None, az: float) -> float:
    """Local horizon altitude (terrain plus obstructions) at an azimuth; 0 when unknown."""
    if not profile:
        return 0.0
    n = len(profile)
    return float(profile[int(round(az / (360 / n))) % n])


def tonight(lat: float, lon: float, elev: float, day: date | None, tz: str,
            local_horizon: list[float] | None = None) -> dict:
    zone = ZoneInfo(tz)
    if day is None:
        now_local = datetime.now(zone)
        # Before 10:00 local we still treat "tonight" as the night just ending
        day = (now_local - timedelta(hours=10)).date()
    noon = datetime.combine(day, time(12, 0), zone)
    t0 = to_time(noon)
    obs = observer(lat, lon, elev)

    sunset = ae.SearchRiseSet(ae.Body.Sun, obs, ae.Direction.Set, t0, 1)
    sunrise = ae.SearchRiseSet(ae.Body.Sun, obs, ae.Direction.Rise, sunset or t0, 1)
    tw = {}
    for name, a in (("civil", -6), ("nautical", -12), ("astronomical", -18)):
        dusk = _search_alt(obs, ae.Direction.Set, t0, a)
        dawn = _search_alt(obs, ae.Direction.Rise, dusk, a) if dusk else None
        if dusk and dawn and dawn.ut - dusk.ut > 0.9:
            dusk = dawn = None
        tw[name] = {"dusk": iso(dusk), "dawn": iso(dawn)}

    start = sunset.AddDays(-1 / 24) if sunset else t0
    end = sunrise.AddDays(1 / 24) if sunrise else t0.AddDays(1)
    n = max(2, int((end.ut - start.ut) * 24 * 6))  # 10-minute steps
    times = [start.AddDays(i * (end.ut - start.ut) / n) for i in range(n + 1)]

    curves: dict[str, list[float]] = {}
    azimuths: dict[str, list[float]] = {}
    for b in BODIES:
        hz = [horizontal(b, tt, obs) for tt in times]
        curves[b.name.lower()] = [round(h[0], 2) for h in hz]
        azimuths[b.name.lower()] = [round(h[1], 1) for h in hz]

    def clear_span(key: str, idx: list[int]) -> tuple[str | None, str | None]:
        """First and last moments a body is above the local horizon within the given steps."""
        up = [i for i in idx if curves[key][i] > horizon_at(local_horizon, azimuths[key][i]) + 0.5]
        return (iso(times[up[0]]), iso(times[up[-1]])) if up else (None, None)
    sun_curve = curves["sun"]
    moon_curve = curves["moon"]

    # Darkness windows: astronomical dark, and astronomical dark with the Moon down
    def windows(mask: list[bool]) -> list[dict]:
        res, cur = [], None
        for i, m in enumerate(mask):
            if m and cur is None:
                cur = i
            if (not m or i == len(mask) - 1) and cur is not None:
                j = i if m else i - 1
                res.append({"start": iso(times[cur]), "end": iso(times[j]),
                            "hours": round((times[j].ut - times[cur].ut) * 24, 2)})
                cur = None
        return [w for w in res if w["hours"] > 0]

    astro_dark = [s < -18 for s in sun_curve]
    moonless = [s < -18 and m < -0.5 for s, m in zip(sun_curve, moon_curve)]
    nautical_dark = [s < -12 for s in sun_curve]

    mid = times[len(times) // 2]
    moon = body_state(ae.Body.Moon, mid, obs)
    moon.update(rise_transit_set(ae.Body.Moon, obs, t0))
    if local_horizon:
        moon["clear_from"], moon["clear_until"] = clear_span("moon", list(range(len(times))))

    planets = []
    dark_idx = [i for i, s in enumerate(sun_curve) if s < -6] or list(range(len(times)))
    for b in PLANETS:
        c = curves[b.name.lower()]
        best = max(dark_idx, key=lambda i: c[i])
        st = body_state(b, times[best], obs)
        st.update(rise_transit_set(b, obs, t0))
        st["best_time"] = iso(times[best])
        st["best_alt"] = c[best]
        k = b.name.lower()
        visible_steps = [i for i in dark_idx
                         if c[i] > max(8.0, horizon_at(local_horizon, azimuths[k][i]) + 1)]
        if local_horizon:
            st["clear_from"], st["clear_until"] = clear_span(k, dark_idx)
        st["visible"] = bool(visible_steps) and st["elongation"] > 12
        st["visible_hours"] = round(len(visible_steps) / 6, 1)
        planets.append(st)

    # Deep-sky picks: Messier objects well placed during darkness
    dark_for_dso = [i for i, s in enumerate(sun_curve) if s < -15] or dark_idx
    sample = dark_for_dso[:: max(1, len(dark_for_dso) // 12)]
    targets = []
    for d in messier():
        best_alt, best_i = -90.0, None
        for i in sample:
            h = ae.Horizon(times[i], obs, d["ra"] / 15, d["dec"], ae.Refraction.Normal)
            if h.altitude <= horizon_at(local_horizon, h.azimuth) + 2:
                continue  # hidden behind hills, trees or buildings at this time
            if h.altitude > best_alt:
                best_alt, best_i = h.altitude, i
        if best_alt < 30 or best_i is None:
            continue
        mag = d["mag"] if isinstance(d["mag"], (int, float)) else 9
        # Moonlight hurts faint diffuse targets: penalise by lunar illumination when the Moon is up
        moon_up = moon_curve[best_i] > 0
        penalty = (moon["illumination"] * 3 if moon_up else 0) + (0 if d["type"] in ("oc", "gc", "ds") else 1)
        targets.append({**d, "best_alt": round(best_alt, 1), "best_time": iso(times[best_i]),
                        "score": round(mag + penalty - best_alt / 30, 2)})
    targets.sort(key=lambda x: x["score"])

    return {
        "date": day.isoformat(),
        "location": {"lat": lat, "lon": lon, "elevation": elev, "tz": tz},
        "sunset": iso(sunset), "sunrise": iso(sunrise),
        "twilight": tw,
        "dark_hours": round(sum(astro_dark) / 6, 1),
        "windows": {
            "astronomical": windows(astro_dark),
            "moonless": windows(moonless),
            "nautical": windows(nautical_dark),
        },
        "moon": moon,
        "planets": planets,
        "targets": targets[:16],
        "curves": {"times": [iso(t) for t in times], **curves},
        "local_horizon": bool(local_horizon),
    }
