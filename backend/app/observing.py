"""Observing list (objects you want to see) and observing log (what you saw), plus custom
horizon obstructions per location. All stored as JSON in DATA_DIR."""
from __future__ import annotations

import json
import time
import uuid

from pydantic import BaseModel, Field

from .config import settings

PATH = settings.data_dir / "observing.json"
OBS_PATH = settings.data_dir / "obstructions.json"
STEPS = 720  # one value per 0.5° of azimuth


class ListItem(BaseModel):
    id: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=120)
    kind: str = Field(max_length=30)
    ra: float | None = None
    dec: float | None = None
    note: str | None = Field(default=None, max_length=500)


class LogEntry(BaseModel):
    object_id: str | None = Field(default=None, max_length=60)
    name: str = Field(min_length=1, max_length=120)
    time: float | None = None
    place: str | None = Field(default=None, max_length=80)
    rating: int | None = Field(default=None, ge=1, le=5)
    seeing: int | None = Field(default=None, ge=1, le=5)
    equipment: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=4000)
    score: int | None = None
    cloud: int | None = None


def _read(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def _write(path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(path)


def get() -> dict:
    d = _read(PATH, {})
    return {"list": d.get("list", []), "log": d.get("log", [])}


def add_item(item: ListItem) -> dict:
    d = get()
    d["list"] = [x for x in d["list"] if x["id"] != item.id]
    d["list"].append({**item.model_dump(), "added": time.time()})
    _write(PATH, d)
    return d


def remove_item(item_id: str) -> dict:
    d = get()
    d["list"] = [x for x in d["list"] if x["id"] != item_id]
    _write(PATH, d)
    return d


def add_log(entry: LogEntry) -> dict:
    d = get()
    rec = entry.model_dump()
    rec["id"] = uuid.uuid4().hex[:10]
    rec["time"] = rec.get("time") or time.time()
    d["log"].append(rec)
    d["log"].sort(key=lambda x: x["time"], reverse=True)
    _write(PATH, d)
    return d


def remove_log(entry_id: str) -> dict:
    d = get()
    d["log"] = [x for x in d["log"] if x.get("id") != entry_id]
    _write(PATH, d)
    return d


# ------------------------------------------------------------------ obstructions

def _key(lat: float, lon: float) -> str:
    return f"{lat:.3f},{lon:.3f}"


def get_obstructions(lat: float, lon: float) -> list[float] | None:
    return _read(OBS_PATH, {}).get(_key(lat, lon))


def set_obstructions(lat: float, lon: float, alt: list[float] | None) -> list[float] | None:
    data = _read(OBS_PATH, {})
    if alt is None or not any(a > 0 for a in alt):
        data.pop(_key(lat, lon), None)
        alt = None
    else:
        if len(alt) != STEPS:
            raise ValueError(f"expected {STEPS} values")
        alt = [round(max(0.0, min(80.0, float(a))), 2) for a in alt]
        data[_key(lat, lon)] = alt
    _write(OBS_PATH, data)
    return alt
