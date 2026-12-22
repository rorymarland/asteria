"""Comets: orbital elements from the Minor Planet Center, propagated here and in the browser.

The MPC publishes osculating elements for the current epoch every day, so a two-body orbit is
good to well under an arcminute for the weeks around it. Every kind of orbit (ellipse, parabola,
hyperbola) goes through one universal-variable solver started at perihelion.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone

import astronomy as ae

from . import fetch
from .astro import horizon_at, iso, observer, to_time

URL = "https://www.minorplanetcenter.net/iau/MPCORB/CometEls.txt"
fetch.register("mpc:comets", "Minor Planet Center – comet elements", URL, "Small bodies")

K = 0.01720209895  # Gaussian gravitational constant: AU^1.5 per day
OBLIQ = math.radians(23.4392911)  # J2000 obliquity
C_AUDAY = 173.1446326846693


def comet_id(name: str) -> str:
    """'C/2025 Y1 (ATLAS)' -> 'comet-c2025y1'; '2P/Encke' -> 'comet-2p'."""
    m = re.match(r"(\d+[A-Z](?:-[A-Z]+)?)/", name)
    core = m.group(1) if m else re.sub(r"\(.*$", "", name)
    return "comet-" + re.sub(r"[^a-z0-9-]", "", core.lower())


def parse_elements(text: str) -> list[dict]:
    """MPC fixed-column comet format (CometEls.txt)."""
    out, seen = [], set()
    for ln in text.splitlines():
        try:
            name = ln[102:158].strip()
            y, m, d = int(ln[14:18]), int(ln[19:21]), float(ln[22:29])
            # .ut of a calendar date is just its day count, which is what a TT date needs too
            tp = ae.Time.Make(y, m, 1, 0, 0, 0).ut + (d - 1)
            row = {"id": comet_id(name), "name": name, "tp": round(tp, 5), "q": float(ln[30:39]), "e": float(ln[41:49]),
                   "w": float(ln[51:59]), "node": float(ln[61:69]), "i": float(ln[71:79]),
                   "g": float(ln[91:95]), "k": float(ln[96:100])}
        except (ValueError, IndexError):
            continue  # fragments without magnitudes, or a damaged line
        if name and row["id"] not in seen:
            seen.add(row["id"])
            out.append(row)
    return out


def _stumpff(z: float) -> tuple[float, float]:
    if z > 1e-3:
        s = math.sqrt(z)
        return (1 - math.cos(s)) / z, (s - math.sin(s)) / (z * s)
    if z < -1e-3:
        s = math.sqrt(-z)
        return (math.cosh(s) - 1) / -z, (math.sinh(s) - s) / (-z * s)
    return 0.5 - z / 24 + z * z / 720, 1 / 6 - z / 120 + z * z / 5040


def perifocal(q: float, e: float, dt: float) -> tuple[float, float]:
    """In-plane position (AU, x towards perihelion) `dt` days from perihelion, for any e."""
    alpha = (1 - e) / q
    if alpha > 1e-9:  # periodic: use the nearest perihelion
        period = 2 * math.pi / (K * alpha ** 1.5)
        dt -= period * round(dt / period)
    target = K * abs(dt)
    lo, hi = 0.0, target / q  # radius is never below q, so this bounds the root
    if alpha > 1e-9:
        hi = min(hi, 1.0001 * math.pi / math.sqrt(alpha))
    chi = min(hi, (6 * target) ** (1 / 3)) if target else 0.0
    for _ in range(80):
        z = alpha * chi * chi
        if z < -2.5e5:
            hi = chi
            chi = (lo + hi) / 2
            continue
        c, s = _stumpff(z)
        f = e * chi ** 3 * s + q * chi - target
        if f > 0:
            hi = chi
        else:
            lo = chi
        step = f / (e * chi * chi * c + q)
        nxt = chi - step
        if not lo <= nxt <= hi:
            nxt = (lo + hi) / 2
        if abs(nxt - chi) < 1e-13 * (1 + chi):
            chi = nxt
            break
        chi = nxt
    c, s = _stumpff(alpha * chi * chi)
    x = q - chi * chi * c
    y = (target - chi ** 3 * s) * math.sqrt((1 + e) / q)
    return x, y if dt >= 0 else -y


def helio(el: dict, tt: float) -> tuple[float, float, float]:
    """Heliocentric J2000 equatorial position (AU)."""
    x, y = perifocal(el["q"], el["e"], tt - el["tp"])
    w, n, i = (math.radians(el[k]) for k in ("w", "node", "i"))
    cw, sw, cn, sn, ci, si = math.cos(w), math.sin(w), math.cos(n), math.sin(n), math.cos(i), math.sin(i)
    ex = (cw * cn - sw * sn * ci) * x + (-sw * cn - cw * sn * ci) * y
    ey = (cw * sn + sw * cn * ci) * x + (-sw * sn + cw * cn * ci) * y
    ez = sw * si * x + cw * si * y
    co, so = math.cos(OBLIQ), math.sin(OBLIQ)
    return ex, ey * co - ez * so, ey * so + ez * co


def state(el: dict, t: ae.Time, earth: ae.Vector | None = None) -> dict:
    """Geocentric astrometric J2000 place, distances and predicted magnitude."""
    earth = earth or ae.HelioVector(ae.Body.Earth, t)
    lt = 0.0
    for _ in range(2):
        hx, hy, hz = helio(el, t.tt - lt)
        gx, gy, gz = hx - earth.x, hy - earth.y, hz - earth.z
        delta = math.sqrt(gx * gx + gy * gy + gz * gz)
        lt = delta / C_AUDAY
    r = math.sqrt(hx * hx + hy * hy + hz * hz)
    re_ = earth.Length()
    cos_el = max(-1.0, min(1.0, -(gx * earth.x + gy * earth.y + gz * earth.z) / (delta * re_)))
    return {
        "ra": math.degrees(math.atan2(gy, gx)) % 360, "dec": math.degrees(math.asin(gz / delta)),
        "delta": delta, "r": r, "elongation": math.degrees(math.acos(cos_el)),
        "mag": el["g"] + 5 * math.log10(delta) + 2.5 * el["k"] * math.log10(r),
    }


async def elements() -> dict:
    async def produce():
        els = parse_elements(await fetch.get_text(URL))
        if len(els) < 100:
            raise ValueError("comet element file is incomplete")
        return els

    return await fetch.safe("mpc:comets", 24 * 3600, produce, "mpc:comets")


def visible(els: list[dict], lat: float, lon: float, elev: float, local_horizon, limit: float = 14.0,
            now: datetime | None = None) -> list[dict]:
    """Comets currently brighter than `limit`, with tonight's best view and the coming months' brightness."""
    now = now or datetime.now(timezone.utc)
    t = to_time(now)
    obs = observer(lat, lon, elev)
    earth = ae.HelioVector(ae.Body.Earth, t)
    # Weekly brightness for the next six months, to find what is on the way up
    weeks = [to_time(now + timedelta(days=7 * k)) for k in range(27)]
    earths = [ae.HelioVector(ae.Body.Earth, w) for w in weeks]
    # Half-hour steps through the next 24 h, keeping the dark ones
    dark = []
    for k in range(48):
        s = to_time(now + timedelta(minutes=30 * k))
        eq = ae.Equator(ae.Body.Sun, s, obs, True, True)
        if ae.Horizon(s, obs, eq.ra, eq.dec, ae.Refraction.Airless).altitude < -12:
            dark.append(s)
        elif dark:
            break  # the coming (or current) night only
    out = []
    for el in els:
        st = state(el, t, earth)
        curve = [state(el, w, x)["mag"] for w, x in zip(weeks, earths)]
        peak = min(range(len(curve)), key=curve.__getitem__)
        # Bright now, or going to be easier within six months
        if st["mag"] > limit and curve[peak] > limit - 2:
            continue
        best = None
        for s in dark:
            h = ae.Horizon(s, obs, *_of_date(st["ra"], st["dec"], s), ae.Refraction.Normal)
            clear = h.altitude > horizon_at(local_horizon, h.azimuth) + 1
            if clear and (best is None or h.altitude > best[0]):
                best = (h.altitude, h.azimuth, s)
        out.append({
            **el, **{k: round(v, 4) for k, v in st.items()},
            "constellation": ae.Constellation(st["ra"] / 15, st["dec"]).name,
            "best_alt": round(best[0], 1) if best else None, "best_az": round(best[1], 1) if best else None,
            "best_time": iso(best[2]) if best else None,
            "mag_curve": [{"time": iso(w), "mag": round(m, 1)} for w, m in zip(weeks, curve)],
            "peak_mag": round(curve[peak], 1), "peak_time": iso(weeks[peak]),
            "trend": "brightening" if curve[4] < curve[0] - 0.15 else "fading" if curve[4] > curve[0] + 0.15 else "steady",
        })
    out.sort(key=lambda c: c["mag"])
    return out


def _of_date(ra: float, dec: float, t: ae.Time) -> tuple[float, float]:
    v = ae.VectorFromSphere(ae.Spherical(dec, ra, 1.0), t)
    eq = ae.EquatorFromVector(ae.RotateVector(ae.Rotation_EQJ_EQD(t), v))
    return eq.ra, eq.dec
