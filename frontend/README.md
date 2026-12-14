# Frontend

## Next.js application

Start PostgreSQL 16+ with PostGIS and the FastAPI backend first (see `backend/README.md`).
Set `NEXT_PUBLIC_API_URL` to the FastAPI origin in `frontend/.env.local` if it is not
`http://127.0.0.1:8000`, then run:

```powershell
npm install
npm run dev
```

The dashboard opens at `http://localhost:3000`. The backend must allow that origin in
`CORS_ORIGINS` (it is the default). Sign in with an administrator account created by
`gas-forecast create-admin`.

The Geozonalar screen lets administrators select an Uzbekistan region and district; the district
boundary is loaded from the GeoBoundaries administrative-area catalog and no GeoJSON upload or
manual drawing is needed. The Ma'lumot importi screen accepts historical actual CSV/XLSX
consumption files; the Ob-havo screen fetches real weather from Open-Meteo. The dashboard can train
a model and request a 14-day forecast. A real gas-demand model requires historical actual gas
consumption; weather alone cannot provide gas-consumption labels.
Background operation status is polled from the API, and completed imports/jobs refresh the displayed
data. Model training and forecasts require sufficient actual consumption history and configured
zones; errors from the API are shown instead of filling the dashboard with demo values.
If actual gas consumption has not been imported, the dashboard displays a weather-only relative
demand index instead of fabricated cubic metres. The index is explicitly labeled and is not a
real gas-volume forecast.

## Dependency-free preview

Open `preview.html` directly in a browser to inspect the dashboard layout without starting the
Next.js toolchain. This preview is static; its map shows OpenStreetMap basemap only and does not
load private geozones or query the API.