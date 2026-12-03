import { RISK, formatDuration, formatEta, formatMiles } from "../utils/format.js";
import RiskStrip from "./RiskStrip.jsx";

export default function RouteCard({ route, selected, onSelect }) {
  const { score } = route;
  const worst = RISK[score.worst_level];
  const [, moderate, high, severe, noTravel] = score.miles_by_level;

  return (
    <button className={`route-card ${selected ? "selected" : ""}`} onClick={onSelect} aria-pressed={selected}>
      <div className="route-card-head">
        <span className="route-label">Route {route.label}</span>
        {route.recommended && <span className="badge">Recommended</span>}
        <span className="worst" style={{ color: worst.color }}>
          ● Worst: {worst.name}
        </span>
      </div>

      <div className="route-stats">
        <div><strong>{formatDuration(route.duration_s)}</strong><small>drive time</small></div>
        <div><strong>{formatMiles(route.distance_mi)}</strong><small>distance</small></div>
        <div><strong>{formatEta(route.arrival)}</strong><small>arrives</small></div>
      </div>

      <RiskStrip profile={score.profile} distance={route.distance_mi} />

      <div className="risk-miles">
        {noTravel > 0 && <span style={{ color: RISK[4].color }}>{Math.round(noTravel)} mi No Travel</span>}
        {severe > 0 && <span style={{ color: RISK[3].color }}>{Math.round(severe)} mi Severe</span>}
        {high > 0 && <span style={{ color: RISK[2].color }}>{Math.round(high)} mi High</span>}
        {moderate > 0 && <span style={{ color: RISK[1].color }}>{Math.round(moderate)} mi Moderate</span>}
        {noTravel + severe + high + moderate === 0 && <span style={{ color: RISK[0].color }}>Low risk the whole way</span>}
      </div>

      {route.roads?.length > 0 && <div className="via">via {route.roads.join(", ")}</div>}
    </button>
  );
}
