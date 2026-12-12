"""Sanity checks against well-known astronomical values (no network needed)."""
import os
from datetime import date, datetime, timezone
from pathlib import Path

os.environ.setdefault("DATA_DIR", "/tmp/asteria-test")
os.environ.setdefault("STATIC_DIR", str(Path(__file__).resolve().parents[2] / "frontend" / "static"))

from app import astro, events, feeds, satellites  # noqa: E402

EDI = (55.9533, -3.1883, 50)


def minutes(a: str, b: str) -> float:
    pa = datetime.fromisoformat(a.replace("Z", "+00:00"))
    pb = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return abs((pa - pb).total_seconds()) / 60


def test_edinburgh_sunset_december():
    n = astro.tonight(*EDI, date(2026, 12, 11), "Europe/London")
    # Published almanac: sunset ~15:38, sunrise ~08:35 GMT in mid-December
    assert minutes(n["sunset"], "2026-12-11T15:38:00Z") < 4
    assert minutes(n["sunrise"], "2026-12-12T08:35:00Z") < 4
    assert n["windows"]["astronomical"], "December nights in Edinburgh have full darkness"


def test_no_astronomical_darkness_midsummer():
    n = astro.tonight(*EDI, date(2027, 6, 21), "Europe/London")
    assert n["twilight"]["astronomical"]["dusk"] is None
    assert n["dark_hours"] == 0


def test_known_events_2027():
    ev = events.find_events(*EDI, datetime(2026, 12, 11, tzinfo=timezone.utc), 365)
    titles = {(e["title"], e["time"][:10]) for e in ev}
    assert ("Jupiter at opposition", "2027-02-11") in titles or ("Jupiter at opposition", "2027-02-10") in titles
    assert ("Mars at opposition", "2027-02-19") in titles
    gem = [e for e in ev if e["title"] == "Geminids peak"]
    assert gem and gem[0]["time"].startswith("2026-12-14")
    solar = [e for e in ev if e["type"] == "eclipse" and "solar" in e["title"] and e["time"].startswith("2027-08-02")]
    assert solar and solar[0]["visible"], "2 Aug 2027 eclipse is partial from Scotland"


def test_swpc_rows_both_shapes():
    a = feeds.rows([["time_tag", "Kp"], ["2026-12-11 00:00:00.000", "2.33"]])
    b = feeds.rows([{"time_tag": "2026-12-11 00:00:00.000", "Kp": 2.33}])
    assert feeds.num(a[0]["Kp"]) == feeds.num(b[0]["Kp"]) == 2.33
    assert feeds.iso_tag("2026-12-11 00:00:00.000") == "2026-12-11T00:00:00Z"


def test_flare_class():
    assert feeds.flare_class(2.5e-5) == "M2.5"
    assert feeds.flare_class(1.2e-4) == "X1.2"
    assert feeds.flare_class(3e-7) == "B3.0"


def test_tle_parse_and_passes():
    text = """ISS (ZARYA)
1 25544U 98067A   26345.25000000  .00016717  00000-0  10270-3 0  9005
2 25544  51.6416 247.4627 0006703 130.5360 325.0288 15.72125391563537
"""
    sats = satellites.parse_tle(text, "stations")
    assert sats and sats[0]["norad"] == 25544
    # epoch-shift the set to now so the staleness guard does not skip it
    now = datetime.now(timezone.utc)
    doy = now.timetuple().tm_yday + now.hour / 24
    l1 = sats[0]["l1"][:18] + f"{now.year % 100:02d}{doy:012.8f}" + sats[0]["l1"][32:]
    sats[0]["l1"] = l1
    p = satellites.compute_passes(sats, *EDI, 3, 10, visible_only=False)
    assert p, "ISS passes over Edinburgh several times a day"
    import json
    json.dumps(p)  # the API serialises this; NumPy types would fail here
    assert all(x["max"]["alt"] >= 10 for x in p)


def test_redact_keys():
    from app import fetch
    msg = fetch.redact("error for url 'https://api.nasa.gov/DONKI/FLR?startDate=1&api_key=SECRET123&x=1'")
    assert "SECRET123" not in msg and "api_key=REDACTED" in msg


def test_alert_headline_continued():
    import re
    line = "CONTINUED ALERT: Electron 2MeV Integral Flux exceeded 1000pfu"
    assert re.match(r"^(CONTINUED |EXTENDED |CANCEL )?(ALERT|WARNING|WATCH|SUMMARY)\b", line)


def test_rtsw_active_spacecraft_and_order(monkeypatch):
    import asyncio
    rows = [
        {"time_tag": "2026-12-11T17:39:00", "active": True, "source": "SOLAR1", "proton_speed": 445.4, "proton_density": 1.81, "proton_temperature": 150229},
        {"time_tag": "2026-12-11T17:38:11", "active": False, "source": "IMAP", "proton_speed": 422.8, "proton_density": 3.91, "proton_temperature": 86036},
        {"time_tag": "2026-12-11T17:30:00", "active": True, "source": "SOLAR1", "proton_speed": 440.0, "proton_density": 2.0, "proton_temperature": 140000},
    ]

    async def fake(url, params=None, headers=None):
        return rows

    monkeypatch.setattr(feeds.fetch, "get_json", fake)
    out = asyncio.run(feeds._rtsw("/x", {"proton_speed": "speed", "proton_density": "density"}))
    assert [o["speed"] for o in out] == [440.0, 445.4], "oldest first, inactive spacecraft dropped"


def test_apod_site_parser(monkeypatch):
    import asyncio
    html = """<center><h1> Astronomy Picture of the Day </h1><p>2026 December 11<br>
<a href="image/2612/Nebula_big.jpg"><IMG SRC="image/2612/Nebula_1024.jpg" alt="x"></a></center>
<center><b> A Nebula in Winter </b> <br><b> Image Credit: </b> Someone</center>
<p> <b> Explanation: </b> Gas and <a href="x">dust</a> glow.<p> <center>"""

    async def fake(url, params=None):
        return html

    monkeypatch.setattr(feeds.fetch, "get_text", fake)
    a = asyncio.run(feeds._apod_from_site())
    assert a["title"] == "A Nebula in Winter" and a["date"] == "2026-12-11"
    assert a["url"].endswith("Nebula_1024.jpg") and a["hdurl"].endswith("Nebula_big.jpg")
    assert a["explanation"] == "Gas and dust glow."


def test_horizon_profile_synthetic_hill():
    """A 300 m hill 5 km due east should rise ~3.4° on the eastern skyline, flat elsewhere."""
    import math
    import numpy as np
    from app import horizon as hz

    lat, lon = 55.95, -3.19
    z = hz.ZOOM
    cx, cy = hz._tile_xy(lat, lon, z)
    ox, oy = int(cx // 256 - 10) * 256, int(cy // 256 - 10) * 256
    size = 21 * 256
    n = 2 ** z * 256
    xs = (np.arange(size) + ox + 0.5)
    ys = (np.arange(size) + oy + 0.5)
    lons = xs / n * 360 - 180
    lats = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * ys / n))))
    LA, LO = np.meshgrid(lats, lons, indexing="ij")
    hill_lon = lon + math.degrees(5000 / (hz.EARTH_R * math.cos(math.radians(lat))))
    dx = (LO - hill_lon) * 111320 * math.cos(math.radians(lat))
    dy = (LA - lat) * 111320
    mosaic = (300 * np.exp(-(dx ** 2 + dy ** 2) / (2 * 400 ** 2))).astype(np.float32)
    dem = {"mosaic": mosaic, "ox": ox, "oy": oy, "zoom": z, "tiles": 0}

    p = hz.profile(dem, lat, lon, 0)
    east = p["alt"][int(90 / hz.AZ_STEP)]
    west = p["alt"][int(270 / hz.AZ_STEP)]
    expected = math.degrees(math.atan((300 - hz.EYE_HEIGHT - 5000 ** 2 / (2 * hz.R_EFF)) / 5000))
    assert abs(east - expected) < 0.25, (east, expected)
    assert west < 0.05
    assert 4500 < p["dist_m"][int(90 / hz.AZ_STEP)] < 5500

    raw = [{"name": "Test Hill", "kind": "peak", "lat": lat, "lon": hill_lon, "ele": 300, "height": None},
           {"name": "Hidden Mast", "kind": "mast", "lat": lat, "lon": lon + math.degrees(12000 / (hz.EARTH_R * math.cos(math.radians(lat)))), "ele": None, "height": 20}]
    lms = hz.place_landmarks(raw, dem, p, lat, lon)
    names = [x["name"] for x in lms]
    assert "Test Hill" in names and "Hidden Mast" not in names
    assert abs(lms[0]["az"] - 90) < 0.5


def test_score_clear_dark_night_beats_cloudy():
    from datetime import datetime, timedelta, timezone
    from app import score

    start = datetime(2026, 12, 14, 18, tzinfo=timezone.utc)
    hours = [(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(14)]
    def models(clouds):
        return {"models": ["A", "B"], "hours": [
            {"time": t + "Z", "models": {"A": c, "B": c + 10}, "mean": c + 5, "min": c, "max": c + 10, "spread": 10,
             "low_mean": c} for t, c in zip(hours, clouds)]}
    clear = score.nightly(55.95, -3.19, 50, 4, "Europe/London", None, models([0] * 14), None)
    cloudy = score.nightly(55.95, -3.19, 50, 4, "Europe/London", None, models([90] * 14), None)
    assert clear and cloudy
    assert clear[0]["score"] >= 75 and clear[0]["confidence"] == "high"
    assert cloudy[0]["score"] < 20
    # a clear gap shows up as the best window
    gap = [90] * 5 + [0, 0, 0] + [90] * 6
    g = score.nightly(55.95, -3.19, 50, 4, "Europe/London", None, models(gap), None)[0]
    assert g["best_window"]["start"].startswith("2026-12-14T23")


def test_alert_rules_merge_and_quiet(tmp_path, monkeypatch):
    from datetime import datetime
    from app import alerts
    monkeypatch.setattr(alerts, "RULES_PATH", tmp_path / "alerts.json")
    r = alerts.save_rules({"score": {"threshold": 80}, "bogus": 1})
    assert r["score"]["threshold"] == 80 and r["score"]["enabled"] is True and "bogus" not in r
    q = {"quiet": {"enabled": True, "from": "23:00", "to": "06:00"}}
    assert alerts._quiet(datetime(2026, 1, 1, 2, 0), q) and not alerts._quiet(datetime(2026, 1, 1, 12, 0), q)


def test_alert_check_sends_once(tmp_path, monkeypatch):
    """Score, ISS, aurora and CME rules fire once each and are not repeated."""
    import asyncio
    from datetime import datetime, timedelta, timezone
    from app import alerts

    monkeypatch.setattr(alerts, "RULES_PATH", tmp_path / "rules.json")
    monkeypatch.setattr(alerts, "LOG_PATH", tmp_path / "log.json")
    monkeypatch.setattr(alerts, "NTFY_URL", "http://ntfy.test/topic")
    sent = []

    async def fake_ntfy(title, body, tags, priority, path):
        sent.append(title)

    monkeypatch.setattr(alerts, "_ntfy", fake_ntfy)
    now = datetime.now(timezone.utc)
    today = (now.astimezone(alerts.ZoneInfo(alerts.settings.timezone)) - timedelta(hours=12)).date().isoformat()
    alerts.save_rules({"score": {"send_after": "00:00"}, "events": {"enabled": False}})
    monkeypatch.setattr(alerts, "_after", lambda local, hhmm: True)

    place = {"id": "home", "name": "Edinburgh", "lat": 55.95, "lon": -3.19, "elevation": 50}

    async def scores(p):
        return {"nights": [{"date": today, "score": 82, "label": "Excellent", "confidence": "high",
                            "summary": "Clear.", "best_window": {"start": now.isoformat(), "end": (now + timedelta(hours=3)).isoformat()}}]}

    async def passes(p):
        rise = (now + timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
        return [{"name": "ISS (ZARYA)", "norad": 25544, "group": "stations", "visible": True, "mag": -3.2,
                 "rise": {"time": rise, "az": 250, "alt": 10}, "max": {"time": rise, "az": 180, "alt": 60}}]

    async def aurora(p):
        return {"aurorawatch": {"data": {"status": "amber"}}, "ovation": {"probability_view_north": 30}}

    async def donki():
        return {"data": {"cmes": [{"id": "CME-1", "arrival": (now + timedelta(days=1)).isoformat(), "speed": 800}]}}

    async def events(p):
        return []

    args = (lambda pid: place, scores, passes, aurora, donki, events)
    first = asyncio.run(alerts.check(*args))
    titles = " | ".join(e["title"] for e in first)
    assert len(first) == 4, titles
    assert "Excellent night" in titles and "ISS pass" in titles and "Aurora alert" in titles and "CME" in titles
    again = asyncio.run(alerts.check(*args))
    assert again == [], "nothing repeats"


def test_smtp2go_email(monkeypatch):
    """Email goes to SMTP2GO's API with the key in a header, never in the body."""
    import asyncio
    from app import alerts

    captured = {}

    class Resp:
        status_code = 200

        def json(self):
            return {"data": {"succeeded": 1, "failed": 0}}

    class Client:
        async def post(self, url, headers=None, json=None, timeout=None):
            captured.update(url=url, headers=headers, json=json)
            return Resp()

    monkeypatch.setattr(alerts, "SMTP2GO_API_KEY", "api-" + "A" * 32)
    monkeypatch.setattr(alerts, "EMAIL_FROM", "Asteria <asteria@rors.uk>")
    monkeypatch.setattr(alerts, "EMAIL_TO", ["rory@example.com"])
    monkeypatch.setattr(alerts.fetch, "client", lambda: Client())
    asyncio.run(alerts._email("Test", "Body", "/tonight"))
    assert captured["url"].endswith("/v3/email/send")
    assert captured["headers"]["X-Smtp2go-Api-Key"].startswith("api-")
    assert "api_key" not in captured["json"] and captured["json"]["to"] == ["rory@example.com"]
    assert alerts.fetch.redact("bad key api-" + "B" * 32) == "bad key api-REDACTED"
