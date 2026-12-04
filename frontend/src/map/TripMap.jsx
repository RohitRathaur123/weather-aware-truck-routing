import { memo, useEffect, useMemo } from "react";
import { CircleMarker, MapContainer, Marker, Pane, Polyline, TileLayer, Tooltip, ZoomControl, useMap } from "react-leaflet";
import L from "leaflet";
import HeatLayer from "./HeatLayer.jsx";
import { labelPoint, positionAt, riskRuns } from "./routeGeometry.js";
import { RISK, formatDuration, formatEta, formatMiles, weatherName } from "../utils/format.js";

const US_CENTER = [39.5, -98.35];
const ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' +
  ' · Weather <a href="https://open-meteo.com/">Open-Meteo</a> · Routing <a href="https://valhalla.github.io/valhalla/">Valhalla</a>';

const endpointIcon = (text, cls) =>
  L.divIcon({ className: `endpoint ${cls}`, html: `<span>${text}</span>`, iconSize: [48, 22], iconAnchor: [24, 11] });

const truckIcons = new Map();
function truckIcon(label, selected, done) {
  const key = `${label}${selected}${done}`;
  if (!truckIcons.has(key)) {
    truckIcons.set(
      key,
      L.divIcon({
        className: `truck${selected ? " selected" : ""}${done ? " done" : ""}`,
        html: `<span>🚚 ${label}</span>`,
        iconSize: [50, 24],
        iconAnchor: [25, 12],
      })
    );
  }
  return truckIcons.get(key);
}

function routeTagIcon(route, selected) {
  const cls = ["route-tag", selected && "selected", route.recommended && "recommended"].filter(Boolean).join(" ");
  const worst = RISK[route.score.worst_level];
  return L.divIcon({
    className: "",
    iconSize: [0, 0],
    html:
      `<div class="${cls}" title="Route ${route.label}: worst weather ${worst.name}">` +
      `<b>${route.label}</b><i style="background:${worst.color}"></i>` +
      `${formatDuration(route.duration_s)} · ${formatMiles(route.distance_mi)}</div>`,
  });
}

function FitToTrip({ result }) {
  const map = useMap();
  useEffect(() => {
    const bounds = L.latLngBounds(result.routes.flatMap((r) => r.geometry.map((p) => [p[0], p[1]])));
    // Leave room for the legend (top left) and the forecast panel (bottom).
    map.fitBounds(bounds, { paddingTopLeft: [150, 40], paddingBottomRight: [40, 190] });
  }, [result, map]);
  return null;
}

function FlyTo({ target }) {
  const map = useMap();
  useEffect(() => {
    if (target) map.flyTo([target.lat, target.lon], Math.max(map.getZoom(), 8), { duration: 0.6 });
  }, [target, map]);
  return null;
}

function CheckpointTip({ c, label }) {
  return (
    <div className="cp-tip">
      <strong>Route {label} · mile {Math.round(c.mile)} · {RISK[c.level].name}</strong>
      <div>ETA {formatEta(c.eta)}</div>
      <div>{weatherName(c.weather_code)}, {c.temp_f}°F</div>
      <div>Wind {Math.round(c.wind_mph)} mph (gusts {Math.round(c.gust_mph)})</div>
      <div>Rain {c.rain_in.toFixed(2)} in/h · Snow {c.snow_in.toFixed(2)} in/h</div>
      {c.notes.map((n) => <div key={n} className="tip-note">{n}</div>)}
    </div>
  );
}

/** Everything that doesn't change with the forecast slider, memoised so scrubbing never redraws it. */
const RouteLayers = memo(function RouteLayers({ result, selected, onSelect }) {
  const lines = useMemo(
    () => Object.fromEntries(result.routes.map((r) => [r.label, r.geometry.map((p) => [p[0], p[1]])])),
    [result]
  );
  const route = result.routes.find((r) => r.label === selected);
  const others = result.routes.filter((r) => r !== route);
  const runs = useMemo(() => (route ? riskRuns(route.geometry, route.score.profile) : []), [route]);

  return (
    <>
      {others.map((r) => (
        <Polyline
          key={r.label}
          positions={lines[r.label]}
          pathOptions={{ color: "#475569", weight: 5, opacity: 0.55 }}
          eventHandlers={{ click: () => onSelect(r.label) }}
        >
          <Tooltip sticky>Route {r.label} · click to select</Tooltip>
        </Polyline>
      ))}
      {others.flatMap((r) =>
        r.checkpoints.map((c) => (
          <CircleMarker
            key={`${r.label}-${c.mile}`}
            center={[c.lat, c.lon]}
            radius={4}
            pathOptions={{ color: "#334155", weight: 1, fillColor: RISK[c.level].color, fillOpacity: 0.9 }}
            eventHandlers={{ click: () => onSelect(r.label) }}
          >
            <Tooltip><CheckpointTip c={c} label={r.label} /></Tooltip>
          </CircleMarker>
        ))
      )}

      {route && (
        <>
          <Polyline positions={lines[route.label]} pathOptions={{ color: "#0f172a", weight: 10, opacity: 0.3 }} />
          {runs.map((run, i) => (
            <Polyline key={i} positions={run.points} pathOptions={{ color: RISK[run.level].color, weight: 6, opacity: 0.95 }} />
          ))}
          {route.checkpoints.map((c) => (
            <CircleMarker
              key={c.mile}
              center={[c.lat, c.lon]}
              radius={6}
              pathOptions={{ color: "#fff", weight: 2, fillColor: RISK[c.level].color, fillOpacity: 1 }}
            >
              <Tooltip><CheckpointTip c={c} label={route.label} /></Tooltip>
            </CircleMarker>
          ))}
        </>
      )}
    </>
  );
});

/**
 * Route tags and the Start/End markers. They stay in Leaflet's marker pane, above
 * the routes pane, so the checkpoint canvas can never draw over them.
 */
const RouteMarkers = memo(function RouteMarkers({ result, selected, onSelect }) {
  const tagSpots = useMemo(
    () =>
      Object.fromEntries(
        result.routes.map((r) => [
          r.label,
          labelPoint(r.geometry, result.routes.filter((o) => o !== r).map((o) => o.geometry)),
        ])
      ),
    [result]
  );

  return (
    <>
      {result.routes.map((r) => (
        <Marker
          key={`tag-${r.label}`}
          position={tagSpots[r.label]}
          icon={routeTagIcon(r, r.label === selected)}
          zIndexOffset={r.label === selected ? 500 : 0}
          eventHandlers={{ click: () => onSelect(r.label) }}
        />
      ))}
      <Marker position={[result.origin.lat, result.origin.lon]} icon={endpointIcon("Start", "origin")}>
        <Tooltip>{result.origin.label}</Tooltip>
      </Marker>
      <Marker position={[result.destination.lat, result.destination.lon]} icon={endpointIcon("End", "destination")}>
        <Tooltip>{result.destination.label}</Tooltip>
      </Marker>
    </>
  );
});

/** Where each truck would be `hour` hours after departure. */
function Trucks({ result, selected, onSelect, hour }) {
  return result.routes.map((r) => {
    const pos = positionAt(r.geometry, hour * 3600);
    if (!pos.started) return null; // at departure every truck is still on the Start marker
    return (
      <Marker
        key={r.label}
        position={pos.latlng}
        icon={truckIcon(r.label, r.label === selected, pos.done)}
        zIndexOffset={r.label === selected ? 1000 : 0}
        eventHandlers={{ click: () => onSelect(r.label) }}
      />
    );
  });
}

export default function TripMap({ result, selected, onSelect, hour, metric, heatVisible, focus }) {
  return (
    <MapContainer center={US_CENTER} zoom={4} preferCanvas className="map" zoomControl={false}>
      {/* OpenStreetMap's standard street map: free and keyless. Its servers turn away tile
          requests that don't say which site they come from, so always send our origin. */}
      <TileLayer
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        attribution={ATTRIBUTION}
        maxZoom={19}
        referrerPolicy="strict-origin-when-cross-origin"
      />
      <ZoomControl position="topright" />
      {result && (
        <>
          <FitToTrip result={result} />
          <FlyTo target={focus} />
          <HeatLayer points={result.heatmap.points} frame={result.heatmap.layers[metric][hour]} visible={heatVisible} />
          {/* Routes get their own pane so they always draw above the heatmap canvas. */}
          <Pane name="routes" style={{ zIndex: 450 }}>
            <RouteLayers result={result} selected={selected} onSelect={onSelect} />
          </Pane>
          <RouteMarkers result={result} selected={selected} onSelect={onSelect} />
          <Trucks result={result} selected={selected} onSelect={onSelect} hour={hour} />
        </>
      )}
    </MapContainer>
  );
}
