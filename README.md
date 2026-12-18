# Weather-Aware Truck Routing

React + Django app that helps a truck driver pick the safest route. Enter an origin, destination, departure time and load weight; it builds three routes, checks the forecast at every checkpoint **for the hour the truck will be there**, scores the risk with the given rules, and recommends a route. A heatmap with a 0–48 h slider shows the weather moving along the corridor, with a truck marker for each route.

**Live:** https://truck-weather-routing-5xye.onrender.com/ (free plan: the first load after a quiet spell takes about a minute) · **Walkthrough:** https://www.loom.com/share/e7e06ea3627f4355952a54f2eb3b19c7

## How it works

| Step | What happens | Code |
|---|---|---|
| 1. Routes | OSRM returns up to 3 alternatives. If it returns fewer, the app asks for detour routes through points offset left/right of the midpoint, drops any that overlap an existing route by 85%+ or take 60%+ longer, and keeps the fastest 3. | `trip/providers/routing.py` |
| 2. Truck timing | Each road segment's time is the slower of OSRM's car time and a 65 mph truck cap. Optional Hours-of-Service: 30 min break after 8 h driving, 10 h rest after 11 h. | `trip/planner.py`, `trip/hos.py` |
| 3. Checkpoints | A checkpoint every 10, 25 or 50 miles plus the destination. Each one stands for the half-interval on either side, so checkpoint miles add up to the route length. | `planner.build_checkpoints` |
| 4. Weather | Open-Meteo hourly forecast (wind mph, rain + showers in/h, snowfall in/h), taken at the hour nearest each checkpoint's ETA. All points of a plan go in a few batched requests (100 locations each), cached for 30 min. | `trip/providers/weather.py` |
| 5. Risk | Wind, rain and snow are each banded with the brief's table; the worst one wins. Load rules: ≥55 mph is No Travel; 45–54 mph with >30,000 lb is No Travel; 35–44 mph with >40,000 lb is Severe. | `trip/risk.py` |
| 6. Recommendation | Routes are ranked by: No Travel miles, Severe miles, High miles, average risk (mile-weighted), trip time. The reason shown names the first criterion that separated the winner from the runner-up, and what the fastest route would have cost. | `planner.recommend` |
| 7. Heatmap | Grid points within ~40 mi of any route (≤300 points) get a smooth 0–4 risk score for each of the 49 hours, sent in the same response. The slider only swaps values on a canvas layer, so it redraws instantly. | `planner.corridor_points`, `frontend/src/lib/heatLayer.js` |

### Decisions and assumptions
- **Band edges** are lower-inclusive (35 mph is High, 0.25 in/h rain is High). The top rain/snow rows say ">", so exactly 1.00 in/h rain is Severe.
- **No Travel miles** are ranked before Severe miles: a route you must not drive can't win on fewer Severe miles.
- **Sustained wind** (10 m) is scored; gusts are shown in the tooltip only.
- **Missing forecast** (beyond Open-Meteo's ~16 days) is shown as Unknown, never as Low, and left out of the average.
- **Forecast grid**: points snap to a 0.1° grid (~7 mi), close to model resolution, so nearby checkpoints share a lookup. Very long trips at 10-mi spacing coarsen the grid to stay under Open-Meteo's free limit of 600 locations per minute.
- **Heatmap time** starts at the departure hour, so the slider and truck markers line up with the trip.

## Run it locally

Needs Python 3.12+ and Node 20+. No API keys.

```bash
# API on http://127.0.0.1:8000
cd backend
python -m venv .venv
.venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
python manage.py runserver
```

```bash
# App on http://localhost:5173 (proxies /api to :8000)
cd frontend
npm install
npm run dev
```

## Tests

```bash
cd backend && pytest -q      # risk bands, load rules, HOS, ETAs, ranking, providers (mocked), API
cd frontend && npm test      # truck position, formatting, colours
```

External APIs are mocked with `responses`, so tests run offline.

## API

`POST /api/plan/`
```json
{"origin": "Chicago, IL", "destination": {"lat": 32.78, "lon": -96.8, "label": "Dallas"},
 "departure": "2026-12-18T14:00:00Z", "load_lb": 42000, "interval_mi": 25, "hos": true}
```
Places can be text (geocoded) or `{lat, lon}`. Returns `routes[]` (geometry with per-vertex times, checkpoints with ETA, weather, level and driver, miles by level, average risk, rank), `recommendation {route_id, reason, warnings}`, `heatmap {start, hours, points, scores}` and `timing_ms`.

`GET /api/geocode/?q=` place suggestions · `GET /api/geocode/?q=...&exact=1` one best match (404 if unknown, 503 if every provider is down) · `GET /api/health/`

Geocoding tries Photon first, then Open-Meteo's geocoder, and for a finished place name, Nominatim. A provider that fails is skipped for 60 s, answers are cached for a day, and Nominatim is called at most once every 1.1 s (one gunicorn worker, so under its 1 request/s limit) and never for type-ahead, as its usage policy asks. A state or country after the city ("Houston, TX") filters every provider's answers, exact city names win, and if no city fits, the lookup says not found rather than picking one in another state. The form never requires picking a suggestion: typed places are checked when the box loses focus and resolved again by the server on submit.

Errors: 400 for bad input, 502 when a provider fails (message says which).

## Deploy (Render, free)

The `Dockerfile` builds the React app and serves it from Django with WhiteNoise, so it is one service and one URL. On Render: **New → Blueprint**, pick this repo (`render.yaml`), deploy. The free plan sleeps after 15 minutes idle; the first request then takes ~30 s.

Settings via env vars: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `ROUTING_URL`, `WEATHER_URL`, `GEOCODE_URL`, `GEOCODE_FALLBACK_URL`, `NOMINATIM_URL`, `GEOCODE_TIMEOUT` (6 s), `NOMINATIM_MIN_INTERVAL` (1.1 s), `HTTP_USER_AGENT`, `TRUCK_MAX_MPH`. Nominatim asks apps to identify themselves, so set `HTTP_USER_AGENT` to the app name plus a contact.

## Project layout

```
backend/
  config/            settings, urls
  trip/risk.py       risk rules (pure)
  trip/hos.py        Hours-of-Service timing (pure)
  trip/geo.py        distance, interpolation, simplification
  trip/planner.py    checkpoints, summaries, ranking, heatmap grid (pure)
  trip/service.py    one plan, end to end
  trip/providers/    OSRM, Open-Meteo, geocoding (Photon, Open-Meteo, Nominatim) clients
  tests/
frontend/src/
  components/        PlanForm, PlaceInput, RouteList, MapView, TimeBar
  lib/               api, risk colours, time helpers, canvas heat layer
```

## Limits
- OSRM's public server uses a car profile; truck restrictions (height, weight limits, hazmat) are not modelled. The truck speed cap covers timing.
- Open-Meteo's free tier allows 600 locations a minute per IP address, and Render's free plan shares outbound IPs with other apps. One plan uses up to about 450 locations (fewer when cached), so two quick plans, or someone else's traffic, can hit the limit. The app retries a 429 twice with backoff, then says to wait a minute; it never plans with missing weather. Weather per grid point is cached for 30 minutes and reused by later plans whose time window it covers.
- Public OSRM, Open-Meteo, Photon and Nominatim are free community services with fair-use limits; for production they would be swapped for paid or self-hosted instances (one env var each).
