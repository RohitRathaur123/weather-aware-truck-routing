import { RISK, formatAvgRisk, formatEta, weatherName } from "../utils/format.js";

export default function RouteDetails({ route, onFocusCheckpoint }) {
  return (
    <section className="details">
      <h3>Route {route.label} checkpoints</h3>
      {route.reasons && (
        <ul className="reasons">
          {route.reasons.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      )}
      <p className="muted small">
        Average risk {formatAvgRisk(route.score.average_risk)} · weather is read at each checkpoint for the time the truck gets there.
      </p>

      <div className="table-wrap">
        <table className="checkpoints">
          <thead>
            <tr>
              <th>Mile</th>
              <th>ETA</th>
              <th>Wind</th>
              <th>Rain</th>
              <th>Snow</th>
              <th>Risk</th>
            </tr>
          </thead>
          <tbody>
            {route.checkpoints.map((c) => (
              <tr key={c.mile} onClick={() => onFocusCheckpoint(c)} title={weatherName(c.weather_code)}>
                <td>{Math.round(c.mile)}</td>
                <td>{formatEta(c.eta)}</td>
                <td>{Math.round(c.wind_mph)} <small>mph</small></td>
                <td>{c.rain_in.toFixed(2)}</td>
                <td>{c.snow_in.toFixed(2)}</td>
                <td>
                  <span className="pill" style={{ background: RISK[c.level].color }}>
                    {RISK[c.level].name}
                  </span>
                  {c.level > 0 && <small className="driver"> {c.driver}</small>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">Rain and snow in inches per hour. Click a row to find it on the map.</p>
    </section>
  );
}
