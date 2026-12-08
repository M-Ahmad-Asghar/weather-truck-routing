# Weather-Aware Truck Routing

**Live:** <https://weather-truck-routing-blush.vercel.app> · API docs:
<https://weather-truck-routing-blush.vercel.app/api/docs>

The app plans a US truck trip, asks TomTom for up to three truck routes, and checks the forecast
weather at the hour the truck is expected at each checkpoint. It then scores every route with
explicit wind, rain, snow and load rules, and recommends one. The map shows the routes, the
checkpoints, and a corridor weather grid you can scrub through the next 48 hours.

**Stack:** Django 5.2 with Django Ninja (typed API), React 19 with TypeScript (Vite),
TanStack Query, zod and MapLibre GL. Every external service is free and needs no credit card:
TomTom routing (free key), Open-Meteo forecasts (no key), and OpenFreeMap tiles (no key).

## What it does

1. **Trip input:** start and destination (US place search), departure in the start's local
   time, payload in lb, and a checkpoint spacing of 10, 25 or 50 mi.
2. **Routes:** TomTom `calculateRoute` with `travelMode=truck`, live traffic,
   `maxAlternatives=2`, and a progress table (distance → time along the route).
   Each route is labelled by its main highways ("via I-80 and I-35").
3. **Checkpoints:** placed at exact mile marks along each route (at most 100 per route), plus
   the destination. The ETA at each one comes from TomTom's own progress points, not from an
   average speed.
4. **Weather at ETA:** Open-Meteo hourly `wind_speed_10m`, `wind_gusts_10m`, `rain + showers` and
   `snowfall`, in mph and inches. Gusts, rain and snow use the forecast hour that ends just after
   the ETA, because they are accumulations or maxima over the preceding hour. Sustained wind uses
   the nearest hour. Points are de-duplicated, batched (≤100 per request) and cached for 1 h.
5. **Risk and recommendation:** see the rules below. The response states why a route won, and
   why the others lost.
6. **Map:** the selected route in petrol and the alternatives in grey, with time labels you can
   click. Checkpoint dots are coloured by risk and open a popup with the values. A 48-hour
   corridor grid (≤200 cells) changes colour as you move the slider. A truck marker shows where
   the truck is at the selected hour.

## Risk rules

Each condition is rated on its own, and the checkpoint takes the worst of them. Bands include
their lower bound and exclude their upper bound, except where marked.

| Level     | Wind, mph (max of sustained and gust) | Rain, in/hr      | Snow, in/hr    |
|-----------|---------------------------------------|------------------|----------------|
| Low       | < 25                                  | < 0.10           | < 0.5          |
| Moderate  | 25 – < 35                             | 0.10 – < 0.25    | 0.5 – < 1.0    |
| High      | 35 – < 45                             | 0.25 – < 0.50    | 1.0 – < 2.0    |
| Severe    | 45 – < 55                             | 0.50 – 1.00      | 2.0 – 3.0      |
| No travel | ≥ 55                                  | > 1.00           | > 3.0          |

**Load rules:**
- Wind 45–54 mph with a payload over 30,000 lb is **No travel**.
- Wind 35–44 mph with a payload over 40,000 lb is **Severe**.

**Missing data:** a checkpoint with a missing forecast is **Unknown**. It is never counted as
Low. The one exception: a known No-travel value still marks the checkpoint No travel.

**Miles and averages:** each checkpoint owns the miles from halfway back to the previous
checkpoint to halfway forward to the next one. The average risk index (Low 0 … No travel 4)
is weighted by known miles only.

**How a route is chosen:**
1. Exclude any route with No-travel miles.
2. Put routes with full forecast coverage ahead of routes with gaps.
3. Rank by fewest Severe miles, then fewest High miles, then lowest average index, then
   shortest drive time.

The result is one of four states: `PREFERRED`, `PROVISIONAL` (the best route has unknown
miles), `NO_ELIGIBLE_ROUTE` (every route has No-travel miles), or `NO_ROUTES`.

The policy is data in one file (`backend/routing_app/risk/policy.py`), and the engine is pure
functions. Both are type-checked with mypy `--strict` and covered by tests at every band edge.

## Run locally

Backend (Python 3.12):

```bash
cd backend
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # add a free TomTom key: https://developer.tomtom.com
DJANGO_DEBUG=1 python manage.py runserver 8000
```

Frontend (Node 22+):

```bash
cd frontend
npm install
npm run dev                     # http://localhost:5173, proxies /api to :8000
```

Interactive API docs: <http://localhost:8000/api/docs>.

## Tests and checks

```bash
cd backend  && python -m pytest && ruff check . && ruff format --check . && mypy routing_app
cd frontend && npm test && npm run typecheck && npm run lint
```

- The backend tests cover:
  - the policy and engine, including every band edge and the load-rule reversal;
  - geometry: checkpoints, ETA interpolation and the grid;
  - end-to-end API replays on recorded TomTom responses with synthetic weather (outage,
    partial failure, cache hit, rate limit, timeout, and validation).
- No test touches the network.
- The frontend tests cover the time-zone conversion and the map layer helpers.

## API

| Method | Path            | Purpose                                                        |
|--------|-----------------|----------------------------------------------------------------|
| POST   | `/api/plan`     | Routes, checkpoints, metrics, recommendation, 48 h grid (6/min) |
| GET    | `/api/geocode`  | US place search for the inputs (60/min)                        |
| GET    | `/api/timezone` | IANA zone at a point, so departure is entered in local time    |
| GET    | `/api/health`   | Liveness                                                       |

The response states its units in the field names (`distance_mi`, `wind_mph`, `rain_in_hr`).
All instants are UTC ISO strings, and each checkpoint carries its own IANA time zone.

## Deployment

One Vercel project (Hobby, free) with two [Services](https://vercel.com/docs/services), set up in
the root `vercel.json`: `/api/*` goes to the Django service and every other path to the Vite
build. Both share one domain, so the browser calls `/api` same-origin and needs no CORS. The only
environment variable is `TOMTOM_API_KEY`. WhiteNoise serves the Swagger UI assets under
`/api/static/`.

## Design notes

- **Stateless backend:** no database, only an in-memory cache. That fits free serverless
  hosting, and a plan never has to be stored.
- **The heatmap is a fill layer, not a WebGL heatmap.** Each grid cell carries 49 hourly levels,
  and moving the slider changes one paint expression. No data is re-uploaded, so playback stays
  smooth.
- **Contract at the boundary:** zod parses every API response, so a contract drift fails loudly
  instead of drawing wrong numbers.
- **Colour:** the risk colours are Paul Tol's colour-blind-safe palette, and every level is
  also written as text.

## Limitations

- ETAs are TomTom drive times with traffic. They do not include the required HOS breaks
  (30 min after 8 h, 10 h off after 11 h). The UI says so.
- TomTom is not given the vehicle's weight. Weight only affects the risk rules here.
- Forecasts beyond about 2–3 days are less reliable. Departure is limited to the next 7 days.
- A few short sections can be routed without truck restrictions; the response reports these as
  `non_truck_mi`.

## Attribution

Routing © TomTom · Weather data by [Open-Meteo.com](https://open-meteo.com) (CC BY 4.0) ·
Map © OpenFreeMap © OpenMapTiles © OpenStreetMap contributors.
