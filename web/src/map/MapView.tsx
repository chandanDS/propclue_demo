import { useEffect, useMemo, useRef, useState } from "react";
import maplibregl, { type Map as MapLibre, type MapGeoJSONFeature } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useQuery } from "@tanstack/react-query";
import { api, type Kind } from "../api";
import { LEVEL_NAME, priceRange, rupees, words } from "../format";
import type { Amenity } from "../lib/profile";
import { scoreHome } from "../lib/score";
import {
  addOverlays, BASEMAPS, LAYER_GROUPS, LOCALITY_MIN, POI_MIN, POINTABLE, rankPrices, setBuildings, setData,
  type Basemap, type LayerGroup, type OverlayData,
} from "./layers";

export interface Selection { kind: Kind; id: string }
/** Where to move the map. instant: jump without a flight, for the opening view, where a long
 *  flight from all of India could be cut short half way. */
export interface Focus { key: number; bbox?: [number, number, number, number]; center?: [number, number]; zoom?: number; instant?: boolean }

interface Props {
  basemap: Basemap;
  visible: Record<LayerGroup, boolean>;
  /** Amenities to draw at street level (school, hospital, park, mall, office, dining). Empty hides them. */
  amenities: string[];
  /** Dashed lines from the selected home to its nearest places. */
  links: GeoJSON.FeatureCollection | null;
  buildings3d: boolean;
  budget?: { min?: number; max?: number };
  /** Amenities that count in the buyer's score, in order. Each project marker shows its score. */
  scoreAmenities: Amenity[];
  /** Areas an answer from Ask PropClue named, numbered on the map. */
  ranked: { id: string; name: string; lat: number; lon: number }[];
  /** Hands the parent a way to read the visible area, for Ask PropClue. */
  onReady?: (getBounds: () => [number, number, number, number] | null) => void;
  /** Pointer resting on a project marker, for the hover card. */
  onHoverProject?: (hover: { id: string; x: number; y: number; score: number | null } | null) => void;
  /** Hide the shape tooltip, for example while a project's hover card shows. */
  hideTip?: boolean;
  selection: Selection | null;
  focus: Focus | null;
  panelOpen: boolean;
  onSelect: (selection: Selection) => void;
  onZoom?: (zoom: number) => void;
  /** The map centre after every move, so the legend can show the price range of the city in view. */
  onCenter?: (center: [number, number]) => void;
}

const SOURCES_FOR: Partial<Record<Kind, (keyof OverlayData)[]>> = {
  state: ["states"], district: ["districts"], corporation: ["corporations"], ward: ["wards"], locality: ["localities", "areas"],
};
const KIND_FOR_LAYER: Record<string, Kind | "metro" | "poi" | "metro_line"> = {
  "states-fill": "state", "districts-fill": "district", "corporations-fill": "corporation", "wards-fill": "ward", "localities-circle": "locality", "areas-fill": "locality",
  "metro-circle": "metro", "pois-circle": "poi", "links-dot": "poi", "metro-lines": "metro_line",
};

interface Tip { x: number; y: number; title: string; sub: string; more?: string }

const POI_WORD: Record<string, string> = { school: "School", hospital: "Hospital", mall: "Mall", office: "Office",
  dining: "Place to eat", park: "Park", metro: "Metro station" };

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
  if (kind === "metro_line") return { x: 0, y: 0, title: name, sub: `Metro line · ${words(String(p.status ?? "open"))} · click to highlight` };
  if (kind === "metro") return { x: 0, y: 0, title: name, sub: `Metro · ${words(String(p.status ?? ""))}${p.line ? ` · ${p.line}` : ""}` };
  if (kind === "poi") {
    const word = POI_WORD[String(p.category ?? "")] ?? words(String(p.category ?? ""));
    return { x: 0, y: 0, title: name || `Unnamed ${word.toLowerCase()}`, sub: word,
      more: p.details ? String(p.details) : "No more details on OpenStreetMap yet" };
  }
  return { x: 0, y: 0, title: name, sub: `${LEVEL_NAME[kind] ?? ""} · click to look inside` };
}

// Dots are small, so they get a few pixels of slack and win over the area underneath them.
const POINT_LAYERS = new Set(["metro-circle", "links-dot", "pois-circle", "localities-circle"]);
const SLACK = 7;

function pickAt(map: MapLibre, point: maplibregl.Point): MapGeoJSONFeature | undefined {
  const shown = POINTABLE.filter((id) => map.getLayer(id) && map.getLayoutProperty(id, "visibility") !== "none");
  const dots = shown.filter((id) => POINT_LAYERS.has(id));
  if (dots.length) {
    const near = map.queryRenderedFeatures([[point.x - SLACK, point.y - SLACK], [point.x + SLACK, point.y + SLACK]], { layers: dots });
    const dot = dots.map((id) => near.find((h) => h.layer.id === id)).find(Boolean);
    if (dot) return dot;
  }
  const hits = map.queryRenderedFeatures(point, { layers: shown.filter((id) => !POINT_LAYERS.has(id)) });
  return POINTABLE.map((id) => hits.find((h) => h.layer.id === id)).find(Boolean);
}

/** The card an amenity or station opens on click. Built with text nodes, never HTML strings. */
/** A station's status in words: open, or its stage, target year and where that comes from. */
function metroStatus(p: Record<string, unknown>): string[] {
  if (p.status !== "planned") return ["Open"];
  const year = p.target_year ? `Target year ${p.target_year}` : "No target year published in OpenStreetMap";
  return [`${p.stage ?? "Planned"}, not open yet`, `${year}. Source: OpenStreetMap`];
}

function placeCard(p: Record<string, unknown>, kind: "poi" | "metro", lat: number, lon: number): HTMLElement {
  const el = (tag: string, cls: string, text?: string) => {
    const node = document.createElement(tag);
    node.className = cls;
    if (text) node.textContent = text;
    return node;
  };
  const category = kind === "metro" ? "metro" : String(p.category ?? "");
  const word = POI_WORD[category] ?? words(category);
  const name = String(p.name ?? "");
  const card = el("div", "pp");
  card.append(el("span", "pp-kind", word), el("b", "pp-name", name || `Unnamed ${word.toLowerCase()}`));
  const facts = kind === "metro"
    ? [p.line ? String(p.line) : "", ...metroStatus(p)].filter(Boolean)
    : String(p.details ?? "").split(" · ").filter(Boolean);
  if (facts.length) {
    const list = el("ul", "pp-facts");
    for (const f of facts) list.append(el("li", "", f));
    card.append(list);
  } else {
    card.append(el("p", "pp-none", "OpenStreetMap has no more details for this place yet."));
  }
  if (name) {
    const link = el("a", "pp-link", "See on Google Maps") as HTMLAnchorElement;
    link.href = `https://www.google.com/maps/search/${encodeURIComponent(name)}/@${lat.toFixed(6)},${lon.toFixed(6)},17z`;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    card.append(link);
  }
  card.append(el("small", "pp-src", "Details from OpenStreetMap"));
  return card;
}

function padding(panelOpen: boolean) {
  const phone = window.matchMedia("(max-width: 720px)").matches;
  if (phone) return { top: 80, bottom: panelOpen ? Math.round(window.innerHeight * 0.45) : 40, left: 24, right: 24 };
  return { top: 90, bottom: 40, left: 40, right: panelOpen ? 440 : 40 };
}

// 3D at street level: the tilt rises from TILT_FROM to full at TILT_FULL, eased at both ends.
const TILT_FROM = 13;
const TILT_FULL = 15.5;
const TILT_MAX = 55;
function tiltFor(zoom: number): number {
  const t = Math.max(0, Math.min(1, (zoom - TILT_FROM) / (TILT_FULL - TILT_FROM)));
  return TILT_MAX * t * t * (3 - 2 * t);
}

export function MapView({ basemap, visible, amenities, links, buildings3d, budget, scoreAmenities, ranked, onReady, onHoverProject, hideTip, selection, focus, panelOpen, onSelect, onZoom, onCenter }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibre | null>(null);
  const hovered = useRef<{ source: string; id: string | number } | null>(null);
  const selected = useRef<{ source: string; id: string }[]>([]);
  const markers = useRef<Map<string, { marker: maplibregl.Marker; el: HTMLButtonElement; nearest: Record<string, { km: number; name?: string }> }>>(new Map());
  const dataRef = useRef<OverlayData>({});
  const [ready, setReady] = useState(0);
  const [tip, setTip] = useState<Tip | null>(null);
  const [zoom, setZoom] = useState(4);
  const activeLines = useRef<string[]>([]);
  const buildingsRef = useRef(buildings3d);
  const tilted = useRef(false);
  const popup = useRef<maplibregl.Popup | null>(null);
  const popupFor = useRef<string | number | undefined>(undefined);
  buildingsRef.current = buildings3d;
  const handlers = useRef({ onSelect, onZoom, onHoverProject, onCenter });
  handlers.current = { onSelect, onZoom, onHoverProject, onCenter };
  const basemapRef = useRef(basemap);
  basemapRef.current = basemap;

  const states = useQuery({ queryKey: ["places", "state"], queryFn: () => api.places("state"), staleTime: Infinity });
  const districts = useQuery({ queryKey: ["places", "district"], queryFn: () => api.places("district"), staleTime: Infinity });
  const corporations = useQuery({ queryKey: ["places", "corporation"], queryFn: () => api.places("corporation"), staleTime: Infinity });
  const wards = useQuery({ queryKey: ["places", "ward"], queryFn: () => api.places("ward"), staleTime: Infinity });
  const localities = useQuery({ queryKey: ["localities"], queryFn: api.localities, staleTime: 15 * 60_000 });
  const areas = useQuery({ queryKey: ["locality-areas"], queryFn: api.localityAreas, staleTime: 15 * 60_000 });
  const metro = useQuery({ queryKey: ["metro"], queryFn: api.metro, staleTime: Infinity });
  const metroLines = useQuery({ queryKey: ["metro-lines"], queryFn: api.metroLines, staleTime: Infinity });
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.projects, staleTime: 5 * 60_000 });

  // Create the map once.
  useEffect(() => {
    if (!box.current) return;
    const map = new maplibregl.Map({
      container: box.current,
      style: BASEMAPS[basemap].url,
      // Open on India at any screen width, not a fixed zoom that shows most of Asia on a wide screen.
      bounds: [[68.1, 6.5], [97.4, 35.7]],
      fitBoundsOptions: { padding: { top: 70, bottom: 20, left: window.innerWidth < 720 ? 10 : 400, right: 20 } },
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
      setBuildings(map, buildingsRef.current, basemapRef.current === "dark");
      selected.current = [];
      activeLines.current = [];
      setReady((n) => n + 1);
    });

    const clearHover = () => {
      if (hovered.current) {
        map.setFeatureState(hovered.current, { hover: false });
        hovered.current = null;
      }
    };
    map.on("mousemove", (e) => {
      const hit = pickAt(map, e.point);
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
      // The card already open for this place says more than the tip would.
      const t = hit.id === popupFor.current ? null : tipFor(hit.layer.id, hit);
      setTip(t ? { ...t, x: e.point.x, y: e.point.y } : null);
    });
    map.on("mouseout", () => { clearHover(); setTip(null); });
    map.on("click", (e) => {
      const hit = pickAt(map, e.point);
      const kind = hit ? KIND_FOR_LAYER[hit.layer.id] : null;
      // A station or line lights up its whole line, as Google Maps does. Anything else clears it.
      const lines = kind === "metro" ? String(hit!.properties.lines ?? "").split(",").filter(Boolean)
        : kind === "metro_line" ? [String(hit!.properties.id)] : [];
      for (const id of activeLines.current) map.setFeatureState({ source: "metroLines", id }, { active: false });
      for (const id of lines) map.setFeatureState({ source: "metroLines", id }, { active: true });
      activeLines.current = lines;
      popup.current?.remove();
      if (hit && (kind === "poi" || kind === "metro")) {
        // An amenity or station opens a small card where it stands, and the map stays put.
        const [lon, lat] = (hit.geometry as GeoJSON.Point).coordinates;
        popup.current = new maplibregl.Popup({ closeButton: true, maxWidth: "280px", offset: 10, className: "place-pop" })
          .setLngLat([lon, lat]).setDOMContent(placeCard(hit.properties as Record<string, unknown>, kind, lat, lon)).addTo(map);
        popupFor.current = hit.id;
        popup.current.on("close", () => { popupFor.current = undefined; });
        setTip(null);
        return;
      }
      if (!hit || !kind || kind === "metro_line" || kind === "poi" || kind === "metro") return;
      handlers.current.onSelect({ kind, id: String(hit.properties.id) });
    });
    const zoomed = () => {
      const z = map.getZoom();
      setZoom(z);
      handlers.current.onZoom?.(z);
    };
    map.on("zoomend", zoomed);
    map.on("moveend", () => { const c = map.getCenter(); handlers.current.onCenter?.([c.lng, c.lat]); });
    map.on("zoom", () => setZoom(map.getZoom()));
    // 3D follows the zoom on every camera frame (wheel, pinch, buttons and flights alike): flat
    // at zoom 13, rising smoothly to full tilt at 15.5. A buyer who tilts by hand keeps their
    // tilt until they zoom back out to the flat range.
    let manual = false;
    let lastZoom = map.getZoom();
    map.transformCameraUpdate = ({ zoom, pitch, bearing }) => {
      if (!buildingsRef.current || zoom === undefined) return {};
      const zoomingOut = zoom < lastZoom;
      lastZoom = zoom;
      if (zoom <= TILT_FROM) manual = false;
      else if (pitch !== undefined && Math.abs(pitch - map.getPitch()) > 0.01 && Math.abs(pitch - tiltFor(zoom)) > 0.5
        && Math.abs(zoom - map.getZoom()) < 1e-6) manual = true;  // pitch moved with no zoom: a hand tilt
      if (manual) return {};
      const update: { pitch: number; bearing?: number } = { pitch: tiltFor(zoom) };
      // Leaving 3D, turn back to north along with the tilt.
      if (zoomingOut && bearing && zoom < TILT_FULL) update.bearing = Math.abs(bearing) < 0.5 ? 0 : bearing * 0.85;
      return update;
    };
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

  // Each locality and ward coloured against its own city's rates, with its rate as a label.
  const [rankedWards, rankedLocalities, rankedAreas] = useMemo(
    () => rankPrices([wards.data, localities.data, areas.data], rupees),
    [wards.data, localities.data, areas.data]);

  // Feed data into sources as it arrives (and again after a style reload).
  useEffect(() => {
    dataRef.current = { ...dataRef.current, states: states.data, districts: districts.data,
      corporations: corporations.data, wards: rankedWards,
      localities: rankedLocalities, areas: rankedAreas, metro: metro.data, metroLines: metroLines.data };
    const map = mapRef.current;
    if (!map || !ready) return;
    setData(map, "states", states.data);
    setData(map, "districts", districts.data);
    setData(map, "corporations", corporations.data);
    setData(map, "wards", rankedWards);
    setData(map, "localities", rankedLocalities);
    setData(map, "areas", rankedAreas);
    // City price ranges exist now; let the legend read them for the city in view.
    const c = map.getCenter(); handlers.current.onCenter?.([c.lng, c.lat]);
    setData(map, "metro", metro.data);
    setData(map, "metroLines", metroLines.data);
    if (dataRef.current.pois) setData(map, "pois", dataRef.current.pois);
  }, [ready, states.data, districts.data, corporations.data, rankedWards, rankedLocalities, rankedAreas, metro.data, metroLines.data]);

  // Nearest-place links for the selected home, or the amenities inside a selected area. While an
  // area's amenities are highlighted, the rest fade back so the ones inside stand out.
  useEffect(() => {
    dataRef.current.links = links ?? { type: "FeatureCollection", features: [] };
    const map = mapRef.current;
    if (!map || !ready) return;
    setData(map, "links", dataRef.current.links);
    const area = (links?.features ?? []).some((f) => f.properties?.area);
    if (map.getLayer("pois-circle")) map.setPaintProperty("pois-circle", "circle-opacity", area ? 0.25 : 0.9);
    if (map.getLayer("pois-label")) map.setPaintProperty("pois-label", "text-opacity", area ? 0.25 : 0.8);
  }, [ready, links]);

  // 3D buildings: on by default, and they only show from zoom 14. The tilt follows the zoom
  // (transformCameraUpdate above); here it changes only when the setting itself changes.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    setBuildings(map, buildings3d, basemap === "dark");
    if (buildings3d) map.dragRotate.enable(); else map.dragRotate.disable();
    // Tilt only when the setting changes, so a flight already under way isn't interrupted.
    if (tilted.current === buildings3d) return;
    tilted.current = buildings3d;
    if (buildings3d) map.easeTo({ pitch: tiltFor(map.getZoom()), duration: 600 });
    else if (map.getPitch() > 0) map.easeTo({ pitch: 0, bearing: 0, duration: 400 });
  }, [ready, buildings3d, basemap]);

  // Layer visibility.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    for (const [group, ids] of Object.entries(LAYER_GROUPS)) {
      for (const id of ids) {
        const on = group === "pois" ? amenities.length > 0 : visible[group as LayerGroup];
        if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
      }
    }
  }, [ready, visible, amenities]);

  // Places nearby for the visible area.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    let timer = 0;
    let stale = false;
    const load = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(async () => {
        if (!amenities.length || map.getZoom() < POI_MIN - 0.5) return;
        const b = map.getBounds();
        try {
          const fc = await api.pois([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], amenities);
          if (stale) return;
          dataRef.current.pois = fc;
          setData(map, "pois", fc);
        } catch { /* the layer stays as it was; the next move retries */ }
      }, 250);
    };
    load();
    map.on("moveend", load);
    return () => { stale = true; window.clearTimeout(timer); map.off("moveend", load); };
  }, [ready, amenities]);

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
      el.innerHTML = `<span class="pill-dot" aria-hidden="true"></span><span class="pill-name"></span><span class="pill-score" hidden></span>`;
      (el.querySelector(".pill-name") as HTMLElement).textContent = String(p.name);
      el.title = [p.name, p.builder, price].filter(Boolean).join(" · ");
      el.setAttribute("aria-label", `Project ${p.name}`);
      el.dataset.min = String(p.price_min ?? "");
      el.dataset.max = String(p.price_max ?? "");
      el.addEventListener("click", (event) => { event.stopPropagation(); handlers.current.onHoverProject?.(null); handlers.current.onSelect({ kind: "project", id }); });
      let hoverTimer = 0;
      el.addEventListener("mouseenter", () => {
        hoverTimer = window.setTimeout(() => {
          const box = el.getBoundingClientRect();
          const score = el.dataset.score ? Number(el.dataset.score) : null;
          handlers.current.onHoverProject?.({ id, x: box.left + box.width / 2, y: box.top, score });
        }, 180);
      });
      el.addEventListener("mouseleave", () => { window.clearTimeout(hoverTimer); handlers.current.onHoverProject?.(null); });
      const marker = new maplibregl.Marker({ element: el, anchor: "bottom" })
        .setLngLat(f.geometry.coordinates as [number, number]).addTo(map);
      markers.current.set(id, { marker, el, nearest: (p.nearest as Record<string, { km: number }>) ?? {} });
    }
  }, [projects.data]);

  // The buyer's score on every project marker, as soon as they've picked what matters.
  useEffect(() => {
    for (const { el, nearest } of markers.current.values()) {
      const badge = el.querySelector(".pill-score") as HTMLElement | null;
      if (!badge) continue;
      const result = scoreAmenities.length && Object.keys(nearest).length ? scoreHome(nearest as never, scoreAmenities) : null;
      if (!result || result.score === null) { badge.hidden = true; delete el.dataset.score; continue; }
      badge.hidden = false;
      el.dataset.score = String(result.score);
      badge.textContent = `${result.score}%`;
      badge.className = `pill-score ${result.score >= 70 ? "good" : result.score >= 45 ? "mid" : "low"}`;
      badge.title = `Your fit: ${result.score} out of 100, from distance to ${scoreAmenities.join(", ").replace(/_/g, " ")}`;
    }
  }, [scoreAmenities, projects.data]);

  // Let the page read the visible area.
  useEffect(() => {
    onReady?.(() => {
      const b = mapRef.current?.getBounds();
      return b ? [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()] : null;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Numbered markers for the areas an answer named; fit the map to them.
  const rankedMarkers = useRef<maplibregl.Marker[]>([]);
  useEffect(() => {
    const map = mapRef.current;
    for (const m of rankedMarkers.current) m.remove();
    rankedMarkers.current = [];
    if (!map || !ranked.length) return;
    ranked.forEach((r, i) => {
      const el = document.createElement("button");
      el.type = "button";
      el.className = "rank-pin";
      el.textContent = String(i + 1);
      el.title = r.name;
      el.setAttribute("aria-label", `${i + 1}. ${r.name}`);
      el.addEventListener("click", (e) => { e.stopPropagation(); handlers.current.onSelect({ kind: "locality", id: r.id }); });
      rankedMarkers.current.push(new maplibregl.Marker({ element: el }).setLngLat([r.lon, r.lat]).addTo(map));
    });
    const lons = ranked.map((r) => r.lon), lats = ranked.map((r) => r.lat);
    map.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]],
      { padding: { top: 110, bottom: 60, left: window.innerWidth > 720 ? 420 : 30, right: panelOpen ? 440 : 60 }, maxZoom: 13.5, duration: 900 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ranked]);

  // Fade projects outside the buyer's budget.
  useEffect(() => {
    for (const { el } of markers.current.values()) {
      const min = Number(el.dataset.min) || null;
      const max = Number(el.dataset.max) || min;
      const out = !!budget && min !== null && ((budget.max != null && min > budget.max) || (budget.min != null && (max ?? min) < budget.min));
      el.classList.toggle("is-out", out);
      el.title = out ? `${el.title.replace(/ · outside your budget$/, "")} · outside your budget` : el.title.replace(/ · outside your budget$/, "");
    }
  }, [budget, projects.data]);

  // Fly to a place when asked.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !focus) return;
    const pad = padding(panelOpen);
    if (focus.instant && focus.center) map.jumpTo({ center: focus.center, zoom: focus.zoom ?? 13, padding: pad });
    else if (focus.bbox) map.fitBounds(focus.bbox, { padding: pad, maxZoom: 13, duration: 1100 });
    else if (focus.center) map.flyTo({ center: focus.center, zoom: focus.zoom ?? 13, padding: pad, duration: 1100, essential: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus?.key]);

  const showPills = zoom >= LOCALITY_MIN - 1 && visible.projects;
  return (
    <div className={`map ${showPills ? "" : "hide-pills"} ${zoom >= 12 ? "pills-full" : ""}`}>
      <div ref={box} className="map-canvas" />
      {tip && !hideTip && (
        <div className="tip" style={{ left: tip.x, top: tip.y }} role="status">
          <b>{tip.title}</b>
          <span>{tip.sub}</span>
          {tip.more && <small>{tip.more}</small>}
        </div>
      )}
    </div>
  );
}
