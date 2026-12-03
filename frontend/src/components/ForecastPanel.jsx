import { useEffect } from "react";
import { formatDateTime } from "../utils/format.js";

const METRICS = [
  ["overall", "Overall risk"],
  ["wind", "Wind"],
  ["rain", "Rain"],
  ["snow", "Snow"],
];

export default function ForecastPanel({ start, hours, hour, setHour, metric, setMetric, playing, setPlaying, visible, setVisible }) {
  // Step one hour roughly every 400 ms while playing, looping at the end.
  useEffect(() => {
    if (!playing) return;
    const id = setInterval(() => setHour((h) => (h + 1) % hours), 400);
    return () => clearInterval(id);
  }, [playing, hours, setHour]);

  const at = new Date(new Date(start).getTime() + hour * 3600_000);

  return (
    <div className="forecast-panel">
      <div className="forecast-top">
        <button
          className="icon-btn"
          onClick={() => setPlaying(!playing)}
          aria-label={playing ? "Pause forecast animation" : "Play forecast animation"}
        >
          {playing ? "❚❚" : "▶"}
        </button>
        <div className="forecast-time">
          <strong>+{hour} h</strong> <span>{formatDateTime(at)}</span>
        </div>
        <select value={metric} onChange={(e) => setMetric(e.target.value)} aria-label="Heatmap layer">
          {METRICS.map(([key, label]) => (
            <option key={key} value={key}>{label}</option>
          ))}
        </select>
        <label className="toggle">
          <input type="checkbox" checked={visible} onChange={(e) => setVisible(e.target.checked)} /> Heatmap
        </label>
      </div>
      <input
        type="range"
        min="0"
        max={hours - 1}
        value={hour}
        onChange={(e) => {
          setPlaying(false);
          setHour(Number(e.target.value));
        }}
        aria-label="Forecast hour after departure"
      />
      <div className="forecast-scale">
        <span>Departure</span>
        <span>+24 h</span>
        <span>+48 h</span>
      </div>
      <div className="heat-legend">
        <span>Low</span>
        <i />
        <span>No Travel</span>
      </div>
    </div>
  );
}
