"use client";

import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  BrainCircuit,
  CloudSun,
  FileUp,
  Gauge,
  LogOut,
  MapPinned,
  RefreshCw,
  ShieldCheck,
  Thermometer,
} from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import MapPanel from "@/components/MapPanel";
import {
  apiGet,
  apiPost,
  ApiError,
  CurrentUser,
  DashboardSummary,
  DashboardZone,
  ForecastRun,
  getLatestForecast,
  login,
  ModelRun,
  Region,
  requestWeatherSync,
  uploadConsumption,
  uploadZones,
  WeatherSyncRun,
} from "@/lib/api";

type View = "dashboard" | "zones" | "weather" | "imports";
type ActiveOperation = { kind: "forecast" | "weather" | "training"; runId: string };

const views: { id: View; label: string; Icon: typeof Gauge }[] = [
  { id: "dashboard", label: "Bosh sahifa", Icon: Gauge },
  { id: "zones", label: "Geozonalar", Icon: MapPinned },
  { id: "weather", label: "Ob-havo", Icon: CloudSun },
  { id: "imports", label: "Ma'lumot importi", Icon: FileUp },
];

function formatGas(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return new Intl.NumberFormat("uz-UZ", { maximumFractionDigits: digits }).format(value);
}

function todayLabel(): string {
  return new Intl.DateTimeFormat("uz-UZ", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(new Date());
}

export default function Home() {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState("");
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [regions, setRegions] = useState<Region[]>([]);
  const [forecast, setForecast] = useState<ForecastRun | null>(null);
  const [loadError, setLoadError] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [view, setView] = useState<View>("dashboard");
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(null);
  const [horizon, setHorizon] = useState<7 | 14>(14);
  const [dataKind, setDataKind] = useState<"actual" | "demo">("actual");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [zoneFile, setZoneFile] = useState<File | null>(null);
  const [regionCode, setRegionCode] = useState("");
  const [regionName, setRegionName] = useState("");
  const [importErrors, setImportErrors] = useState<{ row_number: number; message: string }[]>([]);
  const [activeOperation, setActiveOperation] = useState<ActiveOperation | null>(null);
  const [operationStatus, setOperationStatus] = useState("");

  useEffect(() => {
    const stored = window.localStorage.getItem("gas-forecast-token");
    if (stored) setToken(stored);
    setAuthChecked(true);
  }, []);

  const loadDashboard = useCallback(async (accessToken: string) => {
    const [currentUser, nextSummary, nextForecast, nextRegions] = await Promise.all([
      apiGet<CurrentUser>("/api/v1/auth/me", accessToken),
      apiGet<DashboardSummary>("/api/v1/dashboard/summary", accessToken),
      getLatestForecast(accessToken),
      apiGet<Region[]>("/api/v1/regions", accessToken),
    ]);
    setUser(currentUser);
    setSummary(nextSummary);
    setForecast(nextForecast);
    setRegions(nextRegions);
    setSelectedZoneId((current) =>
      current && nextSummary.zones.some((zone) => zone.zone_id === current)
        ? current
        : nextSummary.zones[0]?.zone_id ?? null,
    );
    setLoadError("");
  }, []);

  useEffect(() => {
    if (!token) {
      setUser(null);
      return;
    }
    let active = true;
    setBusy(true);
    setLoadError("");
    loadDashboard(token)
      .catch((error: unknown) => {
        if (!active) return;
        if (error instanceof ApiError && error.status === 401) {
          window.localStorage.removeItem("gas-forecast-token");
          setToken(null);
          setSummary(null);
          setForecast(null);
          return;
        }
        setLoadError(error instanceof Error ? error.message : "Ma'lumotni yuklab bo'lmadi");
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [token, loadDashboard]);

  useEffect(() => {
    if (!token || !activeOperation) return;
    let cancelled = false;
    let timer: ReturnType<typeof window.setTimeout> | null = null;

    async function checkOperation() {
      try {
        let status: string;
        let errorMessage: string | null = null;
        let completedForecast: ForecastRun | null = null;

        if (activeOperation.kind === "forecast") {
          completedForecast = await apiGet<ForecastRun>(
            `/api/v1/forecasts/runs/${activeOperation.runId}`,
            token,
          );
          status = completedForecast.status;
          errorMessage = completedForecast.error_message;
        } else if (activeOperation.kind === "training") {
          const run = await apiGet<ModelRun>(
            `/api/v1/models/runs/${activeOperation.runId}`,
            token,
          );
          status = run.status;
          errorMessage = run.error_message;
        } else {
          const runs = await apiGet<WeatherSyncRun[]>("/api/v1/weather/sync-runs", token);
          const run = runs.find((item) => item.id === activeOperation.runId);
          status = run?.status ?? "queued";
          errorMessage = run?.last_error ?? null;
        }

        if (cancelled) return;
        setOperationStatus(status);
        if (["succeeded", "partial", "failed"].includes(status)) {
          if (status !== "failed") {
            await loadDashboard(token);
            if (completedForecast) setForecast(completedForecast);
          }
          if (cancelled) return;
          setNotice(
            status === "failed"
              ? `Amal bajarilmadi: ${errorMessage ?? "Backend xatolik qaytardi"}`
              : `Amal yakunlandi: ${status}`,
          );
          setActiveOperation(null);
        } else {
          timer = window.setTimeout(checkOperation, 2000);
        }
      } catch (error) {
        if (cancelled) return;
        setNotice(error instanceof Error ? error.message : "Amal holatini tekshirib bo'lmadi");
        setActiveOperation(null);
      }
    }

    async function submitRegion(event: FormEvent<HTMLFormElement>) {
      event.preventDefault();
      if (!token || !isAdmin) return;
      setBusy(true);
      setNotice("");
      try {
        const region = await apiPost<Region>("/api/v1/regions", token, {
          code: regionCode,
          name: regionName,
        });
        setRegionCode("");
        setRegionName("");
        setNotice(`${region.name} hududi yaratildi (${region.code})`);
        await loadDashboard(token);
      } catch (error) {
        setNotice(error instanceof Error ? error.message : "Hudud yaratilmadi");
      } finally {
        setBusy(false);
      }
    }

    async function submitZones(event: FormEvent<HTMLFormElement>) {
      event.preventDefault();
      if (!token || !isAdmin || !zoneFile) return;
      setBusy(true);
      setNotice("");
      try {
        const result = await uploadZones(token, zoneFile);
        setZoneFile(null);
        setNotice(`${result.imported_count} ta geozona backendga import qilindi`);
        await loadDashboard(token);
      } catch (error) {
        setNotice(error instanceof Error ? error.message : "GeoJSON import qilinmadi");
      } finally {
        setBusy(false);
      }
    }

    void checkOperation();
    return () => {
      cancelled = true;
      if (timer !== null) window.clearTimeout(timer);
    };
  }, [token, activeOperation, loadDashboard]);

  const chartData = useMemo(() => {
    if (!forecast) return [];
    const daily = new Map<string, { date: string; demand: number; low: number; high: number }>();
    for (const row of forecast.forecasts) {
      const current = daily.get(row.target_date) ?? {
        date: row.target_date,
        demand: 0,
        low: 0,
        high: 0,
      };
      current.demand += row.predicted_m3;
      current.low += row.lower_m3 ?? row.predicted_m3;
      current.high += row.upper_m3 ?? row.predicted_m3;
      daily.set(row.target_date, current);
    }
    return [...daily.values()].sort((a, b) => a.date.localeCompare(b.date)).slice(0, horizon);
  }, [forecast, horizon]);

  const selectedZone = summary?.zones.find((zone) => zone.zone_id === selectedZoneId) ?? null;
  const isAdmin = user?.role === "admin";
  const rankedZones = [...(summary?.zones ?? [])]
    .filter((zone) => zone.forecast_14d_m3 !== null)
    .sort((a, b) => (b.forecast_14d_m3 ?? 0) - (a.forecast_14d_m3 ?? 0))
    .slice(0, 6);

  async function submitLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setLoginError("");
    try {
      const accessToken = await login(email, password);
      window.localStorage.setItem("gas-forecast-token", accessToken);
      setToken(accessToken);
    } catch (error) {
      setLoginError(error instanceof Error ? error.message : "Kirish amalga oshmadi");
    } finally {
      setBusy(false);
    }
  }

  function signOut() {
    window.localStorage.removeItem("gas-forecast-token");
    setToken(null);
    setUser(null);
    setSummary(null);
    setForecast(null);
    setActiveOperation(null);
  }

  async function refreshData() {
    if (!token) return;
    setBusy(true);
    try {
      await loadDashboard(token);
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : "Ma'lumotni yangilab bo'lmadi");
    } finally {
      setBusy(false);
    }
  }

  async function createForecast() {
    if (!token || !isAdmin || activeOperation) return;
    setBusy(true);
    setNotice("");
    try {
      const result = await apiPost<{ run_id: string; status: string }>(
        "/api/v1/forecasts",
        token,
        { horizon_days: 14 },
      );
      setActiveOperation({ kind: "forecast", runId: result.run_id });
      setOperationStatus(result.status);
      setNotice("14 kunlik forecast bajarilmoqda");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Forecast boshlanmadi");
    } finally {
      setBusy(false);
    }
  }

  async function syncWeather() {
    if (!token || !isAdmin || activeOperation) return;
    setBusy(true);
    setNotice("");
    try {
      const result = await requestWeatherSync(token);
      setActiveOperation({ kind: "weather", runId: result.sync_run_id });
      setOperationStatus(result.status);
      setNotice("Open-Meteo ob-havo sinxronizatsiyasi bajarilmoqda");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Ob-havo sync boshlanmadi");
    } finally {
      setBusy(false);
    }
  }

  async function trainModel() {
    if (!token || !isAdmin || activeOperation) return;
    setBusy(true);
    setNotice("");
    try {
      const result = await apiPost<{ run_id: string; status: string }>(
        "/api/v1/models/train",
        token,
        { zone_id: selectedZoneId },
      );
      setActiveOperation({ kind: "training", runId: result.run_id });
      setOperationStatus(result.status);
      setNotice("Model o'qitish jarayoni boshlandi");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Model o'qitish boshlanmadi");
    } finally {
      setBusy(false);
    }
  }

  async function submitImport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token || !selectedFile) return;
    setBusy(true);
    setNotice("");
    setImportErrors([]);
    try {
      const result = await uploadConsumption(token, selectedFile, dataKind);
      setNotice(
        `Import ${result.status}: ${result.rows_imported}/${result.rows_total} qator qabul qilindi, ${result.rows_rejected} xato.`,
      );
      setSelectedFile(null);
      setImportErrors(result.errors);
      await loadDashboard(token);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Fayl import qilinmadi");
    } finally {
      setBusy(false);
    }
  }

  if (!authChecked) return <main className="login-shell"><div className="loading-line" /></main>;

  if (!token) {
    return (
      <main className="login-shell">
        <form className="login-panel" onSubmit={submitLogin}>
          <div className="brand-mark"><Activity size={19} /></div>
          <div className="eyebrow" style={{ marginTop: 18 }}>AI GAS FORECAST</div>
          <h1>Tizimga kirish</h1>
          <p>Viloyatlar bo'yicha gaz iste'moli va talab forecast’larini kuzating.</p>
          <label htmlFor="email">Elektron pochta</label>
          <input
            id="email"
            className="text-input"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
          <label htmlFor="password">Parol</label>
          <input
            id="password"
            className="text-input"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          {loginError && <div className="error-message">{loginError}</div>}
          <button className="primary-button" type="submit" disabled={busy}>
            {busy ? "Tekshirilmoqda…" : "Kirish"}
          </button>
        </form>
      </main>
    );
  }

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Activity size={19} /></div>
          <div><div className="brand-name">Gas Forecast</div><div className="brand-caption">UZBEKISTAN · DEMAND</div></div>
        </div>
        <div className="nav-label">Monitoring</div>
        {views.map(({ id, label, Icon }) => (
          <button key={id} className={`nav-button ${view === id ? "active" : ""}`} onClick={() => setView(id)}>
            <Icon size={16} strokeWidth={1.8} />{label}
          </button>
        ))}
        <div className="sidebar-foot">Ma'lumotlar faqat yuklangan real kuzatuvlardan olinadi. Demo yozuvlar alohida belgilanadi.</div>
      </aside>

      <section className="main-area">
        <header className="topbar">
          <div><div className="eyebrow">O'zbekiston · gaz ta'minoti</div><h1 className="page-title">Talab monitoringi</h1></div>
          <div className="topbar-actions">
            <div className="date-stamp">{user?.email} · {isAdmin ? "Administrator" : "Foydalanuvchi"}</div>
            <button className="icon-button" title="Ma'lumotlarni yangilash" aria-label="Ma'lumotlarni yangilash" onClick={refreshData} disabled={busy}><RefreshCw size={16} /></button>
            <div className="date-stamp">{todayLabel()}</div>
            <button className="icon-button" title="Tizimdan chiqish" aria-label="Tizimdan chiqish" onClick={signOut}><LogOut size={16} /></button>
          </div>
        </header>
        <nav className="mobile-nav">
          {views.map(({ id, label, Icon }) => (
            <button key={id} className={`nav-button ${view === id ? "active" : ""}`} onClick={() => setView(id)}><Icon size={15} />{label}</button>
          ))}
        </nav>
        {busy && <div className="loading-line" />}
        {loadError && <div className="error-message">API bilan bog'lanib bo'lmadi: {loadError}</div>}
        {notice && <div className="status-line"><ShieldCheck size={15} />{notice}</div>}
        {activeOperation && <div className="status-line">Backend ish holati: {operationStatus || "queued"} · ID: {activeOperation.runId}</div>}

        <div className="content">
          <div className="section-head">
            <div><h2>Umumiy ko'rsatkichlar</h2><p className="section-subtitle">{summary?.latest_actual_date ? `Oxirgi real kuzatuv: ${summary.latest_actual_date}` : "Hali real iste'mol yozuvlari yuklanmagan"}</p></div>
            {isAdmin && <div className="form-row">
              <button className="primary-button" onClick={trainModel} disabled={busy || !!activeOperation}><BrainCircuit size={15} />Modelni o'qitish</button>
              <button className="primary-button" onClick={createForecast} disabled={busy || !!activeOperation}><ArrowUpRight size={15} />14 kunlik forecast</button>
            </div>}
          </div>

          <div className="kpi-grid">
            <div className="kpi"><div className="kpi-label">Oxirgi kun iste'moli</div><div className="kpi-value">{formatGas(summary?.total_actual_m3)}<span className="kpi-unit">m³</span></div><div className="kpi-note">Har zona bo'yicha oxirgi real qiymat</div></div>
            <div className="kpi"><div className="kpi-label">Ertangi forecast</div><div className="kpi-value">{formatGas(summary?.tomorrow_total_m3)}<span className="kpi-unit">m³</span></div><div className="kpi-note">Faol zonalar yig'indisi</div></div>
            <div className="kpi"><div className="kpi-label">7 kunlik talab</div><div className="kpi-value">{formatGas(summary?.forecast_7d_total_m3)}<span className="kpi-unit">m³</span></div><div className="kpi-note">Kunlik prognozlar yig'indisi</div></div>
            <div className="kpi"><div className="kpi-label">14 kunlik talab</div><div className="kpi-value">{formatGas(summary?.forecast_14d_total_m3)}<span className="kpi-unit">m³</span></div><div className="kpi-note">Model test MAE: {formatGas(summary?.model_accuracy_mae, 1)} m³</div></div>
          </div>

          {summary?.data_status === "no_actual_data" && (
            <div className="warning-strip"><AlertTriangle size={15} />Hozircha real ma'lumot mavjud emas. Fayl import qiling; tizim demo raqamlarni real sifatida ko'rsatmaydi.</div>
          )}

          <div className="work-grid">
            <section className="map-panel">
              <div className="map-heading">
                <div><h2>Gaz ta'minoti geozonalari</h2><p>Zona tanlang va ko'rsatkichlarni ko'ring</p></div>
                <div className="legend">
                  <span className="legend-item"><i className="legend-dot" style={{ background: "var(--leaf)" }} />Me'yor</span>
                  <span className="legend-item"><i className="legend-dot" style={{ background: "var(--amber)" }} />Talab oshishi</span>
                  <span className="legend-item"><i className="legend-dot" style={{ background: "var(--coral)" }} />Yuqori</span>
                </div>
              </div>
              <MapPanel zones={summary?.zones ?? []} selectedZoneId={selectedZoneId} onSelect={setSelectedZoneId} />
            </section>

            <aside className="zone-rail">
              <section className="rail-panel">
                <h3 className="rail-title">Eng yuqori talab</h3>
                {rankedZones.length ? <div className="zone-list">{rankedZones.map((zone) => <ZoneRow key={zone.zone_id} zone={zone} onSelect={setSelectedZoneId} />)}</div> : <div className="status-line">Forecast mavjud emas</div>}
              </section>
              <section className="rail-panel">
                <h3 className="rail-title">Tanlangan zona <MapPinned size={15} /></h3>
                {selectedZone ? <>
                  <div className="eyebrow">{selectedZone.code}</div>
                  <div className="section-title" style={{ marginTop: 4 }}>{selectedZone.name}</div>
                  <div className="status-line"><Thermometer size={14} />Harorat: {selectedZone.temperature_mean_c === null ? "—" : `${formatGas(selectedZone.temperature_mean_c, 1)} °C`}</div>
                  <div className="status-line"><Activity size={14} />Ertangi talab: {formatGas(selectedZone.tomorrow_forecast_m3)} m³</div>
                  <div className="status-line"><AlertTriangle size={14} />Xavf: {riskLabel(selectedZone.risk_level)}{selectedZone.risk_basis === "estimated_demand_only" ? " · taxmin" : ""}</div>
                  <div className="status-line">14 kun: {formatGas(selectedZone.forecast_14d_m3)} m³</div>
                </> : <div className="status-line">Xaritada zona tanlang</div>}
              </section>
            </aside>
          </div>

          <div className="lower-grid">
            <section className="chart-panel">
              <div className="chart-header">
                <div><h2 className="chart-title">Kunlik talab prognozi</h2><p className="chart-note">Barcha faol zonalar yig'indisi · m³</p></div>
                <div className="mode-switch" aria-label="Forecast davri">
                  <button className={horizon === 7 ? "active" : ""} onClick={() => setHorizon(7)}>7 kun</button>
                  <button className={horizon === 14 ? "active" : ""} onClick={() => setHorizon(14)}>14 kun</button>
                </div>
              </div>
              {chartData.length ? <ResponsiveContainer width="100%" height={260}>
                <LineChart data={chartData} margin={{ top: 16, right: 12, bottom: 4, left: 0 }}>
                  <CartesianGrid stroke="#e8eeea" vertical={false} />
                  <XAxis dataKey="date" tickFormatter={(value: string) => value.slice(5)} tick={{ fill: "#687571", fontSize: 10 }} axisLine={false} tickLine={false} />
                  <YAxis width={55} tickFormatter={(value: number) => formatGas(value)} tick={{ fill: "#687571", fontSize: 10 }} axisLine={false} tickLine={false} />
                  <Tooltip formatter={(value) => [`${formatGas(Number(value))} m³`, "Talab"]} labelFormatter={(label) => `Sana: ${label}`} />
                  <Line type="monotone" dataKey="demand" stroke="#23634f" strokeWidth={2.5} dot={{ r: 3, fill: "#23634f" }} activeDot={{ r: 5 }} />
                </LineChart>
              </ResponsiveContainer> : <div className="chart-empty">Forecast yaratilgach kunlik qator ko'rinadi</div>}
            </section>

            {view === "zones" ? <section className="data-panel">
              <h3>Geozonalarni backendga kiritish</h3>
              <p>Avval hudud yarating, so'ng shu kodga mos GeoJSON FeatureCollection import qiling. Zona yaratilganda ob-havo nuqtalari avtomatik hosil qilinadi.</p>
              {isAdmin ? <>
                <form onSubmit={submitRegion}>
                  <label htmlFor="region-code" className="eyebrow">Hudud kodi</label>
                  <input id="region-code" className="text-input" required minLength={2} maxLength={32} value={regionCode} onChange={(event) => setRegionCode(event.target.value)} placeholder="TOSHKENT" />
                  <label htmlFor="region-name" className="eyebrow" style={{ display: "block", marginTop: 10 }}>Hudud nomi</label>
                  <input id="region-name" className="text-input" required minLength={2} maxLength={160} value={regionName} onChange={(event) => setRegionName(event.target.value)} placeholder="Toshkent shahri" />
                  <button className="primary-button" type="submit" disabled={busy} style={{ width: "100%", marginTop: 12 }}>Hudud yaratish</button>
                </form>
                <div className="status-line">Mavjud region_code: {regions.length ? regions.map((region) => region.code).join(", ") : "hali hudud yo'q"}</div>
                <form onSubmit={submitZones}>
                  <label htmlFor="zone-file" className="eyebrow">GeoJSON geozonalar</label>
                  <input id="zone-file" className="file-input" type="file" accept=".geojson,.json,application/geo+json,application/json" onChange={(event) => setZoneFile(event.target.files?.[0] ?? null)} />
                  <button className="primary-button" type="submit" disabled={busy || !zoneFile} style={{ width: "100%", marginTop: 12 }}>Geozonalarni import qilish</button>
                </form>
              </> : <p>Geozona va hududlarni boshqarish administrator huquqini talab qiladi.</p>}
            </section> : view === "imports" ? <div>
              {isAdmin ? <ImportPanel dataKind={dataKind} setDataKind={setDataKind} selectedFile={selectedFile} setSelectedFile={setSelectedFile} busy={busy} onSubmit={submitImport} /> : <section className="data-panel"><h3>Import uchun ruxsat kerak</h3><p>Iste'mol ma'lumotlarini faqat administrator import qilishi mumkin.</p></section>}
              {!!importErrors.length && <div className="error-message">{importErrors.slice(0, 5).map((item) => <div key={`${item.row_number}-${item.message}`}>Qator {item.row_number}: {item.message}</div>)}</div>}
            </div> : <section className="data-panel">
              <div className="chart-header"><div><h3>{view === "weather" ? "Ob-havo yangilanishi" : "Ma'lumot manbasi"}</h3><p>Sinxronizatsiya va provenance</p></div>{view === "weather" ? <CloudSun size={18} color="var(--forest)" /> : <ShieldCheck size={18} color="var(--forest)" />}</div>
              <div className="status-line"><span>Open-Meteo forecast</span><span style={{ marginLeft: "auto" }}>14 kun</span></div>
              <div className="status-line"><span>Geozona sample nuqtalari</span><span style={{ marginLeft: "auto" }}>{summary?.zones.length ? "faol" : "kutilmoqda"}</span></div>
              <div className="status-line"><span>Ma'lumot holati</span><span style={{ marginLeft: "auto" }}>{summary?.data_status === "available" ? "real kuzatuv" : "ma'lumot kutilmoqda"}</span></div>
              {isAdmin ? <button className="primary-button" style={{ width: "100%", marginTop: 13 }} onClick={syncWeather} disabled={busy || !!activeOperation}><RefreshCw size={14} />Ob-havoni yangilash</button> : <p>Ob-havo sinxronizatsiyasi administrator huquqini talab qiladi.</p>}
              {summary?.data_status === "no_actual_data" && <p>Demo yoki real ma'lumot tanlovi import vaqtida belgilanadi.</p>}
            </section>}
          </div>
        </div>
      </section>
    </main>
  );
}

function riskLabel(risk: string): string {
  if (risk === "high") return "Yuqori";
  if (risk === "elevated") return "Oshishi kutilmoqda";
  if (risk === "normal") return "Me'yorida";
  return "Ma'lumot yetarli emas";
}

function ZoneRow({ zone, onSelect }: { zone: DashboardZone; onSelect: (id: string) => void }) {
  return (
    <button className="zone-row" onClick={() => onSelect(zone.zone_id)} style={{ width: "100%", border: 0, background: "transparent", textAlign: "left" }}>
      <i className={`zone-status ${zone.risk_level}`} />
      <span><span className="zone-name">{zone.name}</span><span className="zone-meta">{zone.code} · {riskLabel(zone.risk_level)}</span></span>
      <span className="zone-value">{formatGas(zone.forecast_14d_m3)}<span className="zone-meta"> m³</span></span>
    </button>
  );
}

function ImportPanel({
  dataKind,
  setDataKind,
  selectedFile,
  setSelectedFile,
  busy,
  onSubmit,
}: {
  dataKind: "actual" | "demo";
  setDataKind: (value: "actual" | "demo") => void;
  selectedFile: File | null;
  setSelectedFile: (value: File | null) => void;
  busy: boolean;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
}) {
  return (
    <form className="data-panel" onSubmit={onSubmit}>
      <h3>Iste'mol ma'lumotini yuklash</h3>
      <p>CSV yoki XLSX. Zona kodi, sana va umumiy iste'mol ustunlari tekshiriladi.</p>
      <label htmlFor="data-kind" className="eyebrow">Yozuv turi</label>
      <select id="data-kind" className="select-input" value={dataKind} onChange={(event) => setDataKind(event.target.value as "actual" | "demo")}>
        <option value="actual">Real kuzatuv</option>
        <option value="demo">Demo ma'lumot</option>
      </select>
      <label htmlFor="consumption-file" className="eyebrow" style={{ display: "block", marginTop: 13 }}>Fayl</label>
      <input id="consumption-file" className="file-input" type="file" accept=".csv,.xlsx,.xlsm" onChange={(event) => setSelectedFile(event.target.files?.[0] ?? null)} />
      <button className="primary-button" type="submit" disabled={busy || !selectedFile} style={{ width: "100%", marginTop: 14 }}><FileUp size={15} />Import qilish</button>
    </form>
  );
}