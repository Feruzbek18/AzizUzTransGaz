# Backend API

## Requirements

- Python 3.12, 3.13, or 3.14
- PostgreSQL 16+ with PostGIS 3.x for normal operation

## Local setup

From the repository root, create `backend/.env` from `.env.example` and set a unique `JWT_SECRET_KEY`.
Create the PostgreSQL database, then apply the bootstrap schema:

```powershell
psql "$env:DATABASE_URL" -f docs/db/schema.sql
```

Install and start the API:

```powershell
python -m pip install -e "backend[dev]"
Set-Location backend
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` for the OpenAPI interface. Readiness reports unavailable until
the configured database accepts connections. There is no public account registration. Create
the first administrator once from the backend directory with `gas-forecast create-admin
--email admin@example.com`; it prompts for the password without echoing it and refuses to run
after an administrator already exists. Administrators can then provision accounts through the
protected user endpoint.

## Endpoints in this stage

- `GET /health/live` and `GET /health/ready`
- `POST /api/v1/auth/token` and `GET /api/v1/auth/me`
- `GET /api/v1/users`, `POST /api/v1/users`, `PATCH /api/v1/users/{id}/active` (admin only)
- `GET /api/v1/regions` and `POST /api/v1/regions` (write is admin-only)
- `GET /api/v1/regions/catalog` (Uzbekistan administrative boundaries from GeoBoundaries)
- `GET /api/v1/regions/{id}/districts` and `POST /api/v1/regions/{id}/districts` (write is admin-only)
- `GET /api/v1/zones`, `GET /api/v1/zones/{id}`, `POST /api/v1/zones`, `PATCH /api/v1/zones/{id}`
- `POST /api/v1/zones/select-area` (create/select a district zone from the administrative catalog)
- `GET /api/v1/zones/geojson` and `POST /api/v1/zones/geojson` (GeoJSON import is admin-only)
- `POST /api/v1/weather/sync`, `GET /api/v1/weather/sync-runs`, `GET /api/v1/weather/zones/{id}`
- `POST /api/v1/imports/consumption?data_kind=actual|demo`
- `GET /api/v1/imports` and `GET /api/v1/imports/{id}/errors` (admin only)
- `POST /api/v1/models/train`, `GET /api/v1/models`, `GET /api/v1/models/runs`
- `POST /api/v1/forecasts`, `GET /api/v1/forecasts/latest`, `GET /api/v1/forecasts/runs/{id}`
- `GET /api/v1/dashboard/summary`

Geozones use PostGIS `MultiPolygon` boundaries in EPSG:4326. GeoJSON uploads must be a
`FeatureCollection`; each feature needs `properties.code`, `properties.name`, and
`properties.region_code`, with optional `properties.district_code`. Invalid geometry, unknown
regions, and duplicate codes reject the complete upload. Zone creation and boundary replacement
generate interior weather sample points. Weather sync uses Open-Meteo forecast or archive APIs,
stores point readings and zone aggregates, and limits concurrent requests. Consumption CSV/XLSX
imports keep `actual` and `demo` records separate and return row-level validation errors. Model
training compares four scikit-learn regressors using chronological splits; forecasting is recursive
for 1, 7, 10, or 14 days. When supply capacity/plans are absent, risk is explicitly marked as
`estimated_demand_only`, not as a confirmed shortage.

The web app's region selector uses the GeoBoundaries Uzbekistan ADM1/ADM2 catalog to create a
district zone and its weather sample points; it does not require the user to upload or draw
GeoJSON. Boundary catalog availability requires an internet connection. Real gas-demand forecasts
still require historical actual consumption records for model training; weather data alone is not
gas-consumption history.
When no actual history exists, the forecast service can return a clearly labeled weather-only
relative-demand index (baseline 100), not cubic metres. This fallback is not a real gas-volume
forecast and is replaced by the trained model after at least 31 usable actual-consumption rows.

## Validation

```powershell
python -m pytest
python -m ruff check app tests
```