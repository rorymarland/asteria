"""Nightly stargazing score.

Each dark hour is scored from cloud (the mean of several forecast models), darkness,
moonlight, transparency and light pollution. A night's score is its best two-hour window,
and the spread between models sets how confident that score is.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import astronomy as ae

from .astro import horizontal, observer, to_time

LABELS = [(80, "Excellent"), (65, "Good"), (45, "Fair"), (25, "Poor"), (0, "Bad")]


def label(score: float) -> str:
    return next(name for limit, name in LABELS if score >= limit)


def _parse(t: str) -> datetime:
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def darkness_factor(sun_alt: float) -> float:
    if sun_alt <= -18:
        return 1.0
    if sun_alt <= -12:
        return 0.75 + 0.25 * (-12 - sun_alt) / 6
    if sun_alt <= -6:
        return 0.4 + 0.35 * (-6 - sun_alt) / 6
    return 0.0


def moon_factor(moon_alt: float, illum: float) -> float:
    if moon_alt <= 0:
        return 1.0
    return 1 - 0.45 * illum * min(1.0, (moon_alt + 5) / 30)


def light_factor(bortle: int | None) -> float:
    b = bortle or 5
    return 1 - max(0, b - 3) * 0.04


def hour_score(cloud: float, sun_alt: float, moon_alt: float, illum: float,
               transparency: int | None, bortle: int | None) -> float:
    clear = max(0.0, 1 - cloud / 100) ** 1.3
    t = 1.0 if not transparency else 1.0 - (min(8, max(1, transparency)) - 1) * 0.03
    return 100 * clear * darkness_factor(sun_alt) * moon_factor(moon_alt, illum) * t * light_factor(bortle)


def confidence(spread: float | None) -> str:
    if spread is None:
        return "single model"
    if spread < 20:
        return "high"
    if spread < 40:
        return "medium"
    return "low"


def nightly(lat: float, lon: float, elev: float, bortle: int | None, tz: str,
            hourly: list[dict] | None, models: dict | None, astro7: list[dict] | None,
            aurora_status: str | None = None, kp_forecast: list[dict] | None = None,
            now: datetime | None = None) -> list[dict]:
    zone = ZoneInfo(tz)
    obs = observer(lat, lon, elev)

    # Hourly cloud: model mean where available, otherwise Open-Meteo's best match
    cloud: dict[str, dict] = {}
    for r in hourly or []:
        cloud[r["time"]] = {"cloud": r.get("cloud_cover"), "low": r.get("cloud_cover_low"), "spread": None,
                            "models": None}
    for r in (models or {}).get("hours", []):
        cloud[r["time"]] = {"cloud": r["mean"], "low": r.get("low_mean"), "spread": r["spread"],
                            "models": r["models"]}
    if not cloud:
        return []

    seven = [(_parse(r["time"]), r) for r in astro7 or []]

    def transparency_at(t: datetime) -> int | None:
        best = min(seven, key=lambda x: abs((x[0] - t).total_seconds()), default=None)
        if best and abs((best[0] - t).total_seconds()) <= 3 * 3600:
            return best[1].get("transparency")
        return None

    # Forecasts start at midnight UTC, so without this the first "night" would be the one just gone
    now = now or datetime.now(timezone.utc)
    hours = []
    for ts in sorted(cloud):
        c = cloud[ts]
        if c["cloud"] is None:
            continue
        t = _parse(ts)
        if t + timedelta(hours=1) <= now:
            continue
        at = to_time(t)
        sun = horizontal(ae.Body.Sun, at, obs)[0]
        if sun > -6:
            continue
        moon = horizontal(ae.Body.Moon, at, obs)[0]
        illum = ae.Illumination(ae.Body.Moon, at).phase_fraction
        tr = transparency_at(t)
        hours.append({"time": ts, "t": t, "cloud": round(c["cloud"]), "low": c["low"], "spread": c["spread"],
                      "models": c["models"], "sun_alt": round(sun, 1), "moon_alt": round(moon, 1),
                      "moon_illum": round(illum, 2), "transparency": tr,
                      "score": round(hour_score(c["cloud"], sun, moon, illum, tr, bortle))})

    # Group hours into nights by the local date of the evening they belong to
    nights: dict[str, list[dict]] = {}
    for h in hours:
        local = h["t"].astimezone(zone)
        key = (local - timedelta(hours=12)).date().isoformat()
        nights.setdefault(key, []).append(h)

    kp_by_time = [(_parse(k["time"]), k["kp"]) for k in kp_forecast or [] if k.get("kp") is not None]
    out = []
    for day, hs in sorted(nights.items()):
        if len(hs) < 2:
            continue
        # Best two consecutive hours
        best_i, best = 0, -1.0
        for i in range(len(hs) - 1):
            if (hs[i + 1]["t"] - hs[i]["t"]) > timedelta(hours=1, minutes=5):
                continue
            v = (hs[i]["score"] + hs[i + 1]["score"]) / 2
            if v > best:
                best_i, best = i, v
        # Extend the window while hours stay within 15 points of the best
        a, b = best_i, best_i + 1
        while a > 0 and hs[a - 1]["score"] >= best - 15 and best >= 25:
            a -= 1
        while b < len(hs) - 1 and hs[b + 1]["score"] >= best - 15 and best >= 25:
            b += 1
        window = hs[a:b + 1]
        spreads = [h["spread"] for h in window if h["spread"] is not None]
        spread = sum(spreads) / len(spreads) if spreads else None
        usable = sum(1 for h in hs if h["score"] >= 60)
        kp_max = max((kp for t, kp in kp_by_time if hs[0]["t"] <= t <= hs[-1]["t"] + timedelta(hours=3)), default=None)
        aurora = (aurora_status in ("yellow", "amber", "red") and day == hs[0]["t"].astimezone(zone).date().isoformat()) \
            or (kp_max is not None and kp_max >= 5)
        moon_up = sum(1 for h in hs if h["moon_alt"] > 0)
        score = round(best)
        out.append({
            "date": day,
            "score": score,
            "label": label(score),
            "confidence": confidence(spread),
            "spread": round(spread) if spread is not None else None,
            "best_window": {"start": window[0]["time"], "end": (window[-1]["t"] + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
                            "score": score},
            "usable_hours": usable,
            "moon_up_hours": moon_up,
            "moon_illum": hs[len(hs) // 2]["moon_illum"],
            "kp_max": kp_max,
            "aurora_possible": bool(aurora),
            "summary": summarise(score, window, spread, moon_up, len(hs), usable, zone),
            "hours": [{k: v for k, v in h.items() if k != "t"} for h in hs],
        })
    return out


def summarise(score: int, window: list[dict], spread: float | None, moon_up: int, n: int, usable: int, zone) -> str:
    fmt = lambda h: h["t"].astimezone(zone).strftime("%H:%M")  # noqa: E731
    end = (window[-1]["t"] + timedelta(hours=1)).astimezone(zone).strftime("%H:%M")
    agree = {None: "", "high": " Forecast models agree.", "medium": " Models broadly agree.",
             "low": " Models disagree, so treat this as uncertain."}[confidence(spread) if spread is not None else None]
    moon = " Moon down all night." if moon_up == 0 else (" Moon up all night." if moon_up >= n - 1 else "")
    if score < 25:
        return f"Mostly cloudy or bright all night.{agree}"
    if usable == 0:
        return f"Best spell {fmt(window[0])}–{end}, but nothing better than {label(score).lower()}.{agree}{moon}"
    return f"Best from {fmt(window[0])} to {end}, {usable} usable hour{'s' if usable != 1 else ''}.{agree}{moon}"
