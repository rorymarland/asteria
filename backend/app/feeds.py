"""Public data feeds: space weather, aurora, launches, near-Earth objects, APOD, people in space,
observing conditions, Wikipedia summaries and live solar/aurora imagery.
"""
from __future__ import annotations

import asyncio
import math
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any

from . import fetch
from .config import settings

SWPC = "https://services.swpc.noaa.gov"

R = fetch.register
R("swpc:kp", "NOAA SWPC – Planetary K-index", f"{SWPC}/products/noaa-planetary-k-index.json", "Space weather")
R("swpc:kp1m", "NOAA SWPC – 1-minute estimated Kp", f"{SWPC}/json/planetary_k_index_1m.json", "Space weather")
R("swpc:kpf", "NOAA SWPC – Kp forecast", f"{SWPC}/products/noaa-planetary-k-index-forecast.json", "Space weather")
R("swpc:plasma", "NOAA SWPC – Solar wind plasma (DSCOVR/ACE)", f"{SWPC}/products/solar-wind/plasma-1-day.json", "Space weather")
R("swpc:mag", "NOAA SWPC – Interplanetary magnetic field", f"{SWPC}/products/solar-wind/mag-1-day.json", "Space weather")
R("swpc:xray", "NOAA SWPC – GOES X-ray flux", f"{SWPC}/json/goes/primary/xrays-1-day.json", "Space weather")
R("swpc:scales", "NOAA SWPC – R/S/G scales", f"{SWPC}/products/noaa-scales.json", "Space weather")
R("swpc:alerts", "NOAA SWPC – Alerts and warnings", f"{SWPC}/products/alerts.json", "Space weather")
R("swpc:ovation", "NOAA SWPC – OVATION aurora model", f"{SWPC}/json/ovation_aurora_latest.json", "Aurora")
R("swpc:cycle", "NOAA SWPC – Solar cycle indices", f"{SWPC}/json/solar-cycle/observed-solar-cycle-indices.json", "Space weather")
R("aurorawatch", "AuroraWatch UK (Lancaster University)", "https://aurorawatch-api.lancs.ac.uk/0.2/status/", "Aurora")
R("donki", "NASA DONKI – CMEs, flares, storms", "https://api.nasa.gov/DONKI/", "Space weather")
R("apod", "NASA Astronomy Picture of the Day", "https://api.nasa.gov/planetary/apod", "Imagery")
R("epic", "NASA EPIC – Earth from DSCOVR", "https://epic.gsfc.nasa.gov/api/natural", "Imagery")
R("ll2", "The Space Devs – Launch Library 2", "https://ll.thespacedevs.com/", "Launches")
R("jpl:cad", "JPL SSD – Close approach data", "https://ssd-api.jpl.nasa.gov/cad.api", "Small bodies")
R("jpl:fireball", "JPL CNEOS – Fireballs", "https://ssd-api.jpl.nasa.gov/fireball.api", "Small bodies")
R("people", "People in space (corquaid ISS APIs / Open Notify)", "https://corquaid.github.io/international-space-station-APIs/", "Crewed spaceflight")
R("openmeteo", "Open-Meteo – cloud cover forecast", "https://api.open-meteo.com/v1/forecast", "Observing conditions")
R("7timer", "7Timer! ASTRO – seeing and transparency", "https://www.7timer.info/bin/astro.php", "Observing conditions")
R("wikipedia", "Wikipedia REST summaries", "https://en.wikipedia.org/api/rest_v1/", "Reference")
R("dialamoon", "NASA SVS Dial-a-Moon", "https://svs.gsfc.nasa.gov/api/dialamoon", "Imagery")
R("images", "SDO, SOHO LASCO, GOES SUVI and SWPC imagery", "https://sdo.gsfc.nasa.gov/", "Imagery")


def rows(data: Any) -> list[dict]:
    """SWPC products come either as header+rows arrays or as lists of objects."""
    if not data:
        return []
    if isinstance(data, list) and isinstance(data[0], list):
        head = [str(h) for h in data[0]]
        return [dict(zip(head, r)) for r in data[1:]]
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    return []


def num(v: Any) -> float | None:
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def iso_tag(v: str) -> str:
    v = str(v).strip().replace(" ", "T")
    if "." in v:
        v = v.split(".")[0]
    return v if v.endswith("Z") or "+" in v[10:] else v + "Z"


def flare_class(flux: float | None) -> str | None:
    if not flux or flux <= 0:
        return None
    for letter, base in (("X", 1e-4), ("M", 1e-5), ("C", 1e-6), ("B", 1e-7), ("A", 1e-8)):
        if flux >= base:
            return f"{letter}{flux / base:.1f}"
    return "A0.0"


# ---------------------------------------------------------------- space weather

async def _swpc(key: str, path: str, ttl: float):
    return await fetch.safe(key, ttl, lambda: fetch.get_json(f"{SWPC}{path}"), key)


async def space_weather() -> dict:
    (kp, kp1m, kpf, plasma, mag, xray, scales, alerts, cycle) = await asyncio.gather(
        _swpc("swpc:kp", "/products/noaa-planetary-k-index.json", 600),
        _swpc("swpc:kp1m", "/json/planetary_k_index_1m.json", 120),
        _swpc("swpc:kpf", "/products/noaa-planetary-k-index-forecast.json", 1800),
        _swpc("swpc:plasma", "/products/solar-wind/plasma-1-day.json", 120),
        _swpc("swpc:mag", "/products/solar-wind/mag-1-day.json", 120),
        _swpc("swpc:xray", "/json/goes/primary/xrays-1-day.json", 120),
        _swpc("swpc:scales", "/products/noaa-scales.json", 600),
        _swpc("swpc:alerts", "/products/alerts.json", 600),
        _swpc("swpc:cycle", "/json/solar-cycle/observed-solar-cycle-indices.json", 86400),
    )

    kp_series = [{"time": iso_tag(r.get("time_tag")), "kp": num(r.get("Kp") or r.get("kp"))}
                 for r in rows(kp["data"])]
    kp_now = None
    k1 = rows(kp1m["data"])
    if k1:
        last = k1[-1]
        kp_now = num(last.get("estimated_kp") or last.get("kp_index"))
    forecast = [{"time": iso_tag(r.get("time_tag")), "kp": num(r.get("kp") or r.get("Kp")),
                 "observed": r.get("observed"), "scale": r.get("noaa_scale")}
                for r in rows(kpf["data"])]

    def series(data, fields, step=5):
        out = []
        rs = rows(data)
        for r in rs[::step]:
            out.append({"time": iso_tag(r.get("time_tag")), **{f: num(r.get(f)) for f in fields}})
        if rs and (len(rs) - 1) % step:
            r = rs[-1]
            out.append({"time": iso_tag(r.get("time_tag")), **{f: num(r.get(f)) for f in fields}})
        return out

    wind = series(plasma["data"], ["density", "speed", "temperature"])
    imf = series(mag["data"], ["bz_gsm", "bt"])

    def latest(lst, key):
        for r in reversed(lst):
            if r.get(key) is not None:
                return r[key]
        return None

    xr = [r for r in rows(xray["data"]) if r.get("energy") == "0.1-0.8nm"]
    xseries = [{"time": iso_tag(r.get("time_tag")), "flux": num(r.get("flux"))} for r in xr[::5]]
    xnow = num(xr[-1].get("flux")) if xr else None
    xmax = max((num(r.get("flux")) or 0 for r in xr), default=None)

    sc = scales["data"] if isinstance(scales["data"], dict) else {}
    cur_scales = {}
    if "0" in sc:
        for k in ("R", "S", "G"):
            v = sc["0"].get(k) or {}
            cur_scales[k] = {"scale": v.get("Scale"), "text": v.get("Text")}

    alert_list = []
    for a in (alerts["data"] or [])[:15] if isinstance(alerts["data"], list) else []:
        msg = a.get("message", "")
        head = next((ln.strip() for ln in msg.splitlines() if ln.strip().startswith(("ALERT", "WARNING", "WATCH", "SUMMARY", "EXTENDED"))), "")
        alert_list.append({"issued": iso_tag(a.get("issue_datetime", "")), "id": a.get("product_id"),
                           "headline": head or msg.strip().splitlines()[0] if msg.strip() else "", "message": msg})

    ssn = []
    for r in rows(cycle["data"])[-36:]:
        ssn.append({"month": r.get("time-tag"), "ssn": num(r.get("ssn")), "smoothed": num(r.get("smoothed_ssn"))})

    stale = any(x.get("stale") for x in (kp, plasma, mag, xray))
    return {
        "kp": {"now": kp_now, "series": kp_series[-56:], "forecast": forecast},
        "solar_wind": {
            "speed": latest(wind, "speed"), "density": latest(wind, "density"),
            "bz": latest(imf, "bz_gsm"), "bt": latest(imf, "bt"),
            "series": wind[-150:], "imf": imf[-150:],
        },
        "xray": {"now": xnow, "class": flare_class(xnow), "max24h": xmax, "max_class": flare_class(xmax),
                 "series": xseries[-300:]},
        "scales": cur_scales,
        "alerts": alert_list,
        "sunspots": ssn,
        "stale": stale,
        "fetched": max((x.get("fetched") or 0) for x in (kp, plasma, mag, xray)) or None,
        "errors": {k: v.get("error") for k, v in
                   {"kp": kp, "plasma": plasma, "mag": mag, "xray": xray}.items() if v.get("error")},
    }


async def aurora(lat: float, lon: float) -> dict:
    ov = await fetch.safe("swpc:ovation", 600, lambda: fetch.get_json(f"{SWPC}/json/ovation_aurora_latest.json"),
                          "swpc:ovation")
    here = None
    nearby_max = None
    oval_edge = None
    if ov["data"]:
        coords = ov["data"].get("coordinates", [])
        lon360 = round(lon % 360)
        rlat = round(lat)
        grid = {(int(c[0]), int(c[1])): c[2] for c in coords}
        here = grid.get((lon360, rlat))
        # Aurora can be seen ~ several hundred km poleward on the horizon: look 0–8° north
        nearby_max = max((grid.get((lon360, la), 0) for la in range(rlat, min(rlat + 9, 90))), default=0)
        # southernmost latitude along this longitude with ≥10% probability
        lats = [la for (lo, la), v in grid.items() if lo == lon360 and la > 0 and v >= 10]
        oval_edge = min(lats) if lats else None
    aw = await aurorawatch()
    return {
        "ovation": {"probability_overhead": here, "probability_view_north": nearby_max,
                    "oval_edge_lat": oval_edge,
                    "observed": (ov["data"] or {}).get("Observation Time"),
                    "forecast": (ov["data"] or {}).get("Forecast Time"),
                    "stale": ov.get("stale"), "error": ov.get("error")},
        "aurorawatch": aw,
    }


async def aurorawatch() -> dict:
    base = "https://aurorawatch-api.lancs.ac.uk/0.2/status/"

    async def produce():
        status_xml, act_xml = await asyncio.gather(
            fetch.get_text(base + "current-status.xml"),
            fetch.get_text(base + "alerting-site-activity.xml"),
        )
        st = ET.fromstring(status_xml)
        node = st.find(".//site_status")
        status = node.get("status_id") if node is not None else None
        updated = st.findtext(".//updated/datetime")
        act = ET.fromstring(act_xml)
        thresholds = {t.get("status_id"): num(t.text) for t in act.findall(".//lower_threshold")}
        activity = [{"time": a.findtext("datetime"), "value": num(a.findtext("value"))}
                    for a in act.findall(".//activity")]
        return {"status": status, "updated": updated, "thresholds": thresholds, "activity": activity[-24:]}

    return await fetch.safe("aurorawatch", 180, produce, "aurorawatch")


async def donki() -> dict:
    ttl = 4 * 3600 if settings.nasa_key_is_demo else 1800
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=14)
    params = {"startDate": start.isoformat(), "endDate": end.isoformat(), "api_key": settings.nasa_api_key}

    async def produce():
        cme, flr, gst = await asyncio.gather(
            fetch.get_json("https://api.nasa.gov/DONKI/CME", params=params),
            fetch.get_json("https://api.nasa.gov/DONKI/FLR", params=params),
            fetch.get_json("https://api.nasa.gov/DONKI/GST", params=params),
        )
        cmes = []
        for c in (cme or [])[-20:]:
            an = next((a for a in (c.get("cmeAnalyses") or []) if a.get("isMostAccurate")), None) or \
                 ((c.get("cmeAnalyses") or [None])[-1])
            earth = False
            arrival = None
            if an:
                for e in (an.get("enlilList") or []):
                    if e.get("isEarthGB") or e.get("estimatedShockArrivalTime"):
                        earth = earth or bool(e.get("isEarthGB"))
                        arrival = arrival or e.get("estimatedShockArrivalTime")
            cmes.append({"id": c.get("activityID"), "start": c.get("startTime"), "note": (c.get("note") or "")[:400],
                         "speed": an.get("speed") if an else None, "half_angle": an.get("halfAngle") if an else None,
                         "type": an.get("type") if an else None, "earth_directed": earth, "arrival": arrival,
                         "link": c.get("link")})
        flares = [{"id": f.get("flrID"), "class": f.get("classType"), "begin": f.get("beginTime"),
                   "peak": f.get("peakTime"), "end": f.get("endTime"), "region": f.get("activeRegionNum"),
                   "location": f.get("sourceLocation"), "link": f.get("link")} for f in (flr or [])][-30:]
        storms = [{"id": g.get("gstID"), "start": g.get("startTime"),
                   "kp_max": max((num(k.get("kpIndex")) or 0 for k in (g.get("allKpIndex") or [])), default=None),
                   "link": g.get("link")} for g in (gst or [])]
        return {"cmes": list(reversed(cmes)), "flares": list(reversed(flares)), "storms": list(reversed(storms))}

    return await fetch.safe("donki", ttl, produce, "donki")


# ---------------------------------------------------------------- spaceflight & small bodies

def _img(v: Any) -> str | None:
    if isinstance(v, dict):
        return v.get("image_url") or v.get("thumbnail_url")
    return v if isinstance(v, str) else None


async def launches() -> dict:
    async def produce():
        last_exc = None
        for ver in ("2.3.0", "2.2.0"):
            try:
                data = await fetch.get_json(f"https://ll.thespacedevs.com/{ver}/launches/upcoming/",
                                            params={"limit": 30, "mode": "normal", "hide_recent_previous": "true"})
                break
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
        else:
            raise last_exc  # type: ignore[misc]
        out = []
        for L in data.get("results", []):
            mission = L.get("mission") or {}
            pad = L.get("pad") or {}
            rocket = (L.get("rocket") or {}).get("configuration") or {}
            vids = L.get("vid_urls") or L.get("vidURLs") or []
            out.append({
                "id": L.get("id"), "name": L.get("name"), "net": L.get("net"),
                "window_start": L.get("window_start"), "window_end": L.get("window_end"),
                "status": (L.get("status") or {}).get("abbrev"), "status_name": (L.get("status") or {}).get("name"),
                "provider": (L.get("launch_service_provider") or {}).get("name"),
                "rocket": rocket.get("full_name") or rocket.get("name"),
                "mission": mission.get("name"), "description": mission.get("description"),
                "orbit": (mission.get("orbit") or {}).get("name"), "mission_type": mission.get("type"),
                "pad": pad.get("name"), "location": (pad.get("location") or {}).get("name"),
                "country": (pad.get("location") or {}).get("country_code"),
                "image": _img(L.get("image")), "webcast": L.get("webcast_live"),
                "video": (vids[0] or {}).get("url") if vids else None,
                "probability": L.get("probability"),
            })
        return out

    return await fetch.safe("ll2:launches", 3600, produce, "ll2")


async def spaceflight_events() -> dict:
    async def produce():
        data = None
        for ver in ("2.3.0", "2.2.0"):
            try:
                data = await fetch.get_json(f"https://ll.thespacedevs.com/{ver}/events/upcoming/", params={"limit": 20})
                break
            except Exception:  # noqa: BLE001
                continue
        if data is None:
            raise RuntimeError("Launch Library events unavailable")
        return [{"id": e.get("id"), "name": e.get("name"), "date": e.get("date"),
                 "type": (e.get("type") or {}).get("name"), "description": e.get("description"),
                 "location": e.get("location"), "image": _img(e.get("image") or e.get("feature_image")),
                 "webcast": e.get("webcast_live")} for e in data.get("results", [])]

    return await fetch.safe("ll2:events", 3 * 3600, produce, "ll2")


async def close_approaches() -> dict:
    async def produce():
        d = await fetch.get_json("https://ssd-api.jpl.nasa.gov/cad.api", params={
            "date-min": "now", "date-max": "+60", "dist-max": "0.05", "sort": "date", "diameter": "true",
            "fullname": "true"})
        fields = d.get("fields", [])
        out = []
        for r in d.get("data", []):
            x = dict(zip(fields, r))
            h = num(x.get("h"))
            diam = num(x.get("diameter"))
            if diam is None and h is not None:  # estimate from H, albedo 0.14
                diam = 1329 / math.sqrt(0.14) * 10 ** (-h / 5)
            dist_au = num(x.get("dist"))
            out.append({"name": (x.get("fullname") or x.get("des") or "").strip(), "des": x.get("des"),
                        "time": x.get("cd"), "dist_au": dist_au,
                        "dist_ld": round(dist_au / 0.00256955529, 2) if dist_au else None,
                        "dist_km": round(dist_au * 149597870.7) if dist_au else None,
                        "v_rel": num(x.get("v_rel")), "h": h,
                        "diameter_m": round(diam * 1000) if diam else None,
                        "diameter_estimated": x.get("diameter") is None})
        return out

    return await fetch.safe("jpl:cad", 6 * 3600, produce, "jpl:cad")


async def fireballs() -> dict:
    async def produce():
        d = await fetch.get_json("https://ssd-api.jpl.nasa.gov/fireball.api", params={"limit": 20})
        fields = d.get("fields", [])
        out = []
        for r in d.get("data", []):
            x = dict(zip(fields, r))
            lat, lon = num(x.get("lat")), num(x.get("lon"))
            if lat is not None and x.get("lat-dir") == "S":
                lat = -lat
            if lon is not None and x.get("lon-dir") == "W":
                lon = -lon
            out.append({"time": x.get("date"), "energy_kt": num(x.get("impact-e")), "radiated_j": num(x.get("energy")),
                        "lat": lat, "lon": lon, "alt_km": num(x.get("alt")), "vel_kms": num(x.get("vel"))})
        return out

    return await fetch.safe("jpl:fireball", 12 * 3600, produce, "jpl:fireball")


async def people_in_space() -> dict:
    async def produce():
        try:
            d = await fetch.get_json(
                "https://corquaid.github.io/international-space-station-APIs/JSON/people-in-space.json")
            people = [{"name": p.get("name"), "craft": p.get("spacecraft") or p.get("iss") and "ISS",
                       "agency": p.get("agency"), "country": p.get("country"), "role": p.get("position"),
                       "launched": p.get("launched"), "image": p.get("image"), "flag": p.get("flag_code")}
                      for p in d.get("people", [])]
            return {"number": d.get("number", len(people)), "people": people, "source": "corquaid"}
        except Exception:  # noqa: BLE001
            d = await fetch.get_json("http://api.open-notify.org/astros.json")
            return {"number": d.get("number"), "people": [{"name": p["name"], "craft": p["craft"]}
                                                          for p in d.get("people", [])], "source": "open-notify"}

    return await fetch.safe("people", 6 * 3600, produce, "people")


# ---------------------------------------------------------------- imagery & reference

async def apod() -> dict:
    async def produce():
        d = await fetch.get_json("https://api.nasa.gov/planetary/apod",
                                 params={"api_key": settings.nasa_api_key, "thumbs": "true"})
        return {k: d.get(k) for k in ("date", "title", "explanation", "url", "hdurl", "media_type",
                                      "copyright", "thumbnail_url")}

    return await fetch.safe("apod", 6 * 3600, produce, "apod")


async def epic() -> dict:
    async def produce():
        d = await fetch.get_json("https://epic.gsfc.nasa.gov/api/natural")
        if not d:
            raise ValueError("no EPIC images")
        x = d[-1]
        dt = x["date"]  # "2026-12-10 12:34:56"
        y, m, dd = dt[:4], dt[5:7], dt[8:10]
        return {"date": dt, "caption": x.get("caption"),
                "url": f"https://epic.gsfc.nasa.gov/archive/natural/{y}/{m}/{dd}/jpg/{x['image']}.jpg",
                "centroid": x.get("centroid_coordinates")}

    return await fetch.safe("epic", 3 * 3600, produce, "epic")


async def wikipedia(title: str) -> dict:
    t = title.strip().replace(" ", "_")

    async def produce():
        d = await fetch.get_json(f"https://en.wikipedia.org/api/rest_v1/page/summary/{t}")
        return {"title": d.get("title"), "description": d.get("description"), "extract": d.get("extract"),
                "thumbnail": (d.get("thumbnail") or {}).get("source"),
                "image": (d.get("originalimage") or {}).get("source"),
                "url": ((d.get("content_urls") or {}).get("desktop") or {}).get("page")}

    return await fetch.safe(f"wiki:{t}", 7 * 86400, produce, "wikipedia")


async def moon_image(when: datetime) -> dict:
    stamp = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:00")

    async def produce():
        d = await fetch.get_json(f"https://svs.gsfc.nasa.gov/api/dialamoon/{stamp}")
        img = d.get("image") or {}
        return {"url": img.get("url"), "phase": d.get("phase"), "age": d.get("age"),
                "diameter": d.get("diameter"), "distance": d.get("distance"),
                "posangle": d.get("posangle"), "time": d.get("time")}

    return await fetch.safe(f"moon:{stamp}", 7 * 86400, produce, "dialamoon")


# ---------------------------------------------------------------- observing conditions

_om_calls: list[float] = []


async def conditions(lat: float, lon: float) -> dict:
    key = f"{lat:.2f},{lon:.2f}"

    async def om():
        now = time.time()
        while _om_calls and now - _om_calls[0] > 86400:
            _om_calls.pop(0)
        if len(_om_calls) >= settings.open_meteo_daily_budget:
            raise RuntimeError("Open-Meteo daily budget reached")
        _om_calls.append(now)
        d = await fetch.get_json("https://api.open-meteo.com/v1/forecast", params={
            "latitude": lat, "longitude": lon, "forecast_days": 3, "timezone": "UTC",
            "hourly": "cloud_cover,cloud_cover_low,cloud_cover_mid,cloud_cover_high,visibility,"
                      "temperature_2m,apparent_temperature,dew_point_2m,relative_humidity_2m,"
                      "wind_speed_10m,wind_gusts_10m,precipitation_probability"})
        h = d.get("hourly", {})
        times = h.get("time", [])
        return [{"time": t + "Z", **{k: h[k][i] for k in h if k != "time"}} for i, t in enumerate(times)]

    async def seven():
        try:
            d = await fetch.get_json("https://www.7timer.info/bin/astro.php", params={
                "lon": round(lon, 2), "lat": round(lat, 2), "ac": 0, "unit": "metric", "output": "json", "tzshift": 0})
        except Exception:  # noqa: BLE001
            d = await fetch.get_json("http://www.7timer.info/bin/astro.php", params={
                "lon": round(lon, 2), "lat": round(lat, 2), "ac": 0, "unit": "metric", "output": "json", "tzshift": 0})
        init = datetime.strptime(d["init"], "%Y%m%d%H").replace(tzinfo=timezone.utc)
        out = []
        for p in d.get("dataseries", []):
            t = init + timedelta(hours=p["timepoint"])
            out.append({"time": t.isoformat().replace("+00:00", "Z"), "cloud": p.get("cloudcover"),
                        "seeing": p.get("seeing"), "transparency": p.get("transparency"),
                        "lifted_index": p.get("lifted_index"), "rh": p.get("rh2m"),
                        "wind": (p.get("wind10m") or {}).get("speed"), "temp": p.get("temp2m"),
                        "precip": p.get("prec_type")})
        return out

    tasks = [fetch.safe(f"7timer:{key}", 3 * 3600, seven, "7timer")]
    if settings.open_meteo_enabled:
        tasks.append(fetch.safe(f"openmeteo:{key}", 3600, om, "openmeteo"))
    res = await asyncio.gather(*tasks)
    return {"astro": res[0], "hourly": res[1] if len(res) > 1 else fetch.unavailable("Open-Meteo disabled")}


# ---------------------------------------------------------------- image proxy

IMAGES = {
    "sdo-193": ("https://sdo.gsfc.nasa.gov/assets/img/latest/latest_1024_0193.jpg", "SDO AIA 193 Å – corona"),
    "sdo-171": ("https://sdo.gsfc.nasa.gov/assets/img/latest/latest_1024_0171.jpg", "SDO AIA 171 Å – coronal loops"),
    "sdo-304": ("https://sdo.gsfc.nasa.gov/assets/img/latest/latest_1024_0304.jpg", "SDO AIA 304 Å – chromosphere"),
    "sdo-hmi": ("https://sdo.gsfc.nasa.gov/assets/img/latest/latest_1024_HMIIC.jpg", "SDO HMI – visible light, sunspots"),
    "sdo-mag": ("https://sdo.gsfc.nasa.gov/assets/img/latest/latest_1024_HMIBC.jpg", "SDO HMI – magnetogram"),
    "lasco-c2": ("https://soho.nascom.nasa.gov/data/realtime/c2/1024/latest.jpg", "SOHO LASCO C2 – inner corona"),
    "lasco-c3": ("https://soho.nascom.nasa.gov/data/realtime/c3/1024/latest.jpg", "SOHO LASCO C3 – outer corona, CMEs"),
    "suvi-195": ("https://services.swpc.noaa.gov/images/animations/suvi/primary/195/latest.png", "GOES SUVI 195 Å"),
    "ovation-north": ("https://services.swpc.noaa.gov/images/animations/ovation/north/latest.jpg", "OVATION aurora forecast – north"),
    "aurora-tonight": ("https://services.swpc.noaa.gov/experimental/images/aurora_dashboard/tonights_static_viewline_forecast.png", "Tonight's aurora view line"),
}

IMG_DIR = settings.data_dir / "images"
_img_meta: dict[str, tuple[float, str]] = {}
_img_locks: dict[str, asyncio.Lock] = {}


async def image(key: str, url: str | None = None, ttl: float = 900) -> tuple[bytes, str] | None:
    if url is None:
        if key not in IMAGES:
            return None
        url = IMAGES[key][0]
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", key)[:80]
    path = IMG_DIR / safe
    lock = _img_locks.setdefault(key, asyncio.Lock())
    async with lock:
        meta = _img_meta.get(key)
        fresh = meta and time.time() - meta[0] < ttl
        if not meta and path.exists():
            ct_path = path.with_suffix(".ct")
            ct = ct_path.read_text() if ct_path.exists() else "image/jpeg"
            meta = (path.stat().st_mtime, ct)
            _img_meta[key] = meta
            fresh = time.time() - meta[0] < ttl
        if fresh and path.exists():
            return path.read_bytes(), meta[1]
        st = fetch.sources.get("images")
        try:
            data, ct = await fetch.get_bytes(url)
            if not ct.startswith("image/"):
                raise ValueError(f"unexpected content type {ct}")
            IMG_DIR.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            path.with_suffix(".ct").write_text(ct)
            _img_meta[key] = (time.time(), ct)
            if st:
                st.last_ok, st.last_error = time.time(), None
            return data, ct
        except Exception as exc:  # noqa: BLE001
            if st:
                st.last_error, st.last_error_at = f"{key}: {exc}"[:300], time.time()
            if path.exists():
                return path.read_bytes(), (meta[1] if meta else "image/jpeg")
            return None
