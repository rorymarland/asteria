"""Alerts: tell you when it is worth going outside.

Rules (editable in Settings, stored in DATA_DIR/alerts.json):
  score  – tonight's score reaches a threshold with enough model agreement
  aurora – AuroraWatch UK reaches a chosen level
  iss    – a bright, visible station pass is about to start
  cme    – a coronal mass ejection is forecast to reach Earth
  events – a morning digest of today's highlight events

Channels come from the environment: ntfy (NTFY_URL, optional NTFY_TOKEN) and email through
the SMTP2GO HTTP API (SMTP2GO_API_KEY), so no mail password is stored anywhere.
Every alert has a key, and a log of sent keys stops repeats.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import fetch
from .config import settings

log = logging.getLogger("asteria.alerts")

RULES_PATH = settings.data_dir / "alerts.json"
LOG_PATH = settings.data_dir / "alerts-log.json"

NTFY_URL = os.environ.get("NTFY_URL", "").strip()
NTFY_TOKEN = os.environ.get("NTFY_TOKEN", "").strip()
SMTP2GO_API_KEY = os.environ.get("SMTP2GO_API_KEY", "").strip()
SMTP2GO_API_URL = os.environ.get("SMTP2GO_API_URL", "https://api.smtp2go.com/v3").strip().rstrip("/")
EMAIL_FROM = os.environ.get("ALERT_EMAIL_FROM", "").strip()
EMAIL_TO = [a.strip() for a in os.environ.get("ALERT_EMAIL_TO", "").split(",") if a.strip()]
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")

DEFAULT_RULES = {
    "place_id": "home",
    "channels": {"ntfy": True, "email": True},
    "score": {"enabled": True, "threshold": 65, "min_confidence": "medium", "send_after": "15:00"},
    "aurora": {"enabled": True, "level": "amber"},
    "iss": {"enabled": True, "lead_minutes": 10, "max_mag": -1.0},
    "cme": {"enabled": True},
    "events": {"enabled": True, "send_at": "09:00"},
    "quiet": {"enabled": False, "from": "00:30", "to": "06:30"},
}

LEVELS = ["green", "yellow", "amber", "red"]
CONF_RANK = {"single model": 1, "low": 0, "medium": 1, "high": 2}


def channels_configured() -> dict:
    return {"ntfy": bool(NTFY_URL), "email": bool(SMTP2GO_API_KEY and EMAIL_FROM and EMAIL_TO)}


def load_rules() -> dict:
    try:
        saved = json.loads(RULES_PATH.read_text())
    except (OSError, ValueError):
        saved = {}
    rules = json.loads(json.dumps(DEFAULT_RULES))
    for k, v in saved.items():
        if isinstance(v, dict) and isinstance(rules.get(k), dict):
            rules[k].update(v)
        else:
            rules[k] = v
    return rules


def save_rules(rules: dict) -> dict:
    merged = load_rules()
    for k, v in rules.items():
        if k in DEFAULT_RULES:
            if isinstance(v, dict) and isinstance(merged.get(k), dict):
                merged[k].update(v)
            else:
                merged[k] = v
    RULES_PATH.parent.mkdir(parents=True, exist_ok=True)
    RULES_PATH.write_text(json.dumps(merged, indent=2))
    return merged


def read_log() -> list[dict]:
    try:
        return json.loads(LOG_PATH.read_text())
    except (OSError, ValueError):
        return []


def _write_log(entries: list[dict]) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.write_text(json.dumps(_keep(entries), indent=1))


def already_sent(key: str) -> bool:
    """True if this alert went out, or if it keeps failing and should wait before another go."""
    mine = [e for e in read_log() if e.get("key") == key]
    if any(e.get("ok") for e in mine):
        return True
    if not mine:
        return False
    wait = min(3600, 120 * 2 ** len(mine))  # 4 min, 8, 16 ... an hour
    return time.time() - mine[-1].get("time", 0) < wait


def _keep(entries: list[dict]) -> list[dict]:
    """Newest 200, but never drop a delivered alert from the last 3 days: that would resend it."""
    recent = time.time() - 3 * 86400
    old = [e for e in entries[:-200] if e.get("ok") and e.get("time", 0) > recent]
    return old + entries[-200:]


# ------------------------------------------------------------------ delivery

async def _ntfy(title: str, body: str, tags: str, priority: int, path: str) -> None:
    # bytes, because httpx refuses non-ASCII header strings (Météo, °, –)
    headers = {"Title": title.encode("utf-8"), "Tags": tags, "Priority": str(priority)}
    if NTFY_TOKEN:
        headers["Authorization"] = f"Bearer {NTFY_TOKEN}"
    if PUBLIC_URL:
        headers["Click"] = f"{PUBLIC_URL}{path}"
    r = await fetch.client().post(NTFY_URL, content=body.encode("utf-8"), headers=headers, timeout=20)
    r.raise_for_status()


async def _email(title: str, body: str, path: str) -> None:
    """Send through SMTP2GO's /email/send endpoint; the API key goes in a header."""
    link = f"\n\nOpen Asteria: {PUBLIC_URL}{path}" if PUBLIC_URL else ""
    r = await fetch.client().post(
        f"{SMTP2GO_API_URL}/email/send",
        headers={"X-Smtp2go-Api-Key": SMTP2GO_API_KEY, "Content-Type": "application/json", "Accept": "application/json"},
        json={"sender": EMAIL_FROM, "to": EMAIL_TO, "subject": f"Asteria: {title}", "text_body": body + link},
        timeout=20,
    )
    data = {}
    try:
        data = r.json().get("data", {})
    except ValueError:
        pass
    if r.status_code >= 400 or not data.get("succeeded"):
        raise RuntimeError(data.get("error") or data.get("failures") or f"HTTP {r.status_code}")


async def send(key: str, kind: str, title: str, body: str, *, tags: str = "star", priority: int = 3,
               path: str = "/tonight", rules: dict | None = None, force: bool = False) -> dict:
    rules = rules or load_rules()
    conf = channels_configured()
    want = rules.get("channels", {})
    results: dict[str, str] = {}
    if conf["ntfy"] and want.get("ntfy", True):
        try:
            await _ntfy(title, body, tags, priority, path)
            results["ntfy"] = "sent"
        except Exception as exc:  # noqa: BLE001
            results["ntfy"] = fetch.redact(f"failed: {exc}")[:160]
    if conf["email"] and want.get("email", True):
        try:
            await _email(title, body, path)
            results["email"] = "sent"
        except Exception as exc:  # noqa: BLE001
            results["email"] = fetch.redact(f"failed: {exc}")[:160]
    ok = any(v == "sent" for v in results.values())
    entry = {"key": key, "kind": kind, "title": title, "body": body, "time": time.time(),
             "channels": results or {"none": "no channel configured"}, "ok": ok}
    entries = read_log()
    entries.append(entry)
    _write_log(entries)
    return entry


# ------------------------------------------------------------------ rules

def _hm(s: str) -> tuple[int, int]:
    h, m = (s or "00:00").split(":")
    return int(h), int(m)


def _after(now_local: datetime, hhmm: str) -> bool:
    h, m = _hm(hhmm)
    return (now_local.hour, now_local.minute) >= (h, m)


def _quiet(now_local: datetime, rules: dict) -> bool:
    q = rules.get("quiet") or {}
    if not q.get("enabled"):
        return False
    a, b = _hm(q.get("from", "00:30")), _hm(q.get("to", "06:30"))
    cur = (now_local.hour, now_local.minute)
    return a <= cur < b if a <= b else (cur >= a or cur < b)


def fmt_local(iso: str, zone: ZoneInfo, with_day: bool = False) -> str:
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(zone)
    return dt.strftime("%a %d %b %H:%M" if with_day else "%H:%M")


async def check(get_place, get_scores, get_passes, get_aurora, get_donki, get_events) -> list[dict]:
    """Evaluate every enabled rule once. The callables come from the API layer."""
    rules = load_rules()
    if not any(channels_configured().values()):
        return []
    zone = ZoneInfo(settings.timezone)
    now = datetime.now(timezone.utc)
    local = now.astimezone(zone)
    quiet = _quiet(local, rules)
    place = get_place(rules.get("place_id", "home"))
    sent: list[dict] = []
    where = place["name"]

    # Tonight's score
    r = rules["score"]
    if r.get("enabled") and _after(local, r.get("send_after", "15:00")) and not quiet:
        try:
            sc = await get_scores(place)
            # nights are keyed by the evening they start on, so after midnight it is still "tonight"
            today = (local - timedelta(hours=12)).date().isoformat()
            night = next((n for n in sc["nights"] if n["date"] == today), None)
            if night and night["score"] >= r.get("threshold", 65) and \
                    CONF_RANK.get(night["confidence"], 0) >= CONF_RANK.get(r.get("min_confidence", "medium"), 1):
                key = f"score:{place['id']}:{today}"
                if not already_sent(key):
                    w = night["best_window"]
                    title = f"{night['label']} night for stargazing: {night['score']}"
                    body = (f"{where}: best {fmt_local(w['start'], zone)}–{fmt_local(w['end'], zone)}. "
                            f"{night['summary']} Confidence: {night['confidence']}.")
                    sent.append(await send(key, "score", title, body, tags="star,crescent_moon", priority=4, rules=rules))
        except Exception as exc:  # noqa: BLE001
            log.warning("score alert failed: %s", exc)

    # Aurora
    r = rules["aurora"]
    if r.get("enabled"):
        try:
            aw = await get_aurora(place)
            feed = aw.get("aurorawatch") or {}
            status = (feed.get("data") or {}).get("status")
            # An old reading kept alive by the cache is not news
            if feed.get("fetched") and time.time() - feed["fetched"] > 3600:
                status = None
            if status in LEVELS and LEVELS.index(status) >= LEVELS.index(r.get("level", "amber")):
                block = local.strftime("%Y-%m-%d") + f"-{local.hour // 6}"
                key = f"aurora:{status}:{block}"
                if not already_sent(key):
                    prob = (aw.get("ovation") or {}).get("probability_view_north")
                    body = (f"AuroraWatch UK is {status.upper()}. "
                            + ("Look north from a dark spot. " if status in ("amber", "red") else "Possible with a camera from northern Scotland. ")
                            + (f"NOAA OVATION gives {prob}% in the northern sky." if prob is not None else ""))
                    sent.append(await send(key, "aurora", f"Aurora alert: {status}", body, tags="rotating_light,milky_way",
                                           priority=5 if status in ("amber", "red") else 3, path="/space-weather", rules=rules))
        except Exception as exc:  # noqa: BLE001
            log.warning("aurora alert failed: %s", exc)

    # ISS and bright station passes
    r = rules["iss"]
    if r.get("enabled") and not quiet:
        try:
            passes = await get_passes(place)
            lead = timedelta(minutes=r.get("lead_minutes", 10))
            for p in passes:
                if not p.get("visible") or p.get("group") != "stations":
                    continue
                if p.get("mag") is not None and p["mag"] > r.get("max_mag", -1.0):
                    continue
                seen = p.get("seen") or {"from": p["rise"], "until": p.get("set"), "top": p["max"]}
                start = datetime.fromisoformat(seen["from"]["time"].replace("Z", "+00:00"))
                if not (now <= start <= now + lead):
                    continue
                key = f"pass:{p['norad']}:{p['rise']['time'][:16]}"
                if already_sent(key):
                    continue
                name = "ISS" if p["norad"] == 25544 else p["name"]
                mins = max(1, round((start - now).total_seconds() / 60))
                body = (f"{'Appears from shadow' if seen.get('leaves_shadow') else 'Starts'} "
                        f"{fmt_local(seen['from']['time'], zone)} in the {compass(seen['from']['az'])}, highest "
                        f"{seen['top']['alt']:.0f}° in the {compass(seen['top']['az'])} at {fmt_local(seen['top']['time'], zone)}"
                        + (f", fades into shadow {fmt_local(seen['until']['time'], zone)}" if seen.get("enters_shadow") else "")
                        + (f", magnitude {p['mag']}" if p.get("mag") is not None else "") + ".")
                sent.append(await send(key, "iss", f"{name} pass in {mins} min", body, tags="satellite", priority=4,
                                       path="/satellites", rules=rules))
        except Exception as exc:  # noqa: BLE001
            log.warning("pass alert failed: %s", exc)

    # CME arrivals
    r = rules["cme"]
    if r.get("enabled"):
        try:
            dk = await get_donki()
            for c in ((dk.get("data") or {}).get("cmes") or []):
                if not c.get("arrival"):
                    continue
                arr = datetime.fromisoformat(c["arrival"].replace("Z", "+00:00"))
                if arr < now - timedelta(hours=6):
                    continue
                key = f"cme:{c['id']}"
                if already_sent(key):
                    continue
                body = (f"{'Glancing blow' if c.get('glancing') else 'Arrival'} predicted {fmt_local(c['arrival'], zone, True)}"
                        + (f", launched at {round(c['speed'])} km/s" if c.get("speed") else "") +
                        ". Watch Kp and AuroraWatch UK around then.")
                sent.append(await send(key, "cme", "CME heading for Earth", body, tags="sunny,boom", path="/space-weather",
                                       rules=rules))
        except Exception as exc:  # noqa: BLE001
            log.warning("cme alert failed: %s", exc)

    # Morning digest of today's highlights
    r = rules["events"]
    if r.get("enabled") and _after(local, r.get("send_at", "09:00")) and not quiet:
        today = local.date().isoformat()
        key = f"events:{place['id']}:{today}"
        if not already_sent(key):
            try:
                evs = await get_events(place)
                todays = [e for e in evs if e.get("importance", 0) >= 3 and e.get("visible") is not False
                          and datetime.fromisoformat(e["time"].replace("Z", "+00:00")).astimezone(zone).date().isoformat() == today]
                if todays:
                    lines = [f"{fmt_local(e['time'], zone)} {e['title']}" for e in todays[:6]]
                    sent.append(await send(key, "events", f"Today in the sky: {todays[0]['title']}",
                                           "\n".join(lines), tags="calendar", path="/events", rules=rules))
            except Exception as exc:  # noqa: BLE001
                log.warning("events alert failed: %s", exc)
    return sent


def compass(az: float) -> str:
    pts = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return pts[round((az % 360) / 22.5) % 16]
