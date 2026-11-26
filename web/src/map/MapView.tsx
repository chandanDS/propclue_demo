import { useEffect, useRef, useState } from "react";
import maplibregl, { type Map as MapLibre, type MapGeoJSONFeature } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useQuery } from "@tanstack/react-query";
import { api, type Kind } from "../api";
import { LEVEL_NAME, priceRange, rupees, words } from "../format";
import {
  addOverlays, BASEMAPS, LAYER_GROUPS, LOCALITY_MIN, POINTABLE, setData,
  type Basemap, type LayerGroup, type OverlayData,
} from "./layers";

export interface Selection { kind: Kind; id: string }
export interface Focus { key: number; bbox?: [number, number, number, number]; center?: [number, number]; zoom?: number }

interface Props {
  basemap: Basemap;
  visible: Record<LayerGroup, boolean>;
  poiCategories: string[];
  selection: Selection | null;
  focus: Focus | null;
  panelOpen: boolean;
  onSelect: (selection: Selection) => void;
  onZoom?: (zoom: number) => void;
}

const SOURCES_FOR: Partial<Record<Kind, (keyof OverlayData)[]>> = {
  state: ["states"], district: ["districts"], corporation: ["corporations"], ward: ["wards"], locality: ["localities", "areas"],
};
const KIND_FOR_LAYER: Record<string, Kind | "metro" | "poi"> = {
  "states-fill": "state", "districts-fill": "district", "corporations-fill": "corporation", "wards-fill": "ward", "localities-circle": "locality", "areas-fill": "locality",
  "metro-circle": "metro", "pois-circle": "poi",
};

interface Tip { x: number; y: number; title: string; sub: string }

function tipFor(layer: string, f: MapGeoJSONFeature): Tip | null {
  const p = f.properties as Record<string, unknown>;
  const kind = KIND_FOR_LAYER[layer];
  const name = String(p.name ?? "");
  if (kind === "locality" && layer === "areas-fill") {
    const price = typeof p.price_psf === "number" ? `${rupees(p.price_psf)}/sq ft, generated estimate` : "Price not available";
    return { x: 0, y: 0, title: name, sub: `Locality · ${price}` };
  }
  if (kind === "locality") {
    const price = typeof p.price_psf === "number" ? `${rupees(p.price_psf)}/sq ft, generated estimate` : "Price not available";
    return { x: 0, y: 0, title: name, sub: `Locality · ${price}` };
  }
  if (kind === "ward") {
    const bits = [`Ward ${p.ward_number ?? ""}`.trim(), p.corporation ? `${p.corporation} corporation` : null,
      typeof p.population === "number" ? `${Math.round(p.population).toLocaleString("en-IN")} people` : null];
    return { x: 0, y: 0, title: name, sub: bits.filter(Boolean).join(" · ") };
  }
  if (kind === "metro") return { x: 0, y: 0, title: name, sub: `Metro · ${words(String(p.status ?? ""))}${p.line ? ` · ${p.line}` : ""}` };
  if (kind === "poi") return { x: 0, y: 0, title: name || "Unnamed place", sub: words(String(p.category ?? "")) };
  return { x: 0, y: 0, title: name, sub: `${LEVEL_NAME[kind] ?? ""} · click to look inside` };
}

function padding(panelOpen: boolean) {
  const phone = window.matchMedia("(max-width: 720px)").matches;
  if (phone) return { top: 80, bottom: panelOpen ? Math.round(window.innerHeight * 0.45) : 40, left: 24, right: 24 };
  return { top: 90, bottom: 40, left: 40, right: panelOpen ? 440 : 40 };
}

export function MapView({ basemap, visible, poiCategories, selection, focus, panelOpen, onSelect, onZoom }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibre | null>(null);
  const hovered = useRef<{ source: string; id: string | number } | null>(null);
  const selected = useRef<{ source: string; id: string }[]>([]);
  const markers = useRef<Map<string, { marker: maplibregl.Marker; el: HTMLButtonElement }>>(new Map());
  const dataRef = useRef<OverlayData>({});
  const [ready, setReady] = useState(0);
  const [tip, setTip] = useState<Tip | null>(null);
  const [zoom, setZoom] = useState(4);
  const handlers = useRef({ onSelect, onZoom });
  handlers.current = { onSelect, onZoom };
  const basemapRef = useRef(basemap);
  basemapRef.current = basemap;

  const states = useQuery({ queryKey: ["places", "state"], queryFn: () => api.places("state"), staleTime: Infinity });
  const districts = useQuery({ queryKey: ["places", "district"], queryFn: () => api.places("district"), staleTime: Infinity });
  const corporations = useQuery({ queryKey: ["places", "corporation"], queryFn: () => api.places("corporation"), staleTime: Infinity });
  const wards = useQuery({ queryKey: ["places", "ward"], queryFn: () => api.places("ward"), staleTime: Infinity });
  const localities = useQuery({ queryKey: ["localities"], queryFn: api.localities, staleTime: 15 * 60_000 });
  const areas = useQuery({ queryKey: ["locality-areas"], queryFn: api.localityAreas, staleTime: 15 * 60_000 });
  const metro = useQuery({ queryKey: ["metro"], queryFn: api.metro, staleTime: Infinity });
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.projects, staleTime: 5 * 60_000 });

  // Create the map once.
  useEffect(() => {
    if (!box.current) return;
    const map = new maplibregl.Map({
      container: box.current,
      style: BASEMAPS[basemap].url,
      center: [80.5, 22.5],
      zoom: window.innerWidth < 720 ? 3.3 : 3.9,
      minZoom: 2.5,
      maxZoom: 18,
      attributionControl: { compact: true },
      dragRotate: false,
      pitchWithRotate: false,
    });
    map.touchZoomRotate.disableRotation();
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
    map.addControl(new maplibregl.GeolocateControl({ trackUserLocation: false }), "bottom-right");
    map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
    mapRef.current = map;
    if (import.meta.env.DEV) (window as unknown as { pcMap: MapLibre }).pcMap = map;

    map.on("style.load", () => {
      addOverlays(map, dataRef.current, basemapRef.current === "dark");
      selected.current = [];
      setReady((n) => n + 1);
    });

    const clearHover = () => {
      if (hovered.current) {
        map.setFeatureState(hovered.current, { hover: false });
        hovered.current = null;
      }
    };
    map.on("mousemove", (e) => {
      const layers = POINTABLE.filter((id) => map.getLayer(id) && map.getLayoutProperty(id, "visibility") !== "none");
      const hits = map.queryRenderedFeatures(e.point, { layers });
      const hit = POINTABLE.map((id) => hits.find((h) => h.layer.id === id)).find(Boolean);
      if (!hit || hit.id === undefined) {
        clearHover();
        map.getCanvas().style.cursor = "";
        setTip(null);
        return;
      }
      const key = { source: hit.source, id: hit.id };
      if (!hovered.current || hovered.current.source !== key.source || hovered.current.id !== key.id) {
        clearHover();
        map.setFeatureState(key, { hover: true });
        hovered.current = key;
      }
      map.getCanvas().style.cursor = "pointer";
      const t = tipFor(hit.layer.id, hit);
      setTip(t ? { ...t, x: e.point.x, y: e.point.y } : null);
    });
    map.on("mouseout", () => { clearHover(); setTip(null); });
    map.on("click", (e) => {
      const layers = POINTABLE.filter((id) => map.getLayer(id) && map.getLayoutProperty(id, "visibility") !== "none");
      const hits = map.queryRenderedFeatures(e.point, { layers });
      const hit = POINTABLE.map((id) => hits.find((h) => h.layer.id === id)).find(Boolean);
      if (!hit) return;
      const kind = KIND_FOR_LAYER[hit.layer.id];
      if (kind === "metro" || kind === "poi") return;
      handlers.current.onSelect({ kind, id: String(hit.properties.id) });
    });
    const zoomed = () => {
      const z = map.getZoom();
      setZoom(z);
      handlers.current.onZoom?.(z);
    };
    map.on("zoomend", zoomed);
    map.on("zoom", () => setZoom(map.getZoom()));
    return () => {
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Basemap switch.
  const appliedBasemap = useRef(basemap);
  useEffect(() => {
    if (appliedBasemap.current === basemap) return;
    appliedBasemap.current = basemap;
    mapRef.current?.setStyle(BASEMAPS[basemap].url);
  }, [basemap]);

  // Feed data into sources as it arrives (and again after a style reload).
  useEffect(() => {
    dataRef.current = { ...dataRef.current, states: states.data, districts: districts.data,
      corporations: corporations.data, wards: wards.data,
      localities: localities.data, areas: areas.data, metro: metro.data };
    const map = mapRef.current;
    if (!map || !ready) return;
    setData(map, "states", states.data);
    setData(map, "districts", districts.data);
    setData(map, "corporations", corporations.data);
    setData(map, "wards", wards.data);
    setData(map, "localities", localities.data);
    setData(map, "areas", areas.data);
    setData(map, "metro", metro.data);
    if (dataRef.current.pois) setData(map, "pois", dataRef.current.pois);
  }, [ready, states.data, districts.data, corporations.data, wards.data, localities.data, areas.data, metro.data]);

  // Layer visibility.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    for (const [group, ids] of Object.entries(LAYER_GROUPS)) {
      for (const id of ids) {
        if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", visible[group as LayerGroup] ? "visible" : "none");
      }
    }
  }, [ready, visible]);

  // Places nearby for the visible area.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    let timer = 0;
    let stale = false;
    const load = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(async () => {
        if (!visible.pois || map.getZoom() < 12) return;
        const b = map.getBounds();
        try {
          const fc = await api.pois([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], poiCategories);
          if (stale) return;
          dataRef.current.pois = fc;
          setData(map, "pois", fc);
        } catch { /* the layer stays as it was; the next move retries */ }
      }, 250);
    };
    load();
    map.on("moveend", load);
    return () => { stale = true; window.clearTimeout(timer); map.off("moveend", load); };
  }, [ready, visible.pois, poiCategories]);

  // Selected shape.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    for (const key of selected.current) {
      if (map.getSource(key.source)) map.setFeatureState(key, { selected: false });
    }
    selected.current = [];
    const keys = ((selection && SOURCES_FOR[selection.kind]) || []).map((source) => ({ source, id: selection!.id }));
    // A locality inside an official ward lights up its ward too.
    if (selection?.kind === "locality") {
      const f = localities.data?.features.find((x) => x.id === selection.id);
      const ward = f?.properties?.place as string | undefined;
      if (ward?.startsWith("gba-ward-")) keys.push({ source: "wards", id: ward });
    }
    for (const key of keys) {
      if (!map.getSource(key.source)) continue;
      map.setFeatureState(key, { selected: true });
      selected.current.push(key);
    }
    for (const [id, m] of markers.current) m.el.classList.toggle("is-selected", selection?.kind === "project" && selection.id === id);
  }, [ready, selection, states.data, districts.data, corporations.data, wards.data, localities.data, areas.data]);

  // Project pills as HTML markers: few of them, and they read like Brickfi's labels.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !projects.data) return;
    for (const { marker } of markers.current.values()) marker.remove();
    markers.current.clear();
    for (const f of projects.data.features) {
      if (f.geometry?.type !== "Point") continue;
      const p = f.properties as Record<string, unknown>;
      const id = String(p.id);
      const el = document.createElement("button");
      el.type = "button";
      el.className = "pill";
      const price = priceRange(p.price_min as number | null, p.price_max as number | null);
      el.innerHTML = `<span class="pill-dot" aria-hidden="true"></span><span class="pill-name"></span>`;
      (el.querySelector(".pill-name") as HTMLElement).textContent = String(p.name);
      el.title = [p.name, p.builder, price].filter(Boolean).join(" · ");
      el.setAttribute("aria-label", `Project ${p.name}`);
      el.addEventListener("click", (event) => { event.stopPropagation(); handlers.current.onSelect({ kind: "project", id }); });
      const marker = new maplibregl.Marker({ element: el, anchor: "bottom" })
        .setLngLat(f.geometry.coordinates as [number, number]).addTo(map);
      markers.current.set(id, { marker, el });
    }
  }, [projects.data]);

  // Fly to a place when asked.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !focus) return;
    const pad = padding(panelOpen);
    if (focus.bbox) map.fitBounds(focus.bbox, { padding: pad, maxZoom: 13, duration: 1100 });
    else if (focus.center) map.flyTo({ center: focus.center, zoom: focus.zoom ?? 13, padding: pad, duration: 1100, essential: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus?.key]);

  const showPills = zoom >= LOCALITY_MIN - 1 && visible.projects;
  return (
    <div className={`map ${showPills ? "" : "hide-pills"} ${zoom >= 12 ? "pills-full" : ""}`}>
      <div ref={box} className="map-canvas" />
      {tip && (
        <div className="tip" style={{ left: tip.x, top: tip.y }} role="status">
          <b>{tip.title}</b>
          <span>{tip.sub}</span>
        </div>
      )}
    </div>
  );
}
