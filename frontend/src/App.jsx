import { useCallback, useEffect, useRef, useState } from "react";
import { planTrip } from "./api.js";
import TripForm from "./components/TripForm.jsx";
import RouteCard from "./components/RouteCard.jsx";
import RouteDetails from "./components/RouteDetails.jsx";
import ForecastPanel from "./components/ForecastPanel.jsx";
import TripMap from "./map/TripMap.jsx";
import { RISK, nextHourLocal } from "./utils/format.js";

const initialForm = {
  origin: null,
  destination: null,
  departure: nextHourLocal(),
  load: 35000,
  interval: 25,
};

export default function App() {
  const [form, setForm] = useState(initialForm);
  const [result, setResult] = useState(null);
  const [selected, setSelected] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [hour, setHour] = useState(0);
  const [metric, setMetric] = useState("overall");
  const [playing, setPlaying] = useState(false);
  const [heatVisible, setHeatVisible] = useState(true);
  const [focus, setFocus] = useState(null);
  const pending = useRef(null);

  const submit = useCallback(async () => {
    pending.current?.abort();
    const ctrl = new AbortController();
    pending.current = ctrl;
    setLoading(true);
    setError("");
    try {
      const data = await planTrip(
        {
          origin: form.origin,
          destination: form.destination,
          departure: new Date(form.departure).toISOString(),
          load_lb: form.load,
          interval_mi: form.interval,
        },
        ctrl.signal
      );
      setResult(data);
      setSelected(data.recommended);
      setHour(0);
      setPlaying(false);
      setFocus(null);
    } catch (e) {
      if (e.name !== "AbortError") setError(e.message);
    } finally {
      if (pending.current === ctrl) setLoading(false);
    }
  }, [form]);

  // Changing the checkpoint spacing re-scores the same trip (routes and weather are cached server-side).
  const lastInterval = useRef(form.interval);
  useEffect(() => {
    if (result && lastInterval.current !== form.interval) submit();
    lastInterval.current = form.interval;
  }, [form.interval, result, submit]);

  const selectedRoute = result?.routes.find((r) => r.label === selected);
  const ordered = result ? [...result.routes].sort((a, b) => a.rank - b.rank) : [];

  return (
    <div className="app">
      <aside className="panel">
        <header className="brand">
          <div className="logo">🚚</div>
          <div>
            <h1>Weather-Aware Truck Routing</h1>
            <p>Checks the forecast where your truck will be, when it gets there.</p>
          </div>
        </header>

        <TripForm form={form} setForm={setForm} onSubmit={submit} loading={loading} />

        {error && <div className="error" role="alert">{error}</div>}

        {result && (
          <section className="results">
            {result.warnings.map((w) => (
              <div key={w} className="warning">{w}</div>
            ))}
            <div className="results-head">
              <h2>Route options</h2>
              <span className="muted small">ranked safest first</span>
            </div>
            {ordered.map((r) => (
              <RouteCard key={r.label} route={r} selected={r.label === selected} onSelect={() => setSelected(r.label)} />
            ))}
            {selectedRoute && <RouteDetails route={selectedRoute} onFocusCheckpoint={setFocus} />}
            <p className="muted small method">
              Recommendation order: fewest No Travel miles, then Severe, then High, then lowest average risk
              (within 0.1 counts as equal), then shortest drive time.
            </p>
          </section>
        )}

        <footer className="panel-foot">
          <a href="/api/docs/" target="_blank" rel="noreferrer">API docs (Swagger) ↗</a>
        </footer>
      </aside>

      <main className="map-area">
        <TripMap
          result={result}
          selected={selected}
          onSelect={setSelected}
          hour={hour}
          metric={metric}
          heatVisible={heatVisible}
          focus={focus}
        />

        {!result && !loading && (
          <div className="map-hint">Pick an origin and destination to compare three routes.</div>
        )}
        {loading && (
          <div className="map-loading">
            <span className="spinner" /> Finding routes and sampling the forecast along each one…
          </div>
        )}

        {result && (
          <>
            <ForecastPanel
              start={result.heatmap.start}
              hours={result.heatmap.layers.overall.length}
              hour={hour}
              setHour={setHour}
              metric={metric}
              setMetric={setMetric}
              playing={playing}
              setPlaying={setPlaying}
              visible={heatVisible}
              setVisible={setHeatVisible}
            />
            <div className="map-legend">
              {RISK.map((r) => (
                <span key={r.name}>
                  <i style={{ background: r.color }} />
                  {r.name}
                </span>
              ))}
            </div>
          </>
        )}
      </main>
    </div>
  );
}
