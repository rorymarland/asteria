"""HTTP fetching with a persistent TTL cache, stale-on-error fallback and per-source status.

Every upstream request goes through `cached()`, so restarts never hammer the
public APIs and a failing source degrades to its last good response.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

import httpx

from .config import settings

log = logging.getLogger("asteria.fetch")

CACHE_DIR = settings.data_dir / "cache"


@dataclass
class SourceStatus:
    key: str
    name: str
    url: str
    category: str
    last_ok: float | None = None
    last_error: str | None = None
    last_error_at: float | None = None
    requests: int = 0


@dataclass
class Entry:
    value: Any
    fetched: float


_mem: dict[str, Entry] = {}
_locks: dict[str, asyncio.Lock] = {}
sources: dict[str, SourceStatus] = {}
_client: httpx.AsyncClient | None = None


_SECRET = re.compile(r"(api_key|apikey|key|token)=[^&\s'\"]+", re.I)
_SMTP2GO_KEY = re.compile(r"api-[A-Za-z0-9]{32}")


def redact(text: str) -> str:
    """Strip API keys and tokens from URLs and messages before they reach logs or the UI."""
    return _SMTP2GO_KEY.sub("api-REDACTED", _SECRET.sub(r"\1=REDACTED", text))


def register(key: str, name: str, url: str, category: str) -> None:
    sources.setdefault(key, SourceStatus(key, name, url, category))


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(25.0, connect=10.0),
            headers={"User-Agent": settings.user_agent},
            follow_redirects=True,
        )
    return _client


async def close() -> None:
    if _client is not None:
        await _client.aclose()


def _path(key: str):
    safe = hashlib.sha1(key.encode()).hexdigest()[:16]
    return CACHE_DIR / f"{safe}.json"


def _load_disk(key: str) -> Entry | None:
    p = _path(key)
    try:
        raw = json.loads(p.read_text())
        if raw.get("key") != key:
            return None
        return Entry(raw["value"], raw["fetched"])
    except (OSError, ValueError, KeyError):
        return None


def _save_disk(key: str, e: Entry) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _path(key).with_suffix(".tmp")
        tmp.write_text(json.dumps({"key": key, "fetched": e.fetched, "value": e.value}))
        tmp.replace(_path(key))
    except OSError as exc:  # cache is best effort
        log.warning("cache write failed for %s: %s", key, exc)


def prune(days: float = 45) -> int:
    """Delete cached files nothing has refreshed for `days`; keys contain dates, so they pile up."""
    cutoff = time.time() - days * 86400
    n = 0
    for folder in (CACHE_DIR, settings.data_dir / "images"):
        if not folder.is_dir():
            continue
        for f in folder.iterdir():
            try:
                if f.is_file() and f.stat().st_mtime < cutoff:
                    f.unlink()
                    n += 1
            except OSError:
                continue
    for key in [k for k, e in _mem.items() if e.fetched < cutoff]:
        _mem.pop(key, None)
    return n


def peek(key: str) -> Entry | None:
    e = _mem.get(key)
    if e is None:
        e = _load_disk(key)
        if e is not None:
            _mem[key] = e
    return e


async def cached(
    key: str,
    ttl: float,
    producer: Callable[[], Awaitable[Any]],
    source: str | None = None,
    persist: bool = True,
) -> tuple[Any, float | None, bool]:
    """Return (value, fetched_epoch, stale). Raises only if nothing is cached and the fetch fails."""
    e = peek(key)
    now = time.time()
    if e is not None and now - e.fetched < ttl:
        st = sources.get(source) if source else None
        if st and (st.last_ok is None or st.last_ok < e.fetched):
            st.last_ok = e.fetched  # served from the persistent cache after a restart
        return e.value, e.fetched, False
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        e = peek(key)
        if e is not None and time.time() - e.fetched < ttl:
            return e.value, e.fetched, False
        st = sources.get(source) if source else None
        try:
            if st:
                st.requests += 1
            value = await producer()
            e = Entry(value, time.time())
            _mem[key] = e
            if persist:
                _save_disk(key, e)
            if st:
                st.last_ok = e.fetched
                st.last_error = None
            return value, e.fetched, False
        except Exception as exc:  # noqa: BLE001 - upstreams fail in many ways
            msg = redact(f"{type(exc).__name__}: {exc}")[:300]
            log.warning("fetch %s failed: %s", key, msg)
            if st:
                st.last_error = msg
                st.last_error_at = time.time()
            if e is not None:
                return e.value, e.fetched, True
            raise


async def get_json(url: str, params: dict | None = None, headers: dict | None = None) -> Any:
    r = await client().get(url, params=params, headers=headers)
    r.raise_for_status()
    return r.json()


async def get_text(url: str, params: dict | None = None) -> str:
    r = await client().get(url, params=params)
    r.raise_for_status()
    return r.text


async def get_bytes(url: str) -> tuple[bytes, str]:
    r = await client().get(url)
    r.raise_for_status()
    return r.content, r.headers.get("content-type", "application/octet-stream")


def envelope(value: Any, fetched: float | None, stale: bool, **extra: Any) -> dict:
    return {"data": value, "fetched": fetched, "stale": stale, **extra}


def unavailable(reason: str) -> dict:
    return {"data": None, "fetched": None, "stale": True, "error": reason}


async def safe(key: str, ttl: float, producer: Callable[[], Awaitable[Any]], source: str | None = None) -> dict:
    try:
        v, f, s = await cached(key, ttl, producer, source)
        return envelope(v, f, s)
    except Exception as exc:  # noqa: BLE001
        return unavailable(redact(f"{type(exc).__name__}: {exc}")[:200])
