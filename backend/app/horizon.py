"""Local horizon: the real skyline from a digital elevation model, plus named landmarks.

Terrain: AWS Open Data "Terrain Tiles" (Mapzen/Tilezen terrarium PNGs, no key), zoom 11
(~40 m pixels at UK latitudes), cached on disk. 720 rays (every 0.5°) are marched out to
50 km; the apparent altitude of each sample allows for Earth's curvature and standard
terrestrial refraction (k = 0.13), and the highest one per ray is the skyline.

Landmarks: OpenStreetMap peaks, hills, castles, towers and lighthouses via the Overpass API,
kept only if they stand on or above the skyline from the observer.
"""
from __future__ import annotations

import asyncio
import io
import math
import re

import numpy as np

from . import fetch
from .config import settings

TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
OVERPASS = "https://overpass-api.de/api/interpreter"
OVERPASS_MIRRORS = (OVERPASS, "https://overpass.private.coffee/api/interpreter")
ZOOM = 11
RADIUS_M = 50_000
EARTH_R = 6_371_000.0
REFRACTION_K = 0.13
R_EFF = EARTH_R / (1 - REFRACTION_K)
EYE_HEIGHT = 1.7
AZ_STEP = 0.5

fetch.register("terrain", "AWS Terrain Tiles (Mapzen terrarium DEM)", "https://registry.opendata.aws/terrain-tiles/", "Horizon")
fetch.register("overpass", "OpenStreetMap Overpass API – landmarks", OVERPASS, "Horizon")

TILE_DIR = settings.data_dir / "terrain"


# ------------------------------------------------------------------ tiles

def _tile_xy(lat: float, lon: float, z: int) -> tuple[float, float]:
    """Global pixel coordinates (256 px tiles) in Web Mercator."""
    n = 2 ** z * 256
    x = (lon + 180.0) / 360.0 * n
    lr = math.radians(lat)
    y = (1 - math.log(math.tan(lr) + 1 / math.cos(lr)) / math.pi) / 2 * n
    return x, y


def _decode(png: bytes) -> np.ndarray:
    from PIL import Image

    im = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.float32)
    return im[:, :, 0] * 256 + im[:, :, 1] + im[:, :, 2] / 256 - 32768


async def _tile(z: int, x: int, y: int, sem: asyncio.Semaphore) -> np.ndarray:
    path = TILE_DIR / str(z) / str(x) / f"{y}.png"
    if path.exists():
        return _decode(path.read_bytes())
    async with sem:
        data, _ = await fetch.get_bytes(TILE_URL.format(z=z, x=x, y=y))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return _decode(data)


async def load_dem(lat: float, lon: float) -> dict:
    """Mosaic of DEM tiles covering the 50 km circle around the observer."""
    dlat = math.degrees(RADIUS_M / EARTH_R)
    dlon = dlat / max(0.05, math.cos(math.radians(lat)))
    x0, y1 = _tile_xy(lat - dlat, lon - dlon, ZOOM)
    x1, y0 = _tile_xy(lat + dlat, lon + dlon, ZOOM)
    tx0, tx1 = int(x0 // 256), int(x1 // 256)
    ty0, ty1 = int(y0 // 256), int(y1 // 256)
    sem = asyncio.Semaphore(8)
    jobs = {(tx, ty): _tile(ZOOM, tx, ty, sem) for tx in range(tx0, tx1 + 1) for ty in range(ty0, ty1 + 1)}
    tiles = dict(zip(jobs.keys(), await asyncio.gather(*jobs.values())))
    mosaic = np.zeros(((ty1 - ty0 + 1) * 256, (tx1 - tx0 + 1) * 256), dtype=np.float32)
    for (tx, ty), arr in tiles.items():
        mosaic[(ty - ty0) * 256:(ty - ty0 + 1) * 256, (tx - tx0) * 256:(tx - tx0 + 1) * 256] = arr
    return {"mosaic": mosaic, "ox": tx0 * 256, "oy": ty0 * 256, "zoom": ZOOM, "tiles": len(tiles)}


def _sample(dem: dict, lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
    """Bilinear DEM lookup for arrays of coordinates."""
    n = 2 ** dem["zoom"] * 256
    px = (lons + 180.0) / 360.0 * n - dem["ox"] - 0.5
    lr = np.radians(lats)
    py = (1 - np.log(np.tan(lr) + 1 / np.cos(lr)) / np.pi) / 2 * n - dem["oy"] - 0.5
    m = dem["mosaic"]
    h, w = m.shape
    px = np.clip(px, 0, w - 1.001)
    py = np.clip(py, 0, h - 1.001)
    x0 = np.floor(px).astype(np.int32)
    y0 = np.floor(py).astype(np.int32)
    fx = px - x0
    fy = py - y0
    a = m[y0, x0] * (1 - fx) + m[y0, x0 + 1] * fx
    b = m[y0 + 1, x0] * (1 - fx) + m[y0 + 1, x0 + 1] * fx
    return a * (1 - fy) + b * fy


def _destination(lat: float, lon: float, az: np.ndarray, d: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Great-circle destination points for every (azimuth, distance) pair."""
    p1, l1 = math.radians(lat), math.radians(lon)
    th = np.radians(az)[:, None]
    dr = (d / EARTH_R)[None, :]
    p2 = np.arcsin(np.sin(p1) * np.cos(dr) + np.cos(p1) * np.sin(dr) * np.cos(th))
    l2 = l1 + np.arctan2(np.sin(th) * np.sin(dr) * np.cos(p1), np.cos(dr) - np.sin(p1) * np.sin(p2))
    return np.degrees(p2), np.degrees(l2)


def apparent_alt(h_target: np.ndarray | float, h_obs: float, d: np.ndarray | float):
    """Apparent altitude (deg) of a point `d` metres away, with curvature and refraction."""
    return np.degrees(np.arctan2(np.asarray(h_target) - h_obs - np.asarray(d) ** 2 / (2 * R_EFF), d))


def distances() -> np.ndarray:
    near = np.arange(20, 2000, 20.0)  # 20 m steps for the first 2 km
    far = 2000 * 1.015 ** np.arange(1, 400)
    return np.concatenate([near, far[far <= RADIUS_M]])


def profile(dem: dict, lat: float, lon: float, elevation: float) -> dict:
    ground = float(_sample(dem, np.array([lat]), np.array([lon]))[0])
    h0 = max(elevation, ground) + EYE_HEIGHT
    az = np.arange(0, 360, AZ_STEP)
    d = distances()
    la, lo = _destination(lat, lon, az, d)
    h = _sample(dem, la, lo)
    ang = apparent_alt(h, h0, d[None, :])
    idx = np.argmax(ang, axis=1)
    alt = ang[np.arange(len(az)), idx]
    return {
        "az_step": AZ_STEP,
        "alt": [round(float(x), 3) for x in alt],
        "dist_m": [int(d[i]) for i in idx],
        "ground_m": round(ground, 1),
        "observer_m": round(h0, 1),
        "max_alt": round(float(alt.max()), 2),
    }


# ------------------------------------------------------------------ landmarks

def _num(v) -> float | None:
    if v is None:
        return None
    m = re.match(r"\s*(-?\d+(?:\.\d+)?)", str(v).replace(",", "."))
    return float(m.group(1)) if m else None


async def landmarks_raw(lat: float, lon: float) -> list[dict]:
    q = f"""[out:json][timeout:40];
(
  node["natural"="peak"]["name"](around:{RADIUS_M},{lat},{lon});
  node["natural"="hill"]["name"](around:20000,{lat},{lon});
  node["natural"="volcano"]["name"](around:{RADIUS_M},{lat},{lon});
  nwr["man_made"~"^(tower|lighthouse|communications_tower|mast)$"]["name"](around:20000,{lat},{lon});
  nwr["historic"="castle"]["name"](around:15000,{lat},{lon});
  nwr["tourism"="viewpoint"]["name"](around:10000,{lat},{lon});
);
out center tags;"""
    last: Exception | None = None
    for url in OVERPASS_MIRRORS:
        try:
            r = await fetch.client().post(url, data={"data": q}, timeout=60)
            r.raise_for_status()
            break
        except Exception as exc:  # noqa: BLE001 - the public servers are often busy
            last = exc
    else:
        raise last  # type: ignore[misc]
    out = []
    for e in r.json().get("elements", []):
        t = e.get("tags", {})
        la = e.get("lat") or (e.get("center") or {}).get("lat")
        lo = e.get("lon") or (e.get("center") or {}).get("lon")
        if la is None or lo is None:
            continue
        kind = ("peak" if t.get("natural") in ("peak", "hill", "volcano") else
                "castle" if t.get("historic") == "castle" else
                "viewpoint" if t.get("tourism") == "viewpoint" else
                t.get("man_made", "tower"))
        out.append({"name": t.get("name"), "kind": kind, "lat": la, "lon": lo,
                    "ele": _num(t.get("ele")), "height": _num(t.get("height"))})
    return out


def place_landmarks(raw: list[dict], dem: dict, prof: dict, lat: float, lon: float) -> list[dict]:
    if not raw:
        return []
    h0 = prof["observer_m"]
    alt_profile = np.array(prof["alt"])
    lats = np.array([x["lat"] for x in raw])
    lons = np.array([x["lon"] for x in raw])
    ground = _sample(dem, lats, lons)
    p1, l1 = math.radians(lat), math.radians(lon)
    p2, l2 = np.radians(lats), np.radians(lons)
    dl = l2 - l1
    az = (np.degrees(np.arctan2(np.sin(dl) * np.cos(p2),
                                np.cos(p1) * np.sin(p2) - np.sin(p1) * np.cos(p2) * np.cos(dl))) + 360) % 360
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    dist = 2 * EARTH_R * np.arcsin(np.sqrt(a))
    out = []
    for i, lm in enumerate(raw):
        if dist[i] < 150:
            continue
        base = float(ground[i])
        top = lm["ele"] if lm["kind"] == "peak" and lm["ele"] else base + (lm["height"] or (25 if lm["kind"] == "castle" else 10))
        alt = float(apparent_alt(top, h0, float(dist[i])))
        k = int(round(az[i] / AZ_STEP)) % len(alt_profile)
        skyline = float(alt_profile[k])
        # On or above the skyline (allowing for DEM smoothing), otherwise it is hidden by terrain
        if alt < skyline - 0.15:
            continue
        out.append({"name": lm["name"], "kind": lm["kind"], "az": round(float(az[i]), 2), "alt": round(alt, 3),
                    "dist_km": round(float(dist[i]) / 1000, 1), "ele": round(top), "on_skyline": alt >= skyline - 0.05})
    # Most prominent first: higher on the sky, then nearer
    out.sort(key=lambda x: (-x["alt"], x["dist_km"]))
    return out[:80]


# ------------------------------------------------------------------ entry point

async def horizon(lat: float, lon: float, elevation: float, compute) -> dict:
    """`compute(fn, *args)` runs CPU work off the event loop (the API's process pool)."""
    key = f"horizon:{lat:.3f},{lon:.3f},{elevation:.0f}"

    # A skyline saved while Overpass was down has no landmarks. Try again after an hour rather
    # than keeping the gap for the full 30 days.
    old = fetch.peek(key)
    missing = old is not None and not old.value.get("landmarks") and not old.value.get("landmarks_ok")
    ttl = 3600 if missing else 30 * 86400

    async def produce():
        dem = await load_dem(lat, lon)
        st = fetch.sources.get("terrain")
        if st:
            import time
            st.last_ok, st.last_error = time.time(), None
        prof = await compute(profile, dem, lat, lon, elevation)
        try:
            raw, _, _ = await fetch.cached(f"overpass:{lat:.3f},{lon:.3f}", 30 * 86400,
                                           lambda: landmarks_raw(lat, lon), "overpass")
            found = True
        except Exception:  # noqa: BLE001 - landmarks are optional
            raw, found = [], False
        lms = await compute(place_landmarks, raw, dem, prof, lat, lon)
        return {**prof, "landmarks": lms, "landmarks_ok": found, "radius_km": RADIUS_M / 1000, "dem_zoom": dem["zoom"],
                "tiles": dem["tiles"]}

    return await fetch.safe(key, ttl, produce, "terrain")
