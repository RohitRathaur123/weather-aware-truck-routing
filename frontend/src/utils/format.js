export const RISK = [
  { name: "Low", color: "#16a34a" },
  { name: "Moderate", color: "#ca8a04" },
  { name: "High", color: "#ea580c" },
  { name: "Severe", color: "#dc2626" },
  { name: "No Travel", color: "#7e22ce" },
];

export function formatDuration(seconds) {
  const mins = Math.round(seconds / 60);
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return h ? `${h} h ${String(m).padStart(2, "0")} min` : `${m} min`;
}

const dayTime = new Intl.DateTimeFormat(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });
const dateTime = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

export const formatEta = (iso) => dayTime.format(new Date(iso));
export const formatDateTime = (date) => dateTime.format(date instanceof Date ? date : new Date(date));

export function formatMiles(miles) {
  return `${Math.round(miles).toLocaleString()} mi`;
}

// Average risk is distance-weighted on a 0 (Low) to 4 (No Travel) scale.
export const formatAvgRisk = (value) => `${value.toFixed(2)} / 4`;

/** Value for <input type="datetime-local"> at the next whole hour, in local time. */
export function nextHourLocal() {
  const d = new Date();
  d.setHours(d.getHours() + 1, 0, 0, 0);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`;
}

const WEATHER = [
  [0, "Clear"], [1, "Mostly clear"], [2, "Partly cloudy"], [3, "Overcast"], [45, "Fog"], [48, "Freezing fog"],
  [51, "Light drizzle"], [53, "Drizzle"], [55, "Heavy drizzle"], [56, "Freezing drizzle"], [57, "Freezing drizzle"],
  [61, "Light rain"], [63, "Rain"], [65, "Heavy rain"], [66, "Freezing rain"], [67, "Freezing rain"],
  [71, "Light snow"], [73, "Snow"], [75, "Heavy snow"], [77, "Snow grains"], [80, "Rain showers"], [81, "Rain showers"],
  [82, "Violent showers"], [85, "Snow showers"], [86, "Heavy snow showers"], [95, "Thunderstorm"], [96, "Thunderstorm, hail"],
  [99, "Thunderstorm, hail"],
];
const WEATHER_NAMES = new Map(WEATHER);
export const weatherName = (code) => WEATHER_NAMES.get(code) ?? "—";
