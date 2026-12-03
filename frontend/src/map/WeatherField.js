import L from "leaflet";

/**
 * Canvas layer that paints a weather score field (0..1 per point).
 *
 * Why not leaflet.heat: a classic heatmap *adds up* overlapping points, so a
 * dense grid of calm readings still turns red. Here each point is drawn as a
 * soft grey blob and blobs are combined with "lighten" (a per-pixel max), so
 * the colour at any spot is the worst nearby reading, never a sum. The grey
 * field is then mapped through the same palette as the risk levels.
 */
const STOPS = [
  [0.0, "#16a34a"],
  [0.25, "#16a34a"],
  [0.4, "#ca8a04"],
  [0.6, "#ea580c"],
  [0.8, "#dc2626"],
  [1.0, "#7e22ce"],
];
const SCALE = 0.5; // draw at half resolution; the browser upscales smoothly

function buildPalette() {
  const c = document.createElement("canvas");
  c.width = 256;
  c.height = 1;
  const ctx = c.getContext("2d");
  const g = ctx.createLinearGradient(0, 0, 256, 0);
  STOPS.forEach(([at, color]) => g.addColorStop(at, color));
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 1);
  return ctx.getImageData(0, 0, 256, 1).data;
}

// Calm readings stay transparent; opacity grows with the score.
const alphaFor = (v) => (v < 0.04 ? 0 : Math.min(0.72, 0.18 + v * 0.6));

export const WeatherField = L.Layer.extend({
  initialize(options) {
    L.setOptions(this, options);
    this._points = []; // [[lat, lon, value 0..1], ...]
    this._palette = null;
  },

  onAdd(map) {
    this._canvas = L.DomUtil.create("canvas", "weather-field leaflet-zoom-hide");
    this._canvas.style.pointerEvents = "none";
    this._work = document.createElement("canvas");
    this._palette ??= buildPalette();
    map.getPanes().overlayPane.appendChild(this._canvas);
    map.on("moveend zoomend resize", this._redraw, this);
    this._redraw();
  },

  onRemove(map) {
    map.off("moveend zoomend resize", this._redraw, this);
    L.DomUtil.remove(this._canvas);
    cancelAnimationFrame(this._frame);
    this._frame = null;
  },

  setPoints(points) {
    this._points = points;
    if (this._map && !this._frame) {
      this._frame = requestAnimationFrame(() => {
        this._frame = null;
        this._redraw();
      });
    }
  },

  _blobRadius() {
    // Blobs cover ~22 miles on the ground at any zoom, so neighbours overlap.
    const map = this._map;
    const c = map.getCenter();
    const a = map.latLngToContainerPoint(c);
    const b = map.latLngToContainerPoint([c.lat + 22 / 69, c.lng]);
    return Math.max(10, Math.abs(a.y - b.y)) * SCALE;
  },

  _redraw() {
    const map = this._map;
    if (!map) return;
    const size = map.getSize();
    const w = Math.max(1, Math.round(size.x * SCALE));
    const h = Math.max(1, Math.round(size.y * SCALE));

    L.DomUtil.setPosition(this._canvas, map.containerPointToLayerPoint([0, 0]));
    this._canvas.width = w;
    this._canvas.height = h;
    this._canvas.style.width = `${size.x}px`;
    this._canvas.style.height = `${size.y}px`;

    const work = this._work;
    work.width = w;
    work.height = h;
    const ctx = work.getContext("2d", { willReadFrequently: true });
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, w, h);
    ctx.globalCompositeOperation = "lighten";

    const r = this._blobRadius();
    const bounds = map.getBounds().pad(0.2);
    for (const [lat, lon, v] of this._points) {
      if (v < 0.04 || !bounds.contains([lat, lon])) continue;
      const p = map.latLngToContainerPoint([lat, lon]);
      const x = p.x * SCALE;
      const y = p.y * SCALE;
      const grey = Math.round(v * 255);
      const g = ctx.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, `rgb(${grey},${grey},${grey})`);
      g.addColorStop(0.55, `rgb(${grey},${grey},${grey})`);
      g.addColorStop(1, "rgb(0,0,0)");
      ctx.fillStyle = g;
      ctx.fillRect(x - r, y - r, r * 2, r * 2);
    }

    const img = ctx.getImageData(0, 0, w, h);
    const px = img.data;
    const pal = this._palette;
    for (let i = 0; i < px.length; i += 4) {
      const v = px[i];
      const a = alphaFor(v / 255);
      if (a === 0) {
        px[i + 3] = 0;
        continue;
      }
      px[i] = pal[v * 4];
      px[i + 1] = pal[v * 4 + 1];
      px[i + 2] = pal[v * 4 + 2];
      px[i + 3] = Math.round(a * 255);
    }
    this._canvas.getContext("2d").putImageData(img, 0, 0);
  },
});
