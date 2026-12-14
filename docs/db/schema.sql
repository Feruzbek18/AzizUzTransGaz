-- Bootstrap schema for PostgreSQL 16+ and PostGIS 3.x.
-- Requires a database role allowed to create the PostGIS extension.
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA IF NOT EXISTS gas_forecast;
SET search_path TO gas_forecast, public;

CREATE TABLE app_users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email text NOT NULL UNIQUE,
    password_hash text NOT NULL,
    role text NOT NULL CHECK (role IN ('admin', 'user')),
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE regions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    code text NOT NULL UNIQUE,
    name text NOT NULL,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE districts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    region_id uuid NOT NULL REFERENCES regions(id) ON DELETE RESTRICT,
    code text NOT NULL,
    name text NOT NULL,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (region_id, code),
    UNIQUE (id, region_id)
);

CREATE TABLE gas_zones (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    region_id uuid NOT NULL REFERENCES regions(id) ON DELETE RESTRICT,
    district_id uuid,
    code text NOT NULL UNIQUE,
    name text NOT NULL,
    boundary geometry(MultiPolygon, 4326) NOT NULL,
    center_point geometry(Point, 4326),
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (district_id, region_id) REFERENCES districts(id, region_id) ON DELETE RESTRICT,
    CHECK (ST_IsValid(boundary)),
    CHECK (center_point IS NULL OR ST_SRID(center_point) = 4326)
);
CREATE INDEX ix_gas_zones_region_id ON gas_zones(region_id);
CREATE INDEX ix_gas_zones_district_id ON gas_zones(district_id);
CREATE INDEX ix_gas_zones_boundary_gist ON gas_zones USING gist(boundary);
CREATE INDEX ix_gas_zones_center_gist ON gas_zones USING gist(center_point);

CREATE TABLE zone_statistics (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    zone_id uuid NOT NULL REFERENCES gas_zones(id) ON DELETE CASCADE,
    effective_on date NOT NULL,
    population bigint CHECK (population IS NULL OR population >= 0),
    households bigint CHECK (households IS NULL OR households >= 0),
    industrial_facilities integer CHECK (industrial_facilities IS NULL OR industrial_facilities >= 0),
    supply_capacity_m3_day numeric(18,3) CHECK (supply_capacity_m3_day IS NULL OR supply_capacity_m3_day >= 0),
    source text NOT NULL DEFAULT 'admin',
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (zone_id, effective_on)
);

CREATE TABLE weather_points (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    zone_id uuid NOT NULL REFERENCES gas_zones(id) ON DELETE CASCADE,
    code text NOT NULL,
    location geometry(Point, 4326) NOT NULL,
    weight numeric(10,6) NOT NULL DEFAULT 1 CHECK (weight > 0),
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (zone_id, code),
    CHECK (ST_X(location) BETWEEN -180 AND 180 AND ST_Y(location) BETWEEN -90 AND 90)
);
CREATE INDEX ix_weather_points_location_gist ON weather_points USING gist(location);
CREATE INDEX ix_weather_points_zone_active ON weather_points(zone_id, is_active);

CREATE TABLE weather_sync_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    provider text NOT NULL DEFAULT 'open-meteo',
    requested_for_date date,
    status text NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'partial', 'failed')),
    attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    points_requested integer NOT NULL DEFAULT 0 CHECK (points_requested >= 0),
    points_succeeded integer NOT NULL DEFAULT 0 CHECK (points_succeeded >= 0),
    started_at timestamptz,
    finished_at timestamptz,
    last_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (finished_at IS NULL OR started_at IS NULL OR finished_at >= started_at)
);

CREATE TABLE weather_observations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    weather_point_id uuid NOT NULL REFERENCES weather_points(id) ON DELETE CASCADE,
    sync_run_id uuid REFERENCES weather_sync_runs(id) ON DELETE SET NULL,
    target_date date NOT NULL,
    source_kind text NOT NULL CHECK (source_kind IN ('forecast', 'archive', 'historical')),
    forecast_issued_at timestamptz,
    fetched_at timestamptz NOT NULL,
    temperature_mean_c numeric(7,3),
    temperature_min_c numeric(7,3),
    temperature_max_c numeric(7,3),
    wind_speed_max_ms numeric(7,3),
    relative_humidity_mean_pct numeric(6,3) CHECK (relative_humidity_mean_pct IS NULL OR relative_humidity_mean_pct BETWEEN 0 AND 100),
    precipitation_sum_mm numeric(9,3) CHECK (precipitation_sum_mm IS NULL OR precipitation_sum_mm >= 0),
    pressure_mean_hpa numeric(8,3),
    raw_payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    CHECK ((source_kind = 'forecast' AND forecast_issued_at IS NOT NULL) OR (source_kind <> 'forecast' AND forecast_issued_at IS NULL)),
    CHECK (temperature_min_c IS NULL OR temperature_max_c IS NULL OR temperature_min_c <= temperature_max_c),
    UNIQUE (weather_point_id, target_date, source_kind, fetched_at)
);
CREATE INDEX ix_weather_observations_point_date ON weather_observations(weather_point_id, target_date DESC);
CREATE INDEX ix_weather_observations_sync_run ON weather_observations(sync_run_id);

CREATE TABLE zone_weather_daily (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    zone_id uuid NOT NULL REFERENCES gas_zones(id) ON DELETE CASCADE,
    target_date date NOT NULL,
    source_kind text NOT NULL CHECK (source_kind IN ('forecast', 'archive', 'historical')),
    forecast_issued_at timestamptz,
    fetched_at timestamptz NOT NULL,
    point_count integer NOT NULL CHECK (point_count > 0),
    temperature_mean_c numeric(7,3),
    temperature_min_c numeric(7,3),
    temperature_max_c numeric(7,3),
    wind_speed_mean_ms numeric(7,3),
    relative_humidity_mean_pct numeric(6,3) CHECK (relative_humidity_mean_pct IS NULL OR relative_humidity_mean_pct BETWEEN 0 AND 100),
    precipitation_mean_mm numeric(9,3) CHECK (precipitation_mean_mm IS NULL OR precipitation_mean_mm >= 0),
    pressure_mean_hpa numeric(8,3),
    aggregation_method text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((source_kind = 'forecast' AND forecast_issued_at IS NOT NULL) OR (source_kind <> 'forecast' AND forecast_issued_at IS NULL)),
    CHECK (temperature_min_c IS NULL OR temperature_max_c IS NULL OR temperature_min_c <= temperature_max_c),
    UNIQUE (zone_id, target_date, source_kind, fetched_at)
);
CREATE INDEX ix_zone_weather_daily_zone_date ON zone_weather_daily(zone_id, target_date DESC);

CREATE TABLE consumption_imports (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    uploaded_by uuid NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    original_filename text NOT NULL,
    storage_key text NOT NULL,
    file_sha256 char(64),
    status text NOT NULL CHECK (status IN ('queued', 'validating', 'completed', 'completed_with_errors', 'failed')),
    rows_total integer NOT NULL DEFAULT 0 CHECK (rows_total >= 0),
    rows_imported integer NOT NULL DEFAULT 0 CHECK (rows_imported >= 0),
    rows_rejected integer NOT NULL DEFAULT 0 CHECK (rows_rejected >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    CHECK (rows_imported + rows_rejected <= rows_total)
);

CREATE TABLE consumption_import_errors (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    import_id uuid NOT NULL REFERENCES consumption_imports(id) ON DELETE CASCADE,
    row_number integer NOT NULL CHECK (row_number > 0),
    error_code text NOT NULL,
    message text NOT NULL,
    row_payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_consumption_import_errors_batch_row ON consumption_import_errors(import_id, row_number);

CREATE TABLE daily_consumption (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    zone_id uuid NOT NULL REFERENCES gas_zones(id) ON DELETE RESTRICT,
    import_id uuid REFERENCES consumption_imports(id) ON DELETE SET NULL,
    consumption_date date NOT NULL,
    data_kind text NOT NULL CHECK (data_kind IN ('actual', 'demo')),
    household_m3 numeric(18,3) CHECK (household_m3 IS NULL OR household_m3 >= 0),
    industrial_m3 numeric(18,3) CHECK (industrial_m3 IS NULL OR industrial_m3 >= 0),
    commercial_m3 numeric(18,3) CHECK (commercial_m3 IS NULL OR commercial_m3 >= 0),
    total_m3 numeric(18,3) NOT NULL CHECK (total_m3 >= 0),
    source_label text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (zone_id, consumption_date, data_kind)
);
CREATE INDEX ix_daily_consumption_date_zone ON daily_consumption(consumption_date, zone_id);
CREATE INDEX ix_daily_consumption_zone_date ON daily_consumption(zone_id, consumption_date DESC);

CREATE TABLE holidays (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    region_id uuid REFERENCES regions(id) ON DELETE CASCADE,
    holiday_date date NOT NULL,
    name text NOT NULL,
    is_working_day_override boolean NOT NULL DEFAULT false,
    source text NOT NULL DEFAULT 'admin',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_holidays_date_region ON holidays(holiday_date, region_id);

CREATE TABLE planned_supply (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    zone_id uuid NOT NULL REFERENCES gas_zones(id) ON DELETE CASCADE,
    supply_date date NOT NULL,
    planned_m3 numeric(18,3) NOT NULL CHECK (planned_m3 >= 0),
    source text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (zone_id, supply_date, source)
);
CREATE INDEX ix_planned_supply_zone_date ON planned_supply(zone_id, supply_date);

CREATE TABLE ml_models (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    zone_id uuid REFERENCES gas_zones(id) ON DELETE RESTRICT,
    name text NOT NULL,
    version text NOT NULL,
    algorithm text NOT NULL CHECK (algorithm IN ('linear_regression', 'random_forest', 'gradient_boosting', 'hist_gradient_boosting')),
    artifact_uri text NOT NULL,
    training_started_on date,
    training_ended_on date,
    feature_schema_version text NOT NULL,
    is_active boolean NOT NULL DEFAULT false,
    trained_at timestamptz NOT NULL DEFAULT now(),
    CHECK (training_started_on IS NULL OR training_ended_on IS NULL OR training_started_on <= training_ended_on)
);
CREATE UNIQUE INDEX uq_global_model_version ON ml_models(name, version) WHERE zone_id IS NULL;
CREATE UNIQUE INDEX uq_zone_model_version ON ml_models(zone_id, name, version) WHERE zone_id IS NOT NULL;
CREATE UNIQUE INDEX uq_active_global_model ON ml_models(name) WHERE zone_id IS NULL AND is_active;
CREATE UNIQUE INDEX uq_active_zone_model ON ml_models(zone_id, name) WHERE zone_id IS NOT NULL AND is_active;

CREATE TABLE model_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    requested_by uuid REFERENCES app_users(id) ON DELETE SET NULL,
    model_id uuid REFERENCES ml_models(id) ON DELETE SET NULL,
    status text NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    training_started_at timestamptz,
    training_finished_at timestamptz,
    configuration jsonb NOT NULL DEFAULT '{}'::jsonb,
    result_summary jsonb NOT NULL DEFAULT '{}'::jsonb,
    error_message text,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (training_finished_at IS NULL OR training_started_at IS NULL OR training_finished_at >= training_started_at)
);

CREATE TABLE model_metrics (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    model_id uuid NOT NULL REFERENCES ml_models(id) ON DELETE CASCADE,
    data_split text NOT NULL CHECK (data_split IN ('train', 'validation', 'test')),
    mae numeric(18,6) CHECK (mae IS NULL OR mae >= 0),
    rmse numeric(18,6) CHECK (rmse IS NULL OR rmse >= 0),
    mape numeric(12,6) CHECK (mape IS NULL OR mape >= 0),
    sample_count integer NOT NULL CHECK (sample_count >= 0),
    evaluated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (model_id, data_split)
);

CREATE TABLE forecast_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    model_id uuid REFERENCES ml_models(id) ON DELETE SET NULL,
    requested_by uuid REFERENCES app_users(id) ON DELETE SET NULL,
    horizon_days integer NOT NULL CHECK (horizon_days IN (1, 7, 10, 14)),
    status text NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'partial', 'failed')),
    generated_at timestamptz,
    input_snapshot jsonb NOT NULL DEFAULT '{}'::jsonb,
    error_message text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_forecast_runs_generated_at ON forecast_runs(generated_at DESC);

CREATE TABLE zone_forecasts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    forecast_run_id uuid NOT NULL REFERENCES forecast_runs(id) ON DELETE CASCADE,
    zone_id uuid NOT NULL REFERENCES gas_zones(id) ON DELETE RESTRICT,
    target_date date NOT NULL,
    predicted_m3 numeric(18,3) NOT NULL CHECK (predicted_m3 >= 0),
    lower_m3 numeric(18,3) CHECK (lower_m3 IS NULL OR lower_m3 >= 0),
    upper_m3 numeric(18,3) CHECK (upper_m3 IS NULL OR upper_m3 >= 0),
    demand_change_pct numeric(10,4),
    risk_level text NOT NULL CHECK (risk_level IN ('normal', 'elevated', 'high', 'unknown')),
    risk_basis text NOT NULL CHECK (risk_basis IN ('supply_data', 'estimated_demand_only')),
    supply_capacity_m3 numeric(18,3) CHECK (supply_capacity_m3 IS NULL OR supply_capacity_m3 >= 0),
    planned_supply_m3 numeric(18,3) CHECK (planned_supply_m3 IS NULL OR planned_supply_m3 >= 0),
    estimated_shortfall_m3 numeric(18,3) CHECK (estimated_shortfall_m3 IS NULL OR estimated_shortfall_m3 >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (forecast_run_id, zone_id, target_date),
    CHECK ((lower_m3 IS NULL OR lower_m3 <= predicted_m3) AND (upper_m3 IS NULL OR upper_m3 >= predicted_m3)),
    CHECK (risk_basis <> 'supply_data' OR supply_capacity_m3 IS NOT NULL OR planned_supply_m3 IS NOT NULL)
);
CREATE INDEX ix_zone_forecasts_zone_date ON zone_forecasts(zone_id, target_date);

CREATE TABLE audit_logs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_user_id uuid REFERENCES app_users(id) ON DELETE SET NULL,
    action text NOT NULL,
    resource_type text NOT NULL,
    resource_id uuid,
    ip_address inet,
    details jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_audit_logs_actor_created ON audit_logs(actor_user_id, created_at DESC);
CREATE INDEX ix_audit_logs_resource ON audit_logs(resource_type, resource_id, created_at DESC);