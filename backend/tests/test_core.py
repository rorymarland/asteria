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
    assert all(x["max"]["alt"] >= 10 for x in p)
