import { RISK } from "../utils/format.js";

/** A thin bar showing the risk level along the length of a route. */
export default function RiskStrip({ profile, distance }) {
  return (
    <div className="risk-strip" aria-hidden>
      {profile.map((seg, i) => (
        <span
          key={i}
          style={{
            width: `${((seg.to_mile - seg.from_mile) / distance) * 100}%`,
            background: RISK[seg.level].color,
          }}
          title={`${Math.round(seg.from_mile)}–${Math.round(seg.to_mile)} mi: ${RISK[seg.level].name}`}
        />
      ))}
    </div>
  );
}
