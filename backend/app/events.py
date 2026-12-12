"""Astronomical event finder: phases, eclipses, conjunctions, oppositions, elongations,
seasons, lunar apsides/supermoons and meteor-shower peaks for a location.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

import astronomy as ae

from .astro import PLANETS, horizontal, iso, observer, to_time

# Meteor showers (IMO working list). Peak given as solar longitude (J2000), so the
# date is computed for any year. ZHR is the typical peak rate under ideal skies.
SHOWERS = [
    {"code": "QUA", "width": 7, "name": "Quadrantids", "lambda": 283.15, "zhr": 80, "ra": 230, "dec": 49, "v": 41,
     "active": "28 Dec – 12 Jan", "parent": "2003 EH1", "days": 1},
    {"code": "LYR", "width": 8, "name": "Lyrids", "lambda": 32.32, "zhr": 18, "ra": 271, "dec": 34, "v": 49,
     "active": "14 – 30 Apr", "parent": "C/1861 G1 (Thatcher)", "days": 2},
    {"code": "ETA", "width": 20, "name": "Eta Aquariids", "lambda": 45.5, "zhr": 50, "ra": 338, "dec": -1, "v": 66,
     "active": "19 Apr – 28 May", "parent": "1P/Halley", "days": 4},
    {"code": "SDA", "width": 22, "name": "Southern Delta Aquariids", "lambda": 127.0, "zhr": 25, "ra": 340, "dec": -16, "v": 41,
     "active": "12 Jul – 23 Aug", "parent": "96P/Machholz", "days": 6},
    {"code": "CAP", "width": 20, "name": "Alpha Capricornids", "lambda": 127.0, "zhr": 5, "ra": 307, "dec": -10, "v": 23,
     "active": "3 Jul – 15 Aug", "parent": "169P/NEAT", "days": 6},
    {"code": "PER", "width": 20, "name": "Perseids", "lambda": 140.0, "zhr": 100, "ra": 48, "dec": 58, "v": 59,
     "active": "17 Jul – 24 Aug", "parent": "109P/Swift–Tuttle", "days": 3},
    {"code": "DRA", "width": 2, "name": "Draconids", "lambda": 195.4, "zhr": 10, "ra": 262, "dec": 54, "v": 20,
     "active": "6 – 10 Oct", "parent": "21P/Giacobini–Zinner", "days": 1},
    {"code": "STA", "width": 35, "name": "Southern Taurids", "lambda": 197.0, "zhr": 5, "ra": 32, "dec": 9, "v": 27,
     "active": "10 Sep – 20 Nov", "parent": "2P/Encke", "days": 10},
    {"code": "ORI", "width": 18, "name": "Orionids", "lambda": 208.0, "zhr": 20, "ra": 95, "dec": 16, "v": 66,
     "active": "2 Oct – 7 Nov", "parent": "1P/Halley", "days": 4},
    {"code": "NTA", "width": 25, "name": "Northern Taurids", "lambda": 230.0, "zhr": 5, "ra": 58, "dec": 22, "v": 29,
     "active": "20 Oct – 10 Dec", "parent": "2P/Encke", "days": 10},
    {"code": "LEO", "width": 12, "name": "Leonids", "lambda": 235.27, "zhr": 15, "ra": 152, "dec": 22, "v": 71,
     "active": "6 – 30 Nov", "parent": "55P/Tempel–Tuttle", "days": 2},
    {"code": "GEM", "width": 8, "name": "Geminids", "lambda": 262.2, "zhr": 150, "ra": 112, "dec": 33, "v": 35,
     "active": "4 – 20 Dec", "parent": "3200 Phaethon", "days": 3},
    {"code": "URS", "width": 5, "name": "Ursids", "lambda": 270.7, "zhr": 10, "ra": 217, "dec": 76, "v": 33,
     "active": "17 – 26 Dec", "parent": "8P/Tuttle", "days": 1},
]

# Bright stars and clusters the Moon and planets regularly pass (J2000 RA hours, Dec degrees)
MARKERS = {
    "Regulus": (10.1395, 11.967), "Spica": (13.4199, -11.161), "Antares": (16.4901, -26.432),
    "Aldebaran": (4.5987, 16.509), "Pollux": (7.7553, 28.026), "Pleiades": (3.7833, 24.117),
    "Beehive Cluster": (8.6667, 19.983),
}


def sun_lon_j2000(t: ae.Time) -> float:
    """Geocentric ecliptic longitude of the Sun referred to the J2000 equinox (IMO convention)."""
    return (ae.EclipticLongitude(ae.Body.Earth, t) + 180.0) % 360.0


def find_solar_longitude(target: float, start: ae.Time, days: float) -> list[ae.Time]:
    out = []
    step = 1.0
    t = start
    prev = (sun_lon_j2000(t) - target + 540) % 360 - 180
    while t.ut - start.ut < days:
        t2 = t.AddDays(step)
        cur = (sun_lon_j2000(t2) - target + 540) % 360 - 180
        if prev < 0 <= cur and cur - prev < 5:
            lo, hi = t, t2
            for _ in range(40):
                m = lo.AddDays((hi.ut - lo.ut) / 2)
                v = (sun_lon_j2000(m) - target + 540) % 360 - 180
                if v < 0:
                    lo = m
                else:
                    hi = m
            out.append(hi)
        t, prev = t2, cur
    return out


def _ev(kind: str, title: str, t: ae.Time, detail: str = "", importance: int = 2, **extra) -> dict:
    return {"type": kind, "title": title, "time": iso(t), "detail": detail,
            "importance": importance, **extra}


def _sep(ra1: float, dec1: float, ra2: float, dec2: float) -> float:
    r1, d1, r2, d2 = map(math.radians, (ra1 * 15, dec1, ra2 * 15, dec2))
    c = math.sin(d1) * math.sin(d2) + math.cos(d1) * math.cos(d2) * math.cos(r1 - r2)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def find_events(lat: float, lon: float, elev: float, start_dt: datetime, days: int = 365) -> list[dict]:
    obs = observer(lat, lon, elev)
    start = to_time(start_dt)
    end_ut = start.ut + days
    events: list[dict] = []

    def within(t: ae.Time | None) -> bool:
        return t is not None and start.ut <= t.ut <= end_ut

    # Moon phases and supermoons
    mq = ae.SearchMoonQuarter(start)
    names = ["New Moon", "First Quarter", "Full Moon", "Last Quarter"]
    while mq.time.ut <= end_ut:
        dist = ae.GeoMoon(mq.time).Length() * 149_597_870.7
        alt = horizontal(ae.Body.Moon, mq.time, obs)[0]
        title = names[mq.quarter]
        imp = 2 if mq.quarter in (0, 2) else 1
        detail = f"Distance {dist:,.0f} km"
        if mq.quarter == 2 and dist < 362_000:
            title, imp = "Full Moon (supermoon)", 3
        if mq.quarter == 0 and dist < 362_000:
            title = "New Moon (super new moon)"
        events.append(_ev("moon-phase", title, mq.time, detail, imp, quarter=mq.quarter,
                          alt=round(alt, 1), distance_km=round(dist)))
        mq = ae.NextMoonQuarter(mq)

    # Lunar perigee / apogee
    ap = ae.SearchLunarApsis(start)
    while ap.time.ut <= end_ut:
        kind = "Perigee" if ap.kind == ae.ApsisKind.Pericenter else "Apogee"
        events.append(_ev("lunar-apsis", f"Moon at {kind.lower()}", ap.time,
                          f"{ap.dist_km:,.0f} km from Earth", 1, distance_km=round(ap.dist_km)))
        ap = ae.NextLunarApsis(ap)

    # Seasons
    for year in range(start_dt.year, start_dt.year + days // 365 + 2):
        s = ae.Seasons(year)
        for t, name in ((s.mar_equinox, "March equinox"), (s.jun_solstice, "June solstice"),
                        (s.sep_equinox, "September equinox"), (s.dec_solstice, "December solstice")):
            if within(t):
                events.append(_ev("season", name, t, "", 2))

    # Lunar eclipses (visible if the Moon is up at maximum)
    le = ae.SearchLunarEclipse(start)
    while le.peak.ut <= end_ut:
        alt = horizontal(ae.Body.Moon, le.peak, obs)[0]
        kind = le.kind.name.capitalize()
        dur = le.sd_total * 2 if le.sd_total > 0 else (le.sd_partial * 2 if le.sd_partial > 0 else le.sd_penum * 2)
        events.append(_ev("eclipse", f"{kind} lunar eclipse", le.peak,
                          f"Moon altitude at maximum {alt:.0f}°, {'visible' if alt > 0 else 'not visible'} from here. "
                          f"{'Totality' if le.sd_total > 0 else 'Main phase'} lasts {dur:.0f} min.",
                          3 if alt > 0 else 2, visible=alt > 0, alt=round(alt, 1),
                          start=iso(le.peak.AddDays(-le.sd_penum / 1440)), end=iso(le.peak.AddDays(le.sd_penum / 1440))))
        le = ae.NextLunarEclipse(le.peak)

    # Solar eclipses: global, and local circumstances for this location
    ge = ae.SearchGlobalSolarEclipse(start)
    while ge.peak.ut <= end_ut:
        where = ""
        if ge.latitude is not None and not math.isnan(ge.latitude):
            where = f"Greatest eclipse at {ge.latitude:.1f}°, {ge.longitude:.1f}°."
        local = ae.SearchLocalSolarEclipse(ge.peak.AddDays(-1), obs)
        loc_txt, vis = "Not visible from here.", False
        if abs(local.peak.time.ut - ge.peak.ut) < 1 and local.peak.altitude > 0:
            vis = True
            loc_txt = (f"Visible from here as a {local.kind.name.lower()} eclipse: "
                       f"{local.obscuration * 100:.0f}% of the Sun covered, Sun at {local.peak.altitude:.0f}°.")
        events.append(_ev("eclipse", f"{ge.kind.name.capitalize()} solar eclipse", ge.peak,
                          f"{where} {loc_txt}".strip(), 3 if vis else 2, visible=vis))
        ge = ae.NextGlobalSolarEclipse(ge.peak)

    # Oppositions and conjunctions with the Sun
    for body in PLANETS:
        inferior = body in (ae.Body.Mercury, ae.Body.Venus)
        for rel, label in ((0, "inferior conjunction" if inferior else "opposition"),
                           (180, "superior conjunction" if inferior else "solar conjunction")):
            t = ae.SearchRelativeLongitude(body, rel, start)
            while within(t):
                imp = 3 if (label == "opposition" and body in (ae.Body.Mars, ae.Body.Jupiter, ae.Body.Saturn)) else 1
                mag = ae.Illumination(body, t).mag
                detail = f"Magnitude {mag:.1f}." + (" Best time of year to observe: up all night." if label == "opposition" else "")
                events.append(_ev("planet", f"{body.name} at {label}", t, detail, imp, body=body.name.lower()))
                t = ae.SearchRelativeLongitude(body, rel, t.AddDays(10))
        if inferior:
            t = start
            while True:
                el = ae.SearchMaxElongation(body, t)
                if not within(el.time):
                    break
                events.append(_ev("planet", f"{body.name} at greatest {el.visibility.name.lower()} elongation",
                                  el.time, f"{el.elongation:.1f}° from the Sun in the {el.visibility.name.lower()} sky.",
                                  2, body=body.name.lower()))
                t = el.time.AddDays(10)
            tr = ae.SearchTransit(body, start)
            if within(tr.peak):
                events.append(_ev("planet", f"Transit of {body.name}", tr.peak,
                                  f"{body.name} crosses the Sun's disc.", 3, body=body.name.lower()))

    # Close approaches: Moon–planet/star (topocentric, 1 h steps) and planet–planet (geocentric, 12 h steps)
    def scan(pairs, step_days, threshold, kind, topocentric):
        n = int(days / step_days) + 1
        series = {}
        objs = {x for pair in pairs for x in pair}
        for i in range(n):
            t = start.AddDays(i * step_days)
            pos = {o: _pos(o, t, obs if topocentric else None) for o in objs}
            for a, b in pairs:
                series.setdefault((a, b), []).append((t, _sep(*pos[a], *pos[b])))
        for (a, b), s in series.items():
            for i in range(1, len(s) - 1):
                if s[i][1] <= s[i - 1][1] and s[i][1] < s[i + 1][1] and s[i][1] < threshold:
                    t = s[i][0]
                    sun_alt = horizontal(ae.Body.Sun, t, obs)[0]
                    alt_a = horizontal(a, t, obs)[0] if isinstance(a, ae.Body) else None
                    imp = 3 if s[i][1] < 1 else 2
                    na = a.name if isinstance(a, ae.Body) else a
                    nb = b.name if isinstance(b, ae.Body) else b
                    detail = f"{s[i][1]:.1f}° apart."
                    visible = alt_a is not None and alt_a > 5 and sun_alt < -6
                    if alt_a is not None:
                        detail += f" {na} at {alt_a:.0f}° altitude, Sun at {sun_alt:.0f}° at closest approach."
                    if not visible:
                        imp -= 1
                    events.append(_ev(kind, f"{na} and {nb} close together", t, detail, imp,
                                      separation=round(s[i][1], 2), visible=visible))

    moon_pairs = [(ae.Body.Moon, p) for p in PLANETS if p not in (ae.Body.Uranus, ae.Body.Neptune)]
    moon_pairs += [(ae.Body.Moon, m) for m in MARKERS]
    scan(moon_pairs, 1 / 24, 3.5, "conjunction", True)
    bright = [ae.Body.Mercury, ae.Body.Venus, ae.Body.Mars, ae.Body.Jupiter, ae.Body.Saturn]
    pp = [(bright[i], bright[j]) for i in range(len(bright)) for j in range(i + 1, len(bright))]
    pp += [(p, m) for p in bright for m in ("Regulus", "Spica", "Antares", "Aldebaran", "Pollux", "Pleiades", "Beehive Cluster")]
    scan(pp, 0.5, 2.0, "conjunction", False)

    # Meteor shower peaks
    for sh in SHOWERS:
        for t in find_solar_longitude(sh["lambda"], start, days):
            illum = ae.Illumination(ae.Body.Moon, t).phase_fraction
            rad = ae.Horizon(t, obs, sh["ra"] / 15, sh["dec"], ae.Refraction.Normal).altitude
            moon_note = ("dark skies" if illum < 0.25 else "some moonlight" if illum < 0.6 else "strong moonlight")
            imp = 3 if sh["zhr"] >= 50 else 2 if sh["zhr"] >= 15 else 1
            events.append(_ev("meteor", f"{sh['name']} peak", t,
                              f"ZHR ~{sh['zhr']}, {sh['v']} km/s, parent {sh['parent']}. Moon {illum * 100:.0f}% lit ({moon_note}). "
                              f"Active {sh['active']}.", imp, code=sh["code"], zhr=sh["zhr"],
                              moon_illumination=round(illum, 2), radiant_alt=round(rad, 1),
                              radiant={"ra": sh["ra"], "dec": sh["dec"]}))

    events.sort(key=lambda e: e["time"])
    body_of = {b.name.lower(): b for b in PLANETS}
    for i, e in enumerate(events):
        e["id"] = f"{e['type']}-{e['time'][:16]}-{i}"
        t = to_time(datetime.fromisoformat(e["time"].replace("Z", "+00:00")))
        sun = horizontal(ae.Body.Sun, t, obs)[0]
        e["sun_alt"] = round(sun, 1)
        e["dark"] = sun < -6
        if e.get("body") in body_of and "alt" not in e:
            e["alt"] = round(horizontal(body_of[e["body"]], t, obs)[0], 1)
    return events


def _pos(x, t: ae.Time, obs: ae.Observer | None) -> tuple[float, float]:
    if isinstance(x, ae.Body):
        if obs is None:
            v = ae.GeoVector(x, t, True)
            eq = ae.EquatorFromVector(v)
            return eq.ra, eq.dec
        eq = ae.Equator(x, t, obs, False, True)
        return eq.ra, eq.dec
    return MARKERS[x]


def active_showers(t_dt: datetime) -> list[dict]:
    """Showers whose peak is within their activity half-width of the given time."""
    t = to_time(t_dt)
    lam = sun_lon_j2000(t)
    out = []
    for sh in SHOWERS:
        d = (lam - sh["lambda"] + 540) % 360 - 180
        width = sh["width"]
        if abs(d) <= width:
            out.append({**sh, "days_from_peak": round(d / 0.9856, 1)})
    return out


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
