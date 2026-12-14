export const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export type CurrentUser = {
  id: string;
  email: string;
  role: "admin" | "user";
  is_active: boolean;
};

export type Region = {
  id: string;
  code: string;
  name: string;
  is_active: boolean;
};

export type DistrictCatalog = {
  code: string;
  name: string;
  boundary: GeoJSON.Polygon | GeoJSON.MultiPolygon;
};

export type RegionCatalog = {
  code: string;
  name: string;
  districts: DistrictCatalog[];
};

export type UzbekistanAreaCatalog = {
  source: string;
  license: string;
  source_url: string;
  regions: RegionCatalog[];
};

export type SelectedZone = {
  id: string;
  code: string;
  name: string;
  region_id: string;
  district_id: string | null;
  boundary: GeoJSON.Geometry;
  is_active: boolean;
};

export type SelectedAreaResult = {
  zone: SelectedZone;
  actual_consumption_rows: number;
};

export type DashboardZone = {
  zone_id: string;
  code: string;
  name: string;
  region_id: string;
  boundary: GeoJSON.Geometry;
  current_consumption_m3: number | null;
  tomorrow_forecast_m3: number | null;
  forecast_7d_m3: number | null;
  forecast_14d_m3: number | null;
  demand_change_pct: number | null;
  risk_level: "normal" | "elevated" | "high" | "unknown";
  risk_basis: "supply_data" | "estimated_demand_only";
  temperature_mean_c: number | null;
};

export type DashboardSummary = {
  data_status: "available" | "no_actual_data";
  total_actual_m3: number | null;
  latest_actual_date: string | null;
  tomorrow_total_m3: number | null;
  forecast_7d_total_m3: number | null;
  forecast_14d_total_m3: number | null;
  model_accuracy_mae: number | null;
  zones: DashboardZone[];
};

export type ForecastRow = {
  id: string;
  zone_id: string;
  target_date: string;
  predicted_m3: number;
  lower_m3: number | null;
  upper_m3: number | null;
  demand_change_pct: number | null;
  risk_level: string;
  risk_basis: string;
  supply_capacity_m3: number | null;
  planned_supply_m3: number | null;
  estimated_shortfall_m3: number | null;
};

export type ForecastRun = {
  id: string;
  model_id: string | null;
  horizon_days: number;
  status: string;
  generated_at: string | null;
  input_snapshot: Record<string, unknown>;
  forecasts: ForecastRow[];
  error_message: string | null;
};

export type ModelRun = {
  id: string;
  model_id: string | null;
  status: string;
  training_started_at: string | null;
  training_finished_at: string | null;
  result_summary: Record<string, unknown>;
  error_message: string | null;
  created_at: string;
};

export type WeatherSyncRun = {
  id: string;
  provider: string;
  status: string;
  attempt_count: number;
  points_requested: number;
  points_succeeded: number;
  started_at: string | null;
  finished_at: string | null;
  last_error: string | null;
  created_at: string;
};

async function decode<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body: unknown = await response.json();
      const detail =
        body && typeof body === "object" && "detail" in body ? body.detail : undefined;
      if (typeof detail === "string") {
        message = detail;
      } else if (Array.isArray(detail)) {
        message = detail
          .map((item: unknown) => {
            if (
              !item ||
              typeof item !== "object" ||
              !("msg" in item) ||
              typeof item.msg !== "string"
            ) {
              return "";
            }
            const location = "loc" in item && Array.isArray(item.loc) ? item.loc : [];
            const field = location.length ? location[location.length - 1] : null;
            return field ? `${String(field)}: ${item.msg}` : item.msg;
          })
          .filter(Boolean)
          .join("; ") || message;
      }
    } catch {
      // Keep the HTTP status when the server does not return JSON.
    }
    throw new ApiError(message, response.status);
  }
  return response.json() as Promise<T>;
}

export async function apiGet<T>(path: string, token: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  return decode<T>(response);
}

export async function apiPost<T>(path: string, token: string, body: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  return decode<T>(response);
}

export async function login(email: string, password: string): Promise<string> {
  const body = new URLSearchParams({ username: email, password });
  const response = await fetch(`${API_BASE}/api/v1/auth/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body,
  });
  const result = await decode<{ access_token: string }>(response);
  return result.access_token;
}

export async function uploadConsumption(
  token: string,
  file: File,
  dataKind: "actual" | "demo",
) {
  const form = new FormData();
  form.append("file", file);
  const response = await fetch(
    `${API_BASE}/api/v1/imports/consumption?data_kind=${dataKind}`,
    { method: "POST", headers: { Authorization: `Bearer ${token}` }, body: form },
  );
  return decode<{
    id: string;
    status: string;
    data_kind: string;
    rows_total: number;
    rows_imported: number;
    rows_rejected: number;
    errors: { row_number: number; message: string }[];
  }>(response);
}

export async function requestWeatherSync(token: string) {
  const response = await fetch(`${API_BASE}/api/v1/weather/sync`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ source_kind: "forecast" }),
  });
  return decode<{ sync_run_id: string; status: string }>(response);
}

export async function getUzbekistanAreaCatalog(
  token: string,
): Promise<UzbekistanAreaCatalog> {
  return apiGet<UzbekistanAreaCatalog>("/api/v1/regions/catalog", token);
}

export async function selectAdministrativeArea(
  token: string,
  regionCode: string,
  districtCode: string,
): Promise<SelectedAreaResult> {
  return apiPost<SelectedAreaResult>("/api/v1/zones/select-area", token, {
    region_code: regionCode,
    district_code: districtCode,
  });
}


export async function getLatestForecast(token: string): Promise<ForecastRun | null> {
  try {
    return await apiGet<ForecastRun>("/api/v1/forecasts/latest?horizon_days=14", token);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}