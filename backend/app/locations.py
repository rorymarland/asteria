"""Saved observing locations. Home comes from the environment; others live in DATA_DIR."""
from __future__ import annotations

import json
import re
import uuid

from pydantic import BaseModel, Field

from .config import settings

PATH = settings.data_dir / "locations.json"


class Location(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=80)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    elevation: float = 0
    bortle: int | None = Field(default=None, ge=1, le=9)
    notes: str | None = Field(default=None, max_length=500)


def home() -> dict:
    return {"id": "home", "name": settings.home_name, "lat": settings.home_lat, "lon": settings.home_lon,
            "elevation": settings.home_elevation, "bortle": None, "notes": None, "home": True}


def _read() -> list[dict]:
    try:
        return json.loads(PATH.read_text())
    except (OSError, ValueError):
        return []


def _write(items: list[dict]) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2))
    tmp.replace(PATH)


def all_locations() -> list[dict]:
    return [home(), *_read()]


def upsert(loc: Location) -> dict:
    items = _read()
    data = loc.model_dump()
    if not data.get("id") or data["id"] == "home":
        slug = re.sub(r"[^a-z0-9]+", "-", data["name"].lower()).strip("-")[:30] or "place"
        data["id"] = f"{slug}-{uuid.uuid4().hex[:6]}"
        items.append(data)
    else:
        for i, it in enumerate(items):
            if it["id"] == data["id"]:
                items[i] = data
                break
        else:
            items.append(data)
    _write(items)
    return data


def delete(loc_id: str) -> bool:
    items = _read()
    keep = [i for i in items if i["id"] != loc_id]
    if len(keep) == len(items):
        return False
    _write(keep)
    return True
