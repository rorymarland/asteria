"""Asteria API and web server."""
from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ProcessPoolExecutor
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone

import mimetypes

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse

from . import alerts, astro, comets, events, feeds, fetch, horizon, locations, observing, satellites, score
from .config import settings

__version__ = "0.2.0"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("asteria")

H = settings  # shorthand

# Year-long event searches and satellite passes are CPU-bound. Running them in a separate
# process keeps the API responsive while they compute (a thread would hold the GIL).
_pool: ProcessPoolExecutor | None = None


async def in_process(fn, *args):
    global _pool
    if _pool is None:
        _pool = ProcessPoolExecutor(max_workers=1)
    return await asyncio.get_running_loop().run_in_executor(_pool, fn, *args)


def loc_args(lat: float | None, lon: float | None, elev: float | None) -> tuple[float, float, float]:
    return (H.home_lat if lat is None else lat, H.home_lon if lon is None else lon,
            H.home_elevation if elev is None else elev)


def loc_key(lat: float, lon: float) -> str:
    return f"{lat:.2f},{lon:.2f}"


# ------------------------------------------------------------------ background refresh

async def warm_loop() -> None:
    """Keep the live feeds warm so pages load instantly and data is continually updated."""
    tick = 0
    await asyncio.sleep(5)
    while True:
        try:
            jobs = [feeds.space_weather(), feeds.aurora(H.home_lat, H.home_lon)]
            if tick % 6 == 0:  # every 30 minutes
                jobs += [feeds.conditions(H.home_lat, H.home_lon), feeds.launches(), feeds.donki()]
            if tick % 288 == 0:  # daily
                fetch.prune()
            if tick % 36 == 0:  # every 3 hours
                jobs += [feeds.people_in_space(), feeds.close_approaches(), feeds.fireballs(), feeds.apod(),
                         feeds.epic(), feeds.spaceflight_events(), comets.elements()]
                jobs += [satellites.tle_group(g) for g in H.satellite_groups]
            await asyncio.gather(*jobs, return_exceptions=True)
            if tick % 12 == 0:  # cached for 30 days; the hourly look only retries missing landmarks
                await horizon_api(None, None, None)
            if tick % 6 == 0:
                await passes(None, None, None, None, "stations,visual", False)
                await events_api(None, None, None, 365)
            for k in ("sdo-193", "sdo-hmi", "lasco-c3", "ovation-north"):
                await feeds.image(k)
        except Exception as exc:  # noqa: BLE001
            log.warning("warm loop error: %s", exc)
        tick += 1
        await asyncio.sleep(300)


def place_by_id(pid: str) -> dict:
    return next((p for p in locations.all_locations() if p["id"] == pid), locations.home())


async def _alert_passes(place: dict) -> list[dict]:
    r = await passes(place["lat"], place["lon"], place.get("elevation", 0), 2, "stations,visual", False)
    return r.get("passes", [])


async def _alert_events(place: dict) -> list[dict]:
    r = await events_api(place["lat"], place["lon"], place.get("elevation", 0), 3)
    return r["events"]


async def alert_loop() -> None:
    await asyncio.sleep(30)
    while True:
        try:
            await alerts.check(
                place_by_id,
                lambda p: nightly_scores(p["lat"], p["lon"], p.get("elevation", 0), p.get("bortle")),
                _alert_passes,
                lambda p: feeds.aurora(p["lat"], p["lon"]),
                feeds.donki,
                _alert_events,
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("alert loop error: %s", exc)
        await asyncio.sleep(120)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    task = asyncio.create_task(warm_loop())
    alert_task = asyncio.create_task(alert_loop())
    yield
    task.cancel()
    alert_task.cancel()
    await fetch.close()
    if _pool is not None:
        _pool.shutdown(cancel_futures=True)


app = FastAPI(title="Asteria", version=__version__, lifespan=lifespan)
# Compress API JSON; static files are pre-compressed at build time and served below
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)


# ------------------------------------------------------------------ meta

@app.get("/api/health")
async def health():
    return {"ok": True, "version": __version__}


@app.get("/api/config")
async def config():
    return {
        "version": __version__,
        "home": locations.home(),
        "timezone": H.timezone,
        "nasa_key": not H.nasa_key_is_demo,
        "open_meteo": H.open_meteo_enabled,
        "satellite_groups": [{"id": g, "label": satellites.GROUPS.get(g, g)} for g in H.satellite_groups],
        "all_satellite_groups": satellites.GROUPS,
    }


@app.get("/api/sources")
async def sources():
    now = time.time()
    out = []
    for s in fetch.sources.values():
        if s.last_ok and (not s.last_error_at or s.last_ok >= s.last_error_at):
            state = "ok"
        elif s.last_error and s.last_ok:
            state = "stale"
        elif s.last_error:
            state = "error"
        else:
            state = "idle"
        out.append({"key": s.key, "name": s.name, "url": s.url, "category": s.category, "state": state,
                    "last_ok": s.last_ok, "age_s": round(now - s.last_ok) if s.last_ok else None,
                    "error": s.last_error, "requests": s.requests})
    out.sort(key=lambda x: (x["category"], x["name"]))
    return {"sources": out, "computed": [
        {"name": "Astronomy Engine", "url": "https://github.com/cosinekitty/astronomy",
         "detail": "Sun, Moon and planet positions, rise/set, eclipses, phases, apsides, elongations"},
        {"name": "Skyfield + JPL DE421", "url": "https://rhodesmill.org/skyfield/",
         "detail": "SGP4 satellite propagation, pass prediction, sunlit checks"},
        {"name": "d3-celestial catalogues", "url": "https://github.com/ofrohn/d3-celestial",
         "detail": "41,000 stars (Hipparcos to mag 8), constellations, Messier/NGC objects, Milky Way"},
        {"name": "IMO meteor shower list", "url": "https://www.imo.net/resources/calendar/",
         "detail": "Shower radiants, rates and peak solar longitudes"},
    ]}


# ------------------------------------------------------------------ locations

@app.get("/api/locations")
async def list_locations():
    return locations.all_locations()


@app.post("/api/locations")
async def save_location(loc: locations.Location):
    return locations.upsert(loc)


@app.delete("/api/locations/{loc_id}")
async def delete_location(loc_id: str):
    if loc_id == "home":
        raise HTTPException(400, "Home is set in the .env file")
    if not locations.delete(loc_id):
        raise HTTPException(404, "Not found")
    return {"ok": True}


# ------------------------------------------------------------------ astronomy

@app.get("/api/ephemeris")
async def ephemeris(lat: float | None = None, lon: float | None = None, elev: float | None = None,
                    t: datetime | None = None):
    la, lo, el = loc_args(lat, lon, elev)
    when = t or datetime.now(timezone.utc)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    res = await asyncio.to_thread(astro.ephemeris, la, lo, el, when)
    res["showers"] = events.active_showers(when)
    return res


_tonight_cache: dict[str, tuple[float, dict]] = {}


@app.get("/api/tonight")
async def tonight(lat: float | None = None, lon: float | None = None, elev: float | None = None,
                  day: date | None = Query(default=None, alias="date"), tz: str | None = None):
    la, lo, el = loc_args(lat, lon, elev)
    zone = tz or H.timezone
    key = f"{loc_key(la, lo)}:{day}:{zone}"
    hit = _tonight_cache.get(key)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    res = await asyncio.to_thread(astro.tonight, la, lo, el, day, zone, local_horizon(la, lo, el))
    _tonight_cache[key] = (time.time(), res)
    if len(_tonight_cache) > 64:
        _tonight_cache.pop(next(iter(_tonight_cache)))
    return res


@app.get("/api/events")
async def events_api(lat: float | None = None, lon: float | None = None, elev: float | None = None,
                     days: int = Query(default=365, ge=1, le=730)):
    la, lo, el = loc_args(lat, lon, elev)
    today = datetime.now(timezone.utc).date().isoformat()

    async def produce():
        start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        return await in_process(events.find_events, la, lo, el, start, days)

    v, f, s = await fetch.cached(f"events:{loc_key(la, lo)}:{today}:{days}", 12 * 3600, produce)
    return {"events": v, "computed": f}


@app.get("/api/score")
async def score_api(lat: float | None = None, lon: float | None = None, elev: float | None = None,
                    bortle: int | None = None):
    la, lo, el = loc_args(lat, lon, elev)
    return await nightly_scores(la, lo, el, bortle)


async def nightly_scores(la: float, lo: float, el: float, bortle: int | None) -> dict:
    cond, aur, sw = await asyncio.gather(feeds.conditions(la, lo), feeds.aurora(la, lo), feeds.space_weather())
    nights = await asyncio.to_thread(
        score.nightly, la, lo, el, bortle, H.timezone,
        cond["hourly"].get("data"), cond["models"].get("data"), cond["astro"].get("data"),
        ((aur.get("aurorawatch") or {}).get("data") or {}).get("status"), sw["kp"]["forecast"])
    return {"nights": nights, "models": (cond["models"].get("data") or {}).get("models"),
            "models_error": cond["models"].get("error")}


@app.get("/api/alerts")
async def alerts_get():
    entries = alerts.read_log()
    return {"rules": alerts.load_rules(), "channels": alerts.channels_configured(),
            "public_url": bool(alerts.PUBLIC_URL), "log": list(reversed(entries[-40:]))}


@app.put("/api/alerts")
async def alerts_put(rules: dict):
    return {"rules": alerts.save_rules(rules)}


@app.post("/api/alerts/test")
async def alerts_test():
    if not any(alerts.channels_configured().values()):
        raise HTTPException(400, "No alert channel configured. Set NTFY_URL or SMTP2GO_API_KEY in .env")
    return await alerts.send(f"test:{time.time()}", "test", "Asteria test alert",
                             "If you can read this, alerts are working.", tags="white_check_mark", path="/settings")


# ------------------------------------------------------------------ observing list, log, obstructions

@app.get("/api/observing")
async def observing_get():
    return observing.get()


@app.post("/api/observing/list")
async def observing_add(item: observing.ListItem):
    return observing.add_item(item)


@app.delete("/api/observing/list/{item_id}")
async def observing_remove(item_id: str):
    return observing.remove_item(item_id)


@app.post("/api/observing/log")
async def observing_log(entry: observing.LogEntry):
    return observing.add_log(entry)


@app.delete("/api/observing/log/{entry_id}")
async def observing_unlog(entry_id: str):
    return observing.remove_log(entry_id)


@app.get("/api/obstructions")
async def obstructions_get(lat: float | None = None, lon: float | None = None):
    la, lo, _ = loc_args(lat, lon, None)
    return {"alt": observing.get_obstructions(la, lo), "az_step": 0.5}


@app.put("/api/obstructions")
async def obstructions_put(body: dict, lat: float | None = None, lon: float | None = None):
    la, lo, _ = loc_args(lat, lon, None)
    try:
        alt = observing.set_obstructions(la, lo, body.get("alt"))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    _tonight_cache.clear()
    _comet_cache.clear()
    return {"alt": alt, "az_step": 0.5}


def local_horizon(lat: float, lon: float, elev: float) -> list[float] | None:
    """Terrain skyline (if already computed) combined with the user's obstructions."""
    terrain = fetch.peek(f"horizon:{round(lat, 4):.3f},{round(lon, 4):.3f},{elev:.0f}")
    t = (terrain.value or {}).get("alt") if terrain else None
    o = observing.get_obstructions(lat, lon)
    if not t and not o:
        return None
    t = t or [0.0] * observing.STEPS
    o = o or [0.0] * observing.STEPS
    return [max(a, b) for a, b in zip(t, o)]


@app.get("/api/showers")
async def showers():
    return {"showers": events.SHOWERS, "active": events.active_showers(datetime.now(timezone.utc))}


# ------------------------------------------------------------------ local horizon

@app.get("/api/horizon")
async def horizon_api(lat: float | None = None, lon: float | None = None, elev: float | None = None):
    la, lo, el = loc_args(lat, lon, elev)
    # NumPy releases the GIL for the heavy array work, so a thread is enough here
    return await horizon.horizon(round(la, 4), round(lo, 4), el, asyncio.to_thread)


# ------------------------------------------------------------------ satellites

@app.get("/api/satellites/tle")
async def tle(groups: str = "stations,visual"):
    out, meta = [], {}
    seen: set[int] = set()
    for g in [x.strip() for x in groups.split(",") if x.strip()][:8]:
        r = await satellites.tle_group(g)
        meta[g] = {"fetched": r.get("fetched"), "stale": r.get("stale"), "error": r.get("error"),
                   "count": len(r["data"] or [])}
        for s in r["data"] or []:
            if s["norad"] not in seen:
                seen.add(s["norad"])
                out.append(satellites.wire(s))
    return {"satellites": out, "groups": meta}


@app.get("/api/satellites/passes")
async def passes(lat: float | None = None, lon: float | None = None, elev: float | None = None,
                 days: int | None = None, groups: str = "stations,visual", all: bool = False):  # noqa: A002
    la, lo, el = loc_args(lat, lon, elev)
    d = min(days or H.pass_days, 10)
    sats, seen = [], set()
    for g in groups.split(","):
        r = await satellites.tle_group(g.strip())
        for s in r["data"] or []:
            if s["norad"] not in seen:
                seen.add(s["norad"])
                sats.append(s)
    if not sats:
        return {"passes": [], "error": "No satellite element sets available yet", "computed": None}

    async def produce():
        return await in_process(satellites.compute_passes, sats, la, lo, el, d, H.pass_min_altitude, not all)

    key = f"passes2:{loc_key(la, lo)}:{groups}:{d}:{all}"
    v, f, s = await fetch.cached(key, 1800, produce, persist=True)
    now = datetime.now(timezone.utc).isoformat()
    return {"passes": [p for p in v if p.get("set", {}).get("time", "9") >= now[:19]], "computed": f}


@app.get("/api/satellites/track/{norad}")
async def track(norad: int, groups: str = "stations,visual"):
    for g in groups.split(","):
        r = await satellites.tle_group(g.strip())
        for s in r["data"] or []:
            if s["norad"] == norad:
                return {"name": s["name"], "track": await asyncio.to_thread(satellites.ground_track, s)}
    raise HTTPException(404, "Satellite not found in loaded groups")


# ------------------------------------------------------------------ feeds

@app.get("/api/spaceweather")
async def spaceweather():
    return await feeds.space_weather()


@app.get("/api/aurora")
async def aurora(lat: float | None = None, lon: float | None = None):
    la, lo, _ = loc_args(lat, lon, None)
    return await feeds.aurora(la, lo)


@app.get("/api/donki")
async def donki():
    return await feeds.donki()


@app.get("/api/launches")
async def launches():
    l, e = await asyncio.gather(feeds.launches(), feeds.spaceflight_events())
    return {"launches": l, "events": e}


@app.get("/api/neo")
async def neo():
    c, f = await asyncio.gather(feeds.close_approaches(), feeds.fireballs())
    return {"close_approaches": c, "fireballs": f}


_comet_cache: dict[str, tuple[float, list]] = {}


@app.get("/api/comets")
async def comets_api(lat: float | None = None, lon: float | None = None, elev: float | None = None):
    la, lo, el = loc_args(lat, lon, elev)
    els = await comets.elements()
    if not els["data"]:
        return {"comets": [], "error": els.get("error"), "fetched": None}
    key = f"{loc_key(la, lo)}:{els['fetched']}"
    hit = _comet_cache.get(key)
    if not hit or time.time() - hit[0] > 1800:
        rows = await in_process(comets.visible, els["data"], la, lo, el, local_horizon(la, lo, el))
        if len(_comet_cache) > 16:
            _comet_cache.clear()
        hit = _comet_cache[key] = (time.time(), rows)
    return {"comets": hit[1], "fetched": els["fetched"], "stale": els["stale"]}


@app.get("/api/people")
async def people():
    return await feeds.people_in_space()


@app.get("/api/apod")
async def apod():
    return await feeds.apod()


@app.get("/api/epic")
async def epic():
    return await feeds.epic()


@app.get("/api/conditions")
async def conditions(lat: float | None = None, lon: float | None = None):
    la, lo, _ = loc_args(lat, lon, None)
    return await feeds.conditions(la, lo)


@app.get("/api/wiki")
async def wiki(title: str):
    return await feeds.wikipedia(title)


@app.get("/api/moon")
async def moon(t: datetime | None = None):
    return await feeds.moon_image(t or datetime.now(timezone.utc))


@app.get("/api/images")
async def image_list():
    return [{"key": k, "label": v[1]} for k, v in feeds.IMAGES.items()]


@app.get("/api/img/{key}")
async def img(key: str):
    res = await feeds.image(key)
    if not res:
        raise HTTPException(404, "Image unavailable")
    data, ct = res
    return Response(content=data, media_type=ct, headers={"Cache-Control": "public, max-age=300", "Content-Encoding": "identity"})


ALLOWED_REMOTE = ("https://apod.nasa.gov/", "https://epic.gsfc.nasa.gov/", "https://svs.gsfc.nasa.gov/",
                  "https://upload.wikimedia.org/", "https://thumb.wikimedia.org/", "https://thespacedevs-prod.nyc3.digitaloceanspaces.com/",
                  "https://corquaid.github.io/", "https://img.youtube.com/")


@app.get("/api/proxy")
async def proxy(url: str):
    """Cache remote images from a fixed allow-list so the browser only talks to Asteria."""
    if not url.startswith(ALLOWED_REMOTE):
        raise HTTPException(400, "Host not allowed")
    res = await feeds.image(f"remote:{url}", url, ttl=7 * 86400)
    if not res:
        raise HTTPException(404, "Image unavailable")
    data, ct = res
    return Response(content=data, media_type=ct, headers={"Cache-Control": "public, max-age=86400", "Content-Encoding": "identity"})


# ------------------------------------------------------------------ static SPA

static_root = settings.static_dir.resolve()
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")


def cache_policy(path: str) -> str:
    if path.startswith("_app/immutable/"):
        return "public, max-age=31536000, immutable"
    if path.startswith("data/"):
        return "public, max-age=86400, stale-while-revalidate=604800"
    if path in ("", "index.html", "service-worker.js", "manifest.webmanifest") or path.endswith(".html"):
        return "no-cache"
    return "public, max-age=3600"


def static_file(request: Request, path: str) -> Response | None:
    f = (static_root / path).resolve() if path else static_root / "index.html"
    if static_root not in f.parents and f != static_root / "index.html":
        return None
    if not f.is_file():
        return None
    media = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
    accept = request.headers.get("accept-encoding", "")
    served, encoding = f, None
    for enc, ext in (("br", ".br"), ("gzip", ".gz")):
        alt = f.with_name(f.name + ext)
        if enc in accept and alt.is_file():
            served, encoding = alt, enc
            break
    st = served.stat()
    etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
    headers = {"Cache-Control": cache_policy(path), "ETag": etag, "Vary": "Accept-Encoding"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    if encoding:
        headers["Content-Encoding"] = encoding
    return FileResponse(served, media_type=media, headers=headers)


if static_root.exists():

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(request: Request, path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        res = static_file(request, path)
        if res is not None:
            return res
        if path.startswith(("_app/", "data/")) or "." in path.rsplit("/", 1)[-1]:
            return JSONResponse({"detail": "Not found"}, status_code=404)
        # client-side route: serve the app shell
        return static_file(request, "index.html") or JSONResponse({"detail": "Frontend not built"}, status_code=500)
