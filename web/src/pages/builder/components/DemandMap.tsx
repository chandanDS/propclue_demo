// A simple MapLibre map of buyer demand: one circle per area, sized and shaded by the chosen metric.
import { useEffect, useRef } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";

/** `value` is scaled 0 to 60 for size and colour; `text` is what the tooltip says. */
export interface DemandPoint { slug: string; name: string; lat: number; lon: number; value: number; text: string }

const STYLE = "https://tiles.openfreemap.org/styles/positron";

function collection(points: DemandPoint[]): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: points.map((p) => ({ type: "Feature", geometry: { type: "Point", coordinates: [p.lon, p.lat] },
      properties: { slug: p.slug, name: p.name, value: p.value, text: p.text } })),
  };
}

export function DemandMap({ points, selected, onSelect, label }: {
  points: DemandPoint[]; selected: string | null; onSelect: (slug: string) => void; label: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const ready = useRef(false);
  const latest = useRef({ points, onSelect });
  latest.current = { points, onSelect };

  useEffect(() => {
    if (!box.current) return;
    const m = new maplibregl.Map({ container: box.current, style: STYLE, center: [77.6, 12.97], zoom: 9.5, attributionControl: { compact: true } });
    map.current = m;
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
    const tip = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 10 });
    m.on("load", () => {
      m.addSource("demand", { type: "geojson", data: collection(latest.current.points), promoteId: "slug" });
      m.addLayer({
        id: "demand-circle", type: "circle", source: "demand",
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["sqrt", ["get", "value"]], 0, 3, 3, 7, 8, 16, 14, 26],
          "circle-color": ["interpolate", ["linear"], ["get", "value"], 0, "#fde7c7", 10, "#f59e0b", 30, "#ea580c", 60, "#b91c1c"],
          "circle-opacity": 0.72,
          "circle-stroke-color": ["case", ["boolean", ["feature-state", "selected"], false], "#16232b", "#ffffff"],
          "circle-stroke-width": ["case", ["boolean", ["feature-state", "selected"], false], 2.5, 1],
        },
      });
      ready.current = true;
      fit(m, latest.current.points);
    });
    m.on("mousemove", "demand-circle", (e) => {
      m.getCanvas().style.cursor = "pointer";
      const f = e.features?.[0];
      if (f) tip.setLngLat(e.lngLat).setHTML(`<b>${escape(String(f.properties?.name))}</b><br>${escape(String(f.properties?.text))}`).addTo(m);
    });
    m.on("mouseleave", "demand-circle", () => { m.getCanvas().style.cursor = ""; tip.remove(); });
    m.on("click", "demand-circle", (e) => { const slug = e.features?.[0]?.properties?.slug; if (slug) latest.current.onSelect(String(slug)); });
    return () => { ready.current = false; m.remove(); map.current = null; };
  }, []);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready.current) return;
    (m.getSource("demand") as maplibregl.GeoJSONSource | undefined)?.setData(collection(points));
  }, [points]);

  const market = points.map((p) => p.slug).sort().join(",");
  useEffect(() => { if (map.current && ready.current) fit(map.current, latest.current.points); }, [market]);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready.current) return;
    m.removeFeatureState({ source: "demand" });
    if (selected) m.setFeatureState({ source: "demand", id: selected }, { selected: true });
  }, [selected, points]);

  return <div className="bw-map" ref={box} role="img" aria-label={label} />;
}

function fit(m: maplibregl.Map, points: DemandPoint[]) {
  if (!points.length) return;
  const bounds = new maplibregl.LngLatBounds();
  points.forEach((p) => bounds.extend([p.lon, p.lat]));
  m.fitBounds(bounds, { padding: 40, maxZoom: 12, duration: 0 });
}

function escape(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}
