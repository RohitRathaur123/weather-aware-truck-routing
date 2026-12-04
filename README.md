# Weather-Aware Truck Routing

A React + Django app that helps a truck driver pick the safest of three routes. It checks the forecast at
each point of each route for the time the truck will actually be there, applies the wind, rain and snow
rules (adjusted for load weight), and recommends a route.

- **Live app:** https://weather-aware-truck-routing-odgn.onrender.com/ (free hosting: the first load can take about a minute while the server wakes up)
- **Walkthrough (Loom):** https://www.loom.com/share/290426794a1642768a10a5d79cfb763c

## What it does

1. You enter an origin, a destination, a departure time and the load weight. Pick a checkpoint spacing of
   10, 25 or 50 miles.
2. The backend asks a truck routing engine for three different routes.
3. It drops a checkpoint every N miles along each route and works out the ETA there.
4. It pulls the hourly forecast for every checkpoint and reads it at that ETA, then classifies each
   checkpoint with the risk table and the load rules.
5. It ranks the routes and explains why the winner won ("29 fewer High-risk miles than Route A").
6. The map shows all three routes, every checkpoint (colour = risk, hover for ETA and weather), a summary
   tag per route, and a weather heatmap around the corridor. A slider runs from departure to +48 h; the
   heatmap and the three trucks move with it.

## Tech

| Part | What's used |
| --- | --- |
| Frontend | React 18, Vite, Leaflet + react-leaflet, a small custom canvas layer for the heatmap |
| Backend | Django 5, Django REST Framework, drf-spectacular (Swagger docs), `requests`, WhiteNoise, gunicorn |
| Routing | [Valhalla](https://valhalla.github.io/valhalla/) public server with `truck` costing (load weight is passed in), with [OSRM](https://project-osrm.org/) as a fallback |
| Weather | [Open-Meteo](https://open-meteo.com/) hourly forecast (wind, gusts, rain, showers, snowfall, temperature) |
| Geocoding | [Photon](https://photon.komoot.io/) (OpenStreetMap data) for the place search |

All of them are free and need no API key, so the app runs as soon as it's cloned.

## How the logic works

### Three routes

Valhalla is asked for the best route plus two alternates using truck costing and the load weight in
tonnes, so roads with weight limits are avoided. If it returns fewer than three *distinct* routes (two
routes count as the same if more than 85% of one runs within a mile of the other), the planner forces
alternatives through points offset to the left and right of the route's midpoint. Detours more than
40% longer than the main route are thrown away, because no driver would take them. If Valhalla is
down, OSRM is used instead. OSRM only has a car profile, so its speeds are capped at 65 mph.

On a few trips there is simply no third sensible road (a short hop along a single interstate, say). In
that case you get two routes instead of an invented one.

### Checkpoints and ETAs

The routing engine gives a duration for every maneuver. That time is spread over the maneuver's
segments by distance, which gives a "seconds since departure" value for every point of the line.
Checkpoints go at mile 0, N, 2N, … and at the destination. Each checkpoint's ETA is interpolated from
that timeline.

### Weather at the ETA

- **Wind** is the sustained 10 m wind speed, linearly interpolated between hours. Gusts are shown in the
  tooltip but not scored: the brief's table talks about wind speed, and scoring gusts would put most of
  the Plains into High every afternoon.
- **Rain** is Open-Meteo's `rain + showers` and **snow** is `snowfall`, converted to inches. These are
  totals for the hour *ending* at each timestamp, so they read directly as in/hr. A truck passing at
  14:20 gets the 15:00 value.
- Forecast locations are rounded to 0.05° (about 3 miles), so checkpoints that close together share one
  lookup.

### Risk rules

Implemented in `backend/trips/risk.py`, exactly as in the brief:

| Condition | Low | Moderate | High | Severe | No Travel |
| --- | --- | --- | --- | --- | --- |
| Wind | < 25 mph | 25–34 | 35–44 | 45–54 | ≥ 55 mph |
| Rain | < 0.10 in/hr | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | > 1.00 |
| Snow | < 0.5 in/hr | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | > 3.0 |

Load rules for wind:
- 55 mph or more is No Travel for any load.
- 45–54 mph with more than 30,000 lb is No Travel.
- 35–44 mph with more than 40,000 lb is at least Severe.

A checkpoint's level is the worst of the three conditions after the load rules.

The table shares some edges between bands, so I had to choose where they fall. A value on a shared edge
goes to the higher band: 0.25 in/hr of rain is High and 35 mph is High. The only exception is the top
of Severe, 1.00 in/hr of rain and 3.0 in/hr of snow. Those stay Severe, because the table starts No
Travel at "more than". "More than 30,000 lb" is read strictly, so exactly 30,000 lb is not upgraded.

### Scoring and the recommendation

Each checkpoint stands for the stretch of road that is closer to it than to its neighbours. With 25-mile
spacing, an inner checkpoint covers 25 miles and the two ends cover 12.5 each. Adding those stretches up
gives **miles per risk level** for each route. **Average risk** is the distance-weighted mean level,
from 0 (Low) to 4 (No Travel).

Routes are ranked by:
1. fewest **No Travel** miles
2. fewest **Severe** miles
3. fewest **High** miles
4. lowest average risk, where a gap under 0.1 counts as a tie
5. shortest drive time

The brief's list starts at Severe. I count No Travel miles first because a No Travel stretch is worse
than Severe; without that, a route through a closure could win just by having fewer Severe miles.
After that the order is the brief's.

The 0.1 tie on average risk came out of testing with live weather. Salt Lake City → Seattle gave all
three routes the same 25 Moderate miles. The 1,033-mile route still had the lowest *average*, simply
because it spreads those miles over more road, and it beat a route that was over 7 hours faster. The brief
also asks to balance risk with travel time. So average risks within 0.1 of each other (on the 0–4
scale) count as equal, and drive time decides. A real difference in average risk still wins.

When every route is Low the whole way, the fastest route wins and the UI says so. If even the best route has Severe or No Travel weather, a warning is shown above the
route cards.

### Heatmap

- **Grid:** points along every route, plus rows 20 miles either side, snapped to a 0.2° lattice so
  overlapping routes share points. That is at most 300 locations. Long trips get a coarser lattice.
- **Frames:** each point is scored for every hour from departure to +48 h, which gives 49 frames. Scores
  are 0–100 and are sent as `layers[metric][hour][point]`, so moving the slider only swaps one array.
- **Colour:** the score maps each band edge to level/4, so heatmap colours match the checkpoint
  colours. The "Overall" layer includes the load rules. Wind, Rain and Snow layers can be viewed on
  their own.
- **Drawing:** `leaflet.heat` *adds up* overlapping points, so a dense grid of calm readings still turns
  red. Instead, a small canvas layer (`frontend/src/map/WeatherField.js`) draws each point as a soft
  blob and combines blobs with a per-pixel *max*. A spot is only as red as the worst nearby reading.
  That grey field is then coloured with the risk palette. It repaints in about one animation frame
  (around 16 ms per slider step in headless Chromium).

## Performance notes

- **One request:** a single `POST /api/plan/` returns routes, checkpoints, scores and all 49 heatmap
  frames, so the slider never waits for the network.
- **Static layers are memoised:** route lines, checkpoints and tags are memoised, so scrubbing only
  re-renders the trucks and the heatmap canvas.
- **Caching:** routes are cached for 1 hour, geocoding for 24 hours and forecasts for 30 minutes. The
  forecast cache is **per location** and fetches whole UTC days, so re-planning with a different
  spacing, load or nearby departure time mostly reuses data.

  This matters because free Open-Meteo counts every location as one call, with limits of 600 per
  minute and 10,000 per day. A fresh plan uses around 300 locations.
- **Serving:** the frontend bundle is pre-compressed (about 100 KB gzipped) and served with immutable
  cache headers. API responses are gzipped too.

## Running it locally

You need Python 3.10+ and Node 18+.

```bash
# Backend: http://127.0.0.1:8000
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py runserver

# Frontend, in a second terminal: http://localhost:5173 (proxies /api to Django)
cd frontend
npm install
npm run dev
```

You can also run `npm run build` once. Django then serves the built app at http://127.0.0.1:8000.

### Tests

```bash
cd backend
python manage.py test trips
```

There are 47 tests, and none of them need the network. They cover:
- the risk table and its edges, and the load rules;
- polyline decoding (including a real Valhalla shape), ETAs along a route and Open-Meteo parsing
  (units and the hour-ending precipitation);
- the per-location cache, alternative-route generation and the OSRM fallback;
- route ranking, including a storm on the fastest route, the same wind with a lighter load and the
  average-risk tie;
- the heatmap grid and frames, and API validation and errors;
- the Swagger page and the OpenAPI schema.

## Deploying

The repo has a multi-stage `Dockerfile`: Node builds the frontend, then Python serves the API and the
built files with gunicorn.

- **Render:** New → Blueprint → pick the repo. `render.yaml` sets up a free Docker web service.
- **Anywhere with Docker:**
  ```bash
  docker build -t truck-routing .
  docker run -p 8000:8000 -e DJANGO_ALLOWED_HOSTS=localhost truck-routing
  ```

| Variable | Default | Notes |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | dev value | Set in production (the Render blueprint generates one) |
| `DJANGO_DEBUG` | `1` locally, `0` in Docker | |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Render's hostname is added automatically |
| `VALHALLA_URL`, `OSRM_URL`, `OPEN_METEO_URL`, `PHOTON_URL` | public servers | Point at self-hosted instances if needed |
| `API_RATE_LIMIT` | `60/min` | Per-IP limit; `/api/plan/` is limited to 20/min |

## API

All endpoints are documented in one place at **`/api/docs/`** (Swagger UI). "Try it out" there comes with
a ready Dallas → Denver example. The raw OpenAPI schema is at `/api/schema/`, and the app's side panel
links to the docs.

`POST /api/plan/`

```json
{
  "origin": { "label": "Dallas, TX", "lat": 32.7767, "lon": -96.797 },
  "destination": { "label": "Denver, CO", "lat": 39.7392, "lon": -104.9903 },
  "departure": "2026-12-04T14:00:00Z",
  "load_lb": 35000,
  "interval_mi": 25
}
```

The response contains:
- `routes`: for each route, distance, duration, arrival, `score` (miles per level, average risk,
  profile), `checkpoints` (ETA, weather, level, driver, notes), `geometry`, `rank` and `reasons`;
- `recommended`;
- `warnings`;
- `heatmap` (`start`, `points`, `layers`).

Errors come back as `{"detail": "..."}`: 400 for bad input and 502 when a provider fails.

`GET /api/geocode/?q=denver` lists places for the search box. `GET /api/health/` is the health check.

## Project layout

```
backend/
  config/            Django settings and URLs
  trips/
    risk.py          risk table, load rules, heatmap scores
    planner.py       checkpoints, scoring, ranking, heatmap grid
    geo.py           haversine, polyline decoding, interpolation
    services/        routing (Valhalla/OSRM), weather (Open-Meteo), geocoding, HTTP + caching
    views.py, serializers.py
    tests/
frontend/
  src/
    App.jsx          state and layout
    components/      form, route cards, checkpoint table, forecast slider
    map/             TripMap, the heatmap canvas layer, route geometry helpers
```

## Assumptions and limits

- **Continuous driving:** ETAs assume the truck drives without stopping. Hours-of-service breaks and fuel
  stops aren't modelled.
- **Departure window:** departure must be within the next 10 days. The forecast reaches 16 days, and
  the trip plus the 48-hour heatmap has to fit inside it.
- **Free public servers:** the routing and weather servers are free, public and rate-limited. If one of
  them is busy, the app shows a readable error instead of failing silently.
- **Hosting cold start:** the hosted demo runs on a free plan that sleeps when idle, so the first
  request can take about a minute.
- **Attribution:** weather data is by Open-Meteo.com (CC BY 4.0). The street map, map data and tiles are
  © OpenStreetMap contributors.
