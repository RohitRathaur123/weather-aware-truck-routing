/**
 * Geometry points arrive as [lat, lon, mile, seconds].
 * Split them into runs of the same risk level so the selected route can be
 * drawn in colour.
 */
export function riskRuns(geometry, profile) {
  const runs = [];
  let p = 0;
  for (const [lat, lon, mile] of geometry) {
    while (p < profile.length - 1 && mile > profile[p].to_mile) p++;
    const level = profile[p].level;
    const last = runs[runs.length - 1];
    if (last && last.level === level) {
      last.points.push([lat, lon]);
    } else {
      // Start the new run where the last one ended so the line has no gaps.
      const start = last ? [last.points[last.points.length - 1]] : [];
      runs.push({ level, points: [...start, [lat, lon]] });
    }
  }
  return runs;
}

/**
 * Where to pin a route's summary tag: the point in the middle half of the route
 * that is farthest from the other routes, so tags don't land on shared roads.
 */
export function labelPoint(geometry, others) {
  const n = geometry.length;
  const middle = geometry[Math.floor(n / 2)];
  const rest = others.flatMap((g) => g.filter((_, i) => i % 3 === 0));
  if (!rest.length) return [middle[0], middle[1]];

  let best = middle;
  let bestGap = -1;
  for (let i = Math.floor(n * 0.25); i <= Math.floor(n * 0.75); i++) {
    const [lat, lon] = geometry[i];
    const k = Math.cos((lat * Math.PI) / 180); // a degree of longitude shrinks away from the equator
    let gap = Infinity;
    for (const p of rest) {
      const d = (p[0] - lat) ** 2 + ((p[1] - lon) * k) ** 2;
      if (d < gap) gap = d;
    }
    if (gap > bestGap) {
      bestGap = gap;
      best = geometry[i];
    }
  }
  return [best[0], best[1]];
}

/** Where the truck is after `seconds` of driving (clamped to the route ends). */
export function positionAt(geometry, seconds) {
  if (seconds <= 0) return { latlng: geometry[0].slice(0, 2), done: false, started: false };
  const last = geometry[geometry.length - 1];
  if (seconds >= last[3]) return { latlng: last.slice(0, 2), done: true, started: true };

  let lo = 0;
  let hi = geometry.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (geometry[mid][3] <= seconds) lo = mid;
    else hi = mid;
  }
  const a = geometry[lo];
  const b = geometry[hi];
  const t = b[3] === a[3] ? 0 : (seconds - a[3]) / (b[3] - a[3]);
  return { latlng: [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t], done: false, started: true };
}
