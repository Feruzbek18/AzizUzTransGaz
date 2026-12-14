# AI Gas Forecast: Database ER Diagram

Target: PostgreSQL 16+ with PostGIS 3.x. Bootstrap DDL: `docs/db/schema.sql`.

```mermaid
erDiagram
    APP_USERS ||--o{ CONSUMPTION_IMPORTS : uploads
    APP_USERS ||--o{ MODEL_RUNS : requests
    APP_USERS ||--o{ FORECAST_RUNS : requests
    APP_USERS ||--o{ AUDIT_LOGS : generates
    REGIONS ||--o{ DISTRICTS : contains
    REGIONS ||--o{ GAS_ZONES : contains
    DISTRICTS o|--o{ GAS_ZONES : subdivides
    REGIONS o|--o{ HOLIDAYS : scopes
    GAS_ZONES ||--o{ ZONE_STATISTICS : snapshots
    GAS_ZONES ||--o{ WEATHER_POINTS : samples
    WEATHER_POINTS ||--o{ WEATHER_OBSERVATIONS : records
    GAS_ZONES ||--o{ ZONE_WEATHER_DAILY : aggregates
    WEATHER_SYNC_RUNS o|--o{ WEATHER_OBSERVATIONS : fetches
    CONSUMPTION_IMPORTS ||--o{ CONSUMPTION_IMPORT_ERRORS : reports
    GAS_ZONES ||--o{ DAILY_CONSUMPTION : measures
    CONSUMPTION_IMPORTS o|--o{ DAILY_CONSUMPTION : imports
    GAS_ZONES ||--o{ PLANNED_SUPPLY : schedules
    GAS_ZONES o|--o{ ML_MODELS : trains_for
    ML_MODELS ||--o{ MODEL_METRICS : evaluates
    MODEL_RUNS o|--o| ML_MODELS : registers
    ML_MODELS o|--o{ FORECAST_RUNS : powers
    FORECAST_RUNS ||--|{ ZONE_FORECASTS : contains
    GAS_ZONES ||--o{ ZONE_FORECASTS : predicts

    APP_USERS {
        uuid id PK
        text email UK
        text role
        boolean is_active
    }
    REGIONS {
        uuid id PK
        text code UK
        text name
    }
    DISTRICTS {
        uuid id PK
        uuid region_id FK
        text code
        text name
    }
    GAS_ZONES {
        uuid id PK
        uuid region_id FK
        uuid district_id FK
        text code UK
        geometry boundary
        geometry center_point
        boolean is_active
    }
    ZONE_STATISTICS {
        uuid id PK
        uuid zone_id FK
        date effective_on
        bigint population
        bigint households
        integer industrial_facilities
        numeric supply_capacity_m3_day
    }
    WEATHER_POINTS {
        uuid id PK
        uuid zone_id FK
        text code
        geometry location
        numeric weight
    }
    WEATHER_OBSERVATIONS {
        uuid id PK
        uuid weather_point_id FK
        uuid sync_run_id FK
        date target_date
        text source_kind
        timestamptz forecast_issued_at
        timestamptz fetched_at
        numeric temperature_mean_c
        numeric precipitation_sum_mm
        jsonb raw_payload
    }
    WEATHER_SYNC_RUNS {
        uuid id PK
        text status
        timestamptz started_at
        timestamptz finished_at
        integer attempt_count
    }
    ZONE_WEATHER_DAILY {
        uuid id PK
        uuid zone_id FK
        date target_date
        text source_kind
        timestamptz fetched_at
        integer point_count
        numeric temperature_mean_c
        numeric precipitation_sum_mm
    }
    CONSUMPTION_IMPORTS {
        uuid id PK
        uuid uploaded_by FK
        text status
        text storage_key
        timestamptz created_at
    }
    CONSUMPTION_IMPORT_ERRORS {
        uuid id PK
        uuid import_id FK
        integer row_number
        text error_code
        text message
    }
    DAILY_CONSUMPTION {
        uuid id PK
        uuid zone_id FK
        uuid import_id FK
        date consumption_date
        text data_kind
        numeric total_m3
    }
    HOLIDAYS {
        uuid id PK
        uuid region_id FK
        date holiday_date
        text name
    }
    PLANNED_SUPPLY {
        uuid id PK
        uuid zone_id FK
        date supply_date
        numeric planned_m3
    }
    ML_MODELS {
        uuid id PK
        uuid zone_id FK
        text name
        text version
        text artifact_uri
        timestamptz trained_at
    }
    MODEL_METRICS {
        uuid id PK
        uuid model_id FK
        text data_split
        numeric mae
        numeric rmse
        numeric mape
    }
    MODEL_RUNS {
        uuid id PK
        uuid requested_by FK
        uuid model_id FK
        text status
        timestamptz started_at
    }
    FORECAST_RUNS {
        uuid id PK
        uuid model_id FK
        uuid requested_by FK
        integer horizon_days
        text status
        timestamptz generated_at
    }
    ZONE_FORECASTS {
        uuid id PK
        uuid forecast_run_id FK
        uuid zone_id FK
        date target_date
        numeric predicted_m3
        numeric lower_m3
        numeric upper_m3
        text risk_basis
    }
    AUDIT_LOGS {
        uuid id PK
        uuid actor_user_id FK
        text action
        text resource_type
        timestamptz created_at
    }
```

## Modeling notes

- `DAILY_CONSUMPTION.data_kind` separates `actual` from `demo`; production analytics and training must not silently mix them.
- Weather observations retain provider source, forecast issue time, fetch time, and payload so refreshes do not erase prior forecasts.
- Dated `ZONE_STATISTICS` snapshots preserve historical population, household, facility, and supply-capacity context.
- `ZONE_FORECASTS.risk_basis` differentiates supply-backed assessment from estimated-demand-only warnings.
- A global ML model has no `zone_id`; a zone-specific model does. Training selects between them based on usable history.
- GeoJSON polygons must be validated and normalized to `MultiPolygon` before insertion.