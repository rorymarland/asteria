"""Runtime configuration, all from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _b(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    home_name: str = os.environ.get("HOME_NAME", "Edinburgh")
    home_lat: float = _f("HOME_LAT", 55.9533)
    home_lon: float = _f("HOME_LON", -3.1883)
    home_elevation: float = _f("HOME_ELEVATION", 50)
    timezone: str = os.environ.get("TZ", "Europe/London")
    data_dir: Path = Path(os.environ.get("DATA_DIR", "/data"))
    static_dir: Path = Path(os.environ.get("STATIC_DIR", Path(__file__).resolve().parent.parent / "static"))

    nasa_api_key: str = os.environ.get("NASA_API_KEY", "").strip() or "DEMO_KEY"
    nasa_key_is_demo: bool = not os.environ.get("NASA_API_KEY", "").strip()

    open_meteo_enabled: bool = _b("OPEN_METEO_ENABLED", True)
    open_meteo_daily_budget: int = int(_f("OPEN_METEO_DAILY_BUDGET", 200))
    pass_days: int = int(_f("PASS_DAYS", 5))
    pass_min_altitude: float = _f("PASS_MIN_ALTITUDE", 10)
    user_agent: str = os.environ.get(
        "USER_AGENT", "Asteria/0.1 (self-hosted astronomy dashboard; github.com/rorymarland/asteria)"
    )
    satellite_groups: list[str] = field(
        default_factory=lambda: [
            g.strip() for g in os.environ.get(
                "SATELLITE_GROUPS", "stations,visual,science,weather,gnss,starlink"
            ).split(",") if g.strip()
        ]
    )

    @property
    def catalog_dir(self) -> Path:
        env = os.environ.get("CATALOG_DIR")
        return Path(env) if env else self.static_dir / "data"


settings = Settings()
