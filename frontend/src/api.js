async function request(path, options) {
  let res;
  try {
    res = await fetch(path, options);
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new Error("Couldn't reach the server. If the app was asleep it takes a few seconds to wake up; please try again.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(firstError(data) || `Request failed (${res.status})`);
  }
  return data;
}

// DRF returns either {detail} or {field: [messages]} - surface the first one.
function firstError(data) {
  if (!data) return null;
  if (typeof data.detail === "string") return data.detail;
  for (const value of Object.values(data)) {
    if (Array.isArray(value) && value.length) return String(value[0]);
    if (value && typeof value === "object") {
      const nested = firstError(value);
      if (nested) return nested;
    }
  }
  return null;
}

export function planTrip(body, signal) {
  return request("/api/plan/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
}

export function searchPlaces(query, signal) {
  return request(`/api/geocode/?q=${encodeURIComponent(query)}`, { signal }).then((d) => d.results);
}
