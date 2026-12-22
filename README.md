# Asteria

A self-hosted stargazing and astronomy dashboard. Asteria draws the whole sky above your location in real time, with the Sun, Moon, planets, 41,000 stars, deep-sky objects, the Milky Way and live satellites, on a sky you can drag, zoom and scrub through time. Around it are pages for tonight's plan, a year of astronomical events, satellite passes, space weather and aurora, spaceflight, and live solar imagery.

Everything is computed or fetched by the server on your NAS, so the browser only ever talks to Asteria.

## Pages

| Page | What it shows |
| --- | --- |
| **Sky** | Your real skyline, computed from elevation data out to 50 km, with named peaks, castles and towers from OpenStreetMap placed where they stand and bearing ticks every 10°, so you can line the sky up with what you see. A see-through-ground mode shows everything below the horizon. You can paint your own trees and buildings onto the skyline; rise times, "clear of your horizon" times and Tonight's planet table all use them. Tonight's paths of the Moon and planets are drawn with hourly marks, along with the path of whatever you select. Interactive stereographic sky: drag to look around, scroll or pinch to zoom (0.15° to 200°), tap anything for details. Real daylight and twilight colours from the Sun's altitude, moonlight and light-pollution limits on visible stars, refraction near the horizon. A twilight-coloured timeline scrubs from one noon to the next, with playback up to 1 hour per second. Search, follow mode, meteor radiants, satellite paths, and a phone mode that follows where you point. **Tour tonight's sky** walks you through the best things up from where you are, in a sensible order. **Eyepiece** shows any object at true scale through your binoculars or telescope: the Moon's seas and phase, Jupiter's belts and four big moons, Saturn's rings at their real tilt. **Listen** plays the sky: a line sweeps the horizon once a minute and each bright star rings as it passes, over a drone driven by the live solar wind. |
| **Tonight** | A 0–100 stargazing score for tonight and the next two nights, from cloud (the average of five forecast models, with their agreement shown as confidence), darkness, moonlight, transparency and light pollution; the best window; your observing list placed for tonight; darkness windows, a plain-English summary of the night, altitude curves for the Moon and planets, the Moon's phase, cloud cover by layer, seeing and transparency, aurora chance, active meteor showers, visible satellite passes and the best Messier targets. |
| **Events** | A year of events for your location: Moon phases and supermoons, eclipses with local visibility, meteor shower peaks with moonlight, oppositions, elongations, conjunctions, seasons, launches, spaceflight events and asteroid flybys. Each one can be opened in the sky view or added to your calendar. |
| **Comets** | Every comet the Minor Planet Center predicts at magnitude 14 or brighter, or due to get there soon: how bright, which way it is heading, when it is best placed tonight, and a six-month brightness chart. They are drawn on the sky too, tails pointing away from the Sun. |
| **Satellites** | Live world map with the day/night terminator, ground tracks and visibility footprints, five-day pass predictions with brightness and the moment each one fades into Earth's shadow, and who is in space right now. |
| **Space weather** | Kp now, past week and forecast, solar wind speed, density and Bz, GOES X-ray flux, NOAA R/S/G scales, AuroraWatch UK status and magnetometer activity, OVATION aurora probability for your location, CMEs and flares, alerts, the sunspot cycle, and live images of the Sun. |
| **Spaceflight** | Launch countdown and schedule, dockings and spacewalks, close-approaching asteroids and recent fireballs. |
| **Images** | NASA's Astronomy Picture of the Day, Earth from DSCOVR, and live solar and aurora imagery. |
| **Objects** | A page for every planet, Messier/NGC object, named star and constellation: live position, rise/transit/set, 24-hour altitude chart, physical data and a Wikipedia summary. |
| **Observing** | Your list of objects to find, ranked by how well placed they are tonight and clear of your skyline, and a log of what you've seen (rating, seeing, equipment, notes, with the night's score and cloud saved alongside). |
| **Settings** | Saved observing places (with Bortle class), alerts, theme, and the live status of every data source. |

### Alerts

Asteria can push to your phone (ntfy) or email you (SMTP2GO API) when tonight's score passes your threshold with the models agreeing, when AuroraWatch UK reaches your chosen level, minutes before a bright ISS pass, when a CME is forecast to reach Earth, and with a morning digest of the day's highlights. Set `NTFY_URL` and/or `SMTP2GO_API_KEY` with `ALERT_EMAIL_FROM` and `ALERT_EMAIL_TO` in `.env`, then choose rules in Settings. Each alert is sent once, with optional quiet hours.

Light theme by default, with a dark theme and a red night-vision mode for use outside. Night vision (press N, or the eye button on the sky) turns every pixel red-only: the sky is converted in the renderer, pages pass through a luminance-to-red colour matrix, and brightness is adjustable from 25% to 100%.

## Data sources

All free and public. Optional keys only raise rate limits.

| Source | Used for |
| --- | --- |
| [Astronomy Engine](https://github.com/cosinekitty/astronomy) | Sun, Moon and planet positions, rise/set, phases, eclipses, apsides, elongations, oppositions (server and browser) |
| [Skyfield](https://rhodesmill.org/skyfield/) + JPL DE421 | SGP4 satellite passes, sunlit checks |
| [d3-celestial](https://github.com/ofrohn/d3-celestial) | Hipparcos stars to mag 8, constellation lines, Messier/NGC objects, Milky Way outline |
| [CelesTrak](https://celestrak.org) | Satellite orbital elements (stations, brightest, Starlink, GNSS, weather and more), in the OMM format that carries the 6-digit catalogue numbers used since July 2026 |
| [Minor Planet Center](https://www.minorplanetcenter.net) | Daily comet orbital elements |
| [NOAA SWPC](https://www.swpc.noaa.gov) | Kp, solar wind, IMF, X-ray flux, scales, alerts, OVATION aurora, sunspot cycle, aurora imagery |
| [AuroraWatch UK](https://aurorawatch.lancs.ac.uk) | UK aurora alert status and magnetometer activity |
| [NASA DONKI](https://api.nasa.gov) | CMEs, flares, geomagnetic storms |
| [NASA APOD](https://apod.nasa.gov), [EPIC](https://epic.gsfc.nasa.gov), [SVS Dial-a-Moon](https://svs.gsfc.nasa.gov) | Imagery |
| [SDO](https://sdo.gsfc.nasa.gov), [SOHO LASCO](https://soho.nascom.nasa.gov), GOES SUVI | Live images of the Sun |
| [Launch Library 2](https://thespacedevs.com) | Launches, dockings, spacewalks |
| [JPL SSD/CNEOS](https://ssd-api.jpl.nasa.gov) | Asteroid close approaches, fireballs |
| [Open-Meteo](https://open-meteo.com) | Low, mid and high cloud forecast |
| [7Timer! ASTRO](https://www.7timer.info) | Seeing and transparency |
| [Wikipedia REST API](https://en.wikipedia.org/api/rest_v1/) | Object summaries and images |
| corquaid ISS APIs / Open Notify | People in space |
| [AWS Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) | Elevation model for the local skyline (cached on disk) |
| [OpenStreetMap Overpass API](https://overpass-api.de) | Named peaks, castles, towers and lighthouses on the skyline |
| [IMO](https://www.imo.net) working list | Meteor shower radiants, rates and peak solar longitudes |

Events can be searched and refined by object, darkness, conjunction separation, meteor rate and moonlight.

Every upstream response is cached on disk in `/data`, so a source that goes down falls back to its last good data and restarts don't re-hit the APIs.

## Running it on the NAS

You only need two files locally: `docker-compose.yml` and `.env`.

```sh
mkdir asteria && cd asteria
curl -O https://raw.githubusercontent.com/rorymarland/asteria/main/docker-compose.yml
curl -o .env https://raw.githubusercontent.com/rorymarland/asteria/main/.env.example
# edit .env, then
docker compose up -d
```

Asteria listens on port 8790 by default (`ASTERIA_PORT`). Point Nginx Proxy Manager at it, for example `asteria.rors.uk`. The phone "point at the sky" mode and "Use my position" need HTTPS, which NPM provides.

To update: `docker compose pull && docker compose up -d`.

On iPhone, open it in Safari and use Share → Add to Home Screen. It then runs full screen, and the app shell and star catalogues are cached on the phone, so the sky opens in under half a second and still works with no signal (live data needs a connection).

### Performance

Measured on a phone profile with the CPU throttled 4× and a 10 Mbit, 80 ms link:

| | |
| --- | --- |
| Sky frame | ~8 ms (about 17 ms with all 9,000 Starlink satellites on) |
| First sky on a cold load | 1.35 s (63 KB of star data first; the other 36,000 stars stream in after) |
| Reopening | under 0.5 s from the service-worker cache |
| Total download | 690 KB Brotli-compressed (2.3 MB raw) |

The image is built by GitHub Actions on every push to `main` and published to `ghcr.io/rorymarland/asteria` for amd64 and arm64.

### Configuration

See [`.env.example`](.env.example). The main settings are your home location (`HOME_NAME`, `HOME_LAT`, `HOME_LON`, `HOME_ELEVATION`, `TZ`), an optional `NASA_API_KEY`, and `OPEN_METEO_DAILY_BUDGET`, which caps Asteria's share of the Open-Meteo allowance used by Aether and Atmos from the same IP.

## Architecture

- **Backend**: Python 3.13, FastAPI, Astronomy Engine, Skyfield. Computes tonight's plan, a year of events, and satellite passes; aggregates and caches the live feeds; proxies imagery; serves the frontend.
- **Frontend**: SvelteKit (Svelte 5, static build) with a custom Canvas sky renderer. Star positions go through Astronomy Engine's EQJ→horizontal rotation (precession, nutation, Earth rotation), then refraction and a stereographic projection. Satellites are propagated with SGP4 (satellite.js) in a Web Worker.
- **One container**, one volume (`/data`) holding the cache and saved places.

## Development

```sh
# backend
cd backend && pip install -r requirements.txt
DATA_DIR=./.data STATIC_DIR=../frontend/static uvicorn app.main:app --port 8811 --reload
python -m pytest -q

# frontend (proxies /api to :8811)
cd frontend && npm install && npm run dev
```

The sky catalogues in `frontend/static/data` are generated by `scripts/build_catalog.py` from d3-celestial.

## Licence

[PolyForm Noncommercial 1.0.0](LICENSE). Catalogue data from d3-celestial is BSD-3-Clause (Olaf Frohn); Wikipedia summaries are CC BY-SA.

Required Notice: Copyright Rory Marland (https://github.com/rorymarland)
