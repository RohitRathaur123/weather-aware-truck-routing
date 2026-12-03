import { useEffect, useMemo, useRef } from "react";
import { useMap } from "react-leaflet";
import { WeatherField } from "./WeatherField.js";

/**
 * Weather heatmap for one forecast hour. The layer is created once; moving the
 * slider only swaps its values and the layer repaints on the next frame.
 */
export default function HeatLayer({ points, frame, visible }) {
  const map = useMap();
  const layer = useRef(null);

  const values = useMemo(() => frame.map((v, i) => [points[i][0], points[i][1], v / 100]), [points, frame]);

  useEffect(() => {
    layer.current = new WeatherField();
    return () => {
      layer.current.remove();
      layer.current = null;
    };
  }, [map]);

  useEffect(() => {
    const l = layer.current;
    if (visible && !map.hasLayer(l)) l.addTo(map);
    if (!visible && map.hasLayer(l)) l.remove();
  }, [visible, map]);

  useEffect(() => {
    layer.current.setPoints(values);
  }, [values]);

  return null;
}
