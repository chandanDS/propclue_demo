// The overlay layers PropClue draws on top of the basemap, and the zoom ladder that decides
// what lights up under the mouse. Changing the basemap wipes custom layers, so addOverlays is
// safe to call again after every style load.
import type { Map as MapLibre, ExpressionSpecification, GeoJSONSource } from "maplibre-gl";

export const BASEMAPS = {
  light: { label: "Light", url: "https://tiles.openfreemap.org/styles/positron" },
  streets: { label: "Streets", url: "https://tiles.openfreemap.org/styles/liberty" },
  dark: { label: "Dark", url: "https://tiles.openfreemap.org/styles/dark" },
} as const;
export type Basemap = keyof typeof BASEMAPS;

// Zoom ladder. Below STATE_MAX the state is what you point at; then the district; from
// LOCALITY_MIN the localities and projects take over and boundaries become thin outlines.
export const STATE_MAX = 5;
export const LOCALITY_MIN = 9;
// Where official wards exist (Bengaluru), corporations take over at LOCALITY_MIN and wards here.
export const WARD_MIN = 10.3;
// Street level: chosen amenities and 3D buildings appear from here.
export const POI_MIN = 12.5;

export const COLOURS = {
  accent: "#0d9488",
  accentDark: "#0f766e",
  hover: "#0f766e",
  boundary: "#5b6b73",
  missing: "#b8c0c4",
  metro: "#7c3aed",
  metroPlanned: "#a78bfa",
  poi: { school: "#2563eb", hospital: "#dc2626", mall: "#d97706", office: "#475569", dining: "#db2777", park: "#16a34a" } as Record<string, string>,
};

// Price per sq ft colours for localities, relative to their own city. A fixed scale turned all of
// Mumbai the darkest shade, so each area is coloured by where its rate falls among its city's
// rates (price_rank, 0 cheapest to 1 dearest). Values are generated estimates, and the legend says so.
export const PRICE_COLOURS = ["#d9f2ec", "#99dccb", "#4fb8a3", "#1c8f7c", "#0b5d52"];

const priceColour = [
  "case", ["!=", ["typeof", ["get", "price_rank"]], "number"], COLOURS.missing,
  ["interpolate", ["linear"], ["get", "price_rank"], ...PRICE_COLOURS.flatMap((c, i) => [i / (PRICE_COLOURS.length - 1), c])],
] as unknown as ExpressionSpecification;

export interface CityPrices { min: number; median: number; max: number }
/** Price range per city in the data, filled by rankPrices. Keys are the data's city names. */
export const CITY_PRICES: Record<string, CityPrices> = {};

// Wards carry no city; official wards exist only for Bengaluru.
const cityOf = (p: GeoJSON.GeoJsonProperties): string | null => (p?.city as string | undefined) ?? (p?.level === "ward" ? "Bangalore" : null);

/** Copies of the collections with price_rank and a short price label on every priced feature. */
export function rankPrices(collections: (GeoJSON.FeatureCollection | undefined)[], label: (v: number) => string): (GeoJSON.FeatureCollection | undefined)[] {
  const byCity: Record<string, number[]> = {};
  for (const fc of collections) for (const f of fc?.features ?? []) {
    const v = f.properties?.price_psf; const city = cityOf(f.properties);
    if (typeof v === "number" && city) (byCity[city] ??= []).push(v);
  }
  for (const [city, values] of Object.entries(byCity)) {
    values.sort((a, b) => a - b);
    CITY_PRICES[city] = { min: values[0], median: values[Math.floor(values.length / 2)], max: values[values.length - 1] };
  }
  // Rank by position among the city's sorted rates, so one very dear area cannot wash out the rest.
  const rank = (values: number[], v: number) => {
    let lo = 0, hi = values.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (values[mid] < v) lo = mid + 1; else hi = mid; }
    return values.length > 1 ? lo / (values.length - 1) : 0.5;
  };
  return collections.map((fc) => fc && { ...fc, features: fc.features.map((f) => {
    const v = f.properties?.price_psf; const city = cityOf(f.properties);
    if (typeof v !== "number" || !city) return f;
    return { ...f, properties: { ...f.properties, price_rank: Math.min(1, rank(byCity[city], v)), price_label: `${label(v)}/sq ft` } };
  }) });
}

const state = (key: string): ExpressionSpecification => ["boolean", ["feature-state", key], false];

export interface OverlayData {
  states?: GeoJSON.FeatureCollection;
  districts?: GeoJSON.FeatureCollection;
  corporations?: GeoJSON.FeatureCollection;
  wards?: GeoJSON.FeatureCollection;
  localities?: GeoJSON.FeatureCollection;
  areas?: GeoJSON.FeatureCollection;
  metro?: GeoJSON.FeatureCollection;
  metroLines?: GeoJSON.FeatureCollection;
  links?: GeoJSON.FeatureCollection;
  pois?: GeoJSON.FeatureCollection;
}

const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

/** The layer under the label layers of the basemap, so our shapes sit below place names. */
function beforeLabels(map: MapLibre): string | undefined {
  return map.getStyle().layers.find((l) => l.type === "symbol")?.id;
}

export function addOverlays(map: MapLibre, data: OverlayData, dark: boolean): void {
  const before = beforeLabels(map);
  const ink = dark ? "#e2e8f0" : "#1f2a30";
  const halo = dark ? "#0f172a" : "#ffffff";

  for (const [id, fc] of Object.entries({ states: data.states, districts: data.districts, corporations: data.corporations, wards: data.wards, localities: data.localities, areas: data.areas,
    metro: data.metro, metroLines: data.metroLines, links: data.links, pois: data.pois })) {
    if (!map.getSource(id)) map.addSource(id, { type: "geojson", data: fc ?? EMPTY, promoteId: "id" });
  }

  // States: pointable below STATE_MAX, outlines stay visible beyond.
  map.addLayer({ id: "states-fill", type: "fill", source: "states", maxzoom: STATE_MAX, paint: {
    "fill-color": COLOURS.accent,
    "fill-opacity": ["case", state("selected"), 0.22, state("hover"), 0.16, 0.0],
  } }, before);
  map.addLayer({ id: "states-line", type: "line", source: "states", paint: {
    "line-color": ["case", state("selected"), COLOURS.accentDark, state("hover"), COLOURS.hover, COLOURS.boundary],
    "line-width": ["interpolate", ["linear"], ["zoom"],
      3, ["case", state("selected"), 2.6, state("hover"), 2.2, 0.6],
      8, ["case", state("selected"), 2.6, state("hover"), 2.2, 1.4]],
    "line-opacity": ["interpolate", ["linear"], ["zoom"], 3, 0.55, 9, 0.35],
  } }, before);

  // Districts: pointable from STATE_MAX to LOCALITY_MIN.
  map.addLayer({ id: "districts-fill", type: "fill", source: "districts", minzoom: STATE_MAX, maxzoom: LOCALITY_MIN, paint: {
    "fill-color": COLOURS.accent,
    "fill-opacity": ["case", state("selected"), 0.2, state("hover"), 0.14, 0.0],
  } }, before);
  map.addLayer({ id: "districts-line", type: "line", source: "districts", minzoom: STATE_MAX - 0.5, paint: {
    "line-color": ["case", state("selected"), COLOURS.accentDark, state("hover"), COLOURS.hover, COLOURS.boundary],
    "line-width": ["case", state("selected"), 2.4, state("hover"), 2, 0.7],
    "line-opacity": ["interpolate", ["linear"], ["zoom"], STATE_MAX - 0.5, 0, STATE_MAX, 0.5, 12, 0.3],
    "line-dasharray": [3, 2],
  } }, before);

  // Bengaluru: city corporations, then official GBA wards.
  map.addLayer({ id: "corporations-fill", type: "fill", source: "corporations", minzoom: LOCALITY_MIN - 0.5, maxzoom: WARD_MIN, paint: {
    "fill-color": COLOURS.accent,
    "fill-opacity": ["case", state("selected"), 0.18, state("hover"), 0.12, 0.0],
  } }, before);
  map.addLayer({ id: "wards-fill", type: "fill", source: "wards", minzoom: WARD_MIN - 0.5, paint: {
    "fill-color": priceColour,
    "fill-opacity": ["interpolate", ["linear"], ["zoom"], WARD_MIN - 0.5, 0,
      WARD_MIN, ["case", state("selected"), 0.7, state("hover"), 0.62, 0.38],
      16, ["case", state("selected"), 0.45, state("hover"), 0.38, 0.12]],
  } }, before);
  map.addLayer({ id: "wards-line", type: "line", source: "wards", minzoom: WARD_MIN - 0.5, paint: {
    "line-color": ["case", state("selected"), COLOURS.accentDark, state("hover"), COLOURS.hover, "#ffffff"],
    "line-width": ["interpolate", ["linear"], ["zoom"],
      10, ["case", state("selected"), 3, state("hover"), 2.4, 0.8],
      15, ["case", state("selected"), 3.4, state("hover"), 2.6, 1.6]],
    "line-opacity": ["interpolate", ["linear"], ["zoom"], WARD_MIN - 0.5, 0, WARD_MIN, 0.95],
  } }, before);
  map.addLayer({ id: "corporations-line", type: "line", source: "corporations", minzoom: LOCALITY_MIN - 1, paint: {
    "line-color": ["case", state("selected"), COLOURS.accentDark, state("hover"), COLOURS.hover, "#35515c"],
    "line-width": ["interpolate", ["linear"], ["zoom"],
      8, ["case", state("selected"), 2.8, state("hover"), 2.4, 1.2],
      14, ["case", state("selected"), 3.2, state("hover"), 2.6, 2.2]],
    "line-opacity": 0.75,
  } }, before);
  map.addLayer({ id: "wards-label", type: "symbol", source: "wards", minzoom: 12.2, layout: {
    "text-field": ["get", "name"], "text-size": ["interpolate", ["linear"], ["zoom"], 12, 10.5, 16, 13],
    "text-font": ["Noto Sans Italic"], "text-max-width": 8, "text-optional": true, "text-padding": 4,
  }, paint: { "text-color": dark ? "#9fb3bb" : "#4b6670", "text-halo-color": halo, "text-halo-width": 1.4 } });

  // Locality areas, coloured by price. Drawn by the pipelines until official shapes exist.
  map.addLayer({ id: "areas-fill", type: "fill", source: "areas", minzoom: LOCALITY_MIN - 1.5, paint: {
    "fill-color": priceColour,
    "fill-opacity": ["interpolate", ["linear"], ["zoom"], LOCALITY_MIN - 1.5, 0,
      LOCALITY_MIN - 0.5, ["case", state("selected"), 0.72, state("hover"), 0.66, 0.42],
      15, ["case", state("selected"), 0.5, state("hover"), 0.42, 0.2]],
  } }, before);
  map.addLayer({ id: "areas-line", type: "line", source: "areas", minzoom: LOCALITY_MIN - 1, paint: {
    "line-color": ["case", state("selected"), COLOURS.accentDark, state("hover"), COLOURS.hover, "#ffffff"],
    "line-width": ["interpolate", ["linear"], ["zoom"],
      9, ["case", state("selected"), 2.8, state("hover"), 2.2, 0.6],
      14, ["case", state("selected"), 2.8, state("hover"), 2.2, 1.4]],
    "line-opacity": ["interpolate", ["linear"], ["zoom"], LOCALITY_MIN - 1, 0, LOCALITY_MIN, 0.9],
  } }, before);

  // Localities without an area yet stay as soft circles.
  map.addLayer({ id: "localities-circle", type: "circle", source: "localities", minzoom: LOCALITY_MIN - 1.5,
    filter: ["all", ["!=", ["get", "has_area"], true], ["!=", ["get", "in_ward"], true]], paint: {
    "circle-color": priceColour,
    "circle-radius": ["interpolate", ["linear"], ["zoom"], 7.5, 2.5, 10, 6, 13, 12, 16, 20],
    "circle-opacity": ["interpolate", ["linear"], ["zoom"], 7.5, 0.0, 8.5, 0.75, 14, 0.55],
    "circle-stroke-color": ["case", state("selected"), COLOURS.accentDark, state("hover"), COLOURS.hover, "#ffffff"],
    "circle-stroke-width": ["case", state("selected"), 3, state("hover"), 2.5, 1],
    "circle-stroke-opacity": ["interpolate", ["linear"], ["zoom"], 7.5, 0, 8.5, 0.9],
  } });
  map.addLayer({ id: "localities-label", type: "symbol", source: "localities", minzoom: 11.5, layout: {
    "text-field": ["format", ["get", "name"], {}, ["case", ["has", "price_label"], "\n", ""], {},
      ["coalesce", ["get", "price_label"], ""], { "font-scale": 0.9, "text-font": ["literal", ["Noto Sans Regular"]] }],
    "text-size": 12, "text-offset": ["case", ["get", "in_ward"], ["literal", [0, 0]], ["literal", [0, 1.4]]],
    "text-anchor": ["case", ["get", "in_ward"], "center", "top"],
    "text-font": ["Noto Sans Bold"], "text-max-width": 9, "text-optional": true,
  }, paint: { "text-color": ink, "text-halo-color": halo, "text-halo-width": 1.4, "text-opacity": 0.85 } });

  // Metro lines in their own colours. Faint until a station or line is picked, like Google Maps.
  const lineColour = ["coalesce", ["get", "colour"], COLOURS.metro] as unknown as ExpressionSpecification;
  map.addLayer({ id: "metro-lines", type: "line", source: "metroLines", minzoom: 8,
    filter: ["!=", ["get", "status"], "planned"], layout: { "line-cap": "round", "line-join": "round" }, paint: {
      "line-color": lineColour,
      "line-width": ["interpolate", ["linear"], ["zoom"], 8, ["case", state("active"), 3, 1.2], 14, ["case", state("active"), 6, 2.6]],
      "line-opacity": ["case", state("active"), 1, state("hover"), 0.85, ["boolean", ["feature-state", "dim"], false], 0.12, 0.32],
    } });
  map.addLayer({ id: "metro-lines-planned", type: "line", source: "metroLines", minzoom: 9,
    filter: ["==", ["get", "status"], "planned"], layout: { "line-cap": "round" }, paint: {
      "line-color": lineColour, "line-dasharray": [1.5, 1.5],
      "line-width": ["interpolate", ["linear"], ["zoom"], 9, ["case", state("active"), 2.6, 1], 14, ["case", state("active"), 4.5, 2]],
      "line-opacity": ["case", state("active"), 0.95, 0.25],
    } });

  // Nearest places from the selected home (dashed lines and labelled dots), or the amenities
  // inside a selected area (dots only).
  map.addLayer({ id: "links-line", type: "line", source: "links", filter: ["==", ["geometry-type"], "LineString"],
    layout: { "line-cap": "round" }, paint: {
      "line-color": ["coalesce", ["get", "colour"], COLOURS.accentDark], "line-width": 2, "line-dasharray": [2, 2], "line-opacity": 0.85,
    } });
  map.addLayer({ id: "links-dot", type: "circle", source: "links", filter: ["==", ["geometry-type"], "Point"], paint: {
    // Area amenities are many and small; a project's nearest places are few and bold.
    "circle-color": ["coalesce", ["get", "colour"], COLOURS.accentDark], "circle-radius": ["case", ["boolean", ["get", "area"], false], 5.5, 7],
    "circle-stroke-color": "#ffffff", "circle-stroke-width": ["case", ["boolean", ["get", "area"], false], 2, 2.5],
  } });
  map.addLayer({ id: "links-label", type: "symbol", source: "links", filter: ["==", ["geometry-type"], "Point"], layout: {
    "text-field": ["get", "label"], "text-size": 11.5, "text-offset": [0, 1.2], "text-anchor": "top",
    "text-font": ["Noto Sans Bold"], "text-max-width": 12, "text-allow-overlap": false,
  }, paint: { "text-color": ink, "text-halo-color": halo, "text-halo-width": 1.6 } });

  // Metro stations, in their line's colour when known.
  map.addLayer({ id: "metro-circle", type: "circle", source: "metro", minzoom: 10, paint: {
    "circle-color": ["case", ["==", ["get", "status"], "open"], lineColour, "#ffffff"],
    "circle-stroke-color": ["case", ["==", ["get", "status"], "open"], "#ffffff", lineColour],
    "circle-stroke-width": ["case", state("hover"), 3, 1.6],
    "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 3, 14, 6.5],
  } });
  map.addLayer({ id: "metro-label", type: "symbol", source: "metro", minzoom: 12.5, layout: {
    "text-field": ["get", "name"], "text-size": 11, "text-offset": [0, 1.1], "text-anchor": "top",
    "text-font": ["Noto Sans Regular"], "text-optional": true,
  }, paint: { "text-color": lineColour, "text-halo-color": halo, "text-halo-width": 1.6 } });

  // Places nearby, loaded for the visible area when the layer is on.
  map.addLayer({ id: "pois-circle", type: "circle", source: "pois", minzoom: POI_MIN, paint: {
    "circle-color": ["match", ["get", "category"],
      ...Object.entries(COLOURS.poi).flat(), "#64748b"] as unknown as ExpressionSpecification,
    "circle-radius": ["interpolate", ["linear"], ["zoom"], 12, 2.5, 16, 5.5],
    "circle-stroke-color": "#ffffff", "circle-stroke-width": ["case", state("hover"), 2.4, 1],
    "circle-opacity": 0.9,
  } });
  map.addLayer({ id: "pois-label", type: "symbol", source: "pois", minzoom: 15, layout: {
    "text-field": ["get", "name"], "text-size": 10.5, "text-offset": [0, 0.9], "text-anchor": "top",
    "text-font": ["Noto Sans Regular"], "text-optional": true, "text-max-width": 8,
  }, paint: { "text-color": ink, "text-halo-color": halo, "text-halo-width": 1.2, "text-opacity": 0.8 } });
}

export function setData(map: MapLibre, id: keyof OverlayData, fc: GeoJSON.FeatureCollection | undefined): void {
  const source = map.getSource(id) as GeoJSONSource | undefined;
  if (source && fc) source.setData(fc);
}

/** Layer groups the layer menu switches. */
export const LAYER_GROUPS = {
  boundaries: ["states-fill", "states-line", "districts-fill", "districts-line", "corporations-fill", "corporations-line",
    "wards-fill", "wards-line", "wards-label"],
  localities: ["areas-fill", "areas-line", "localities-circle", "localities-label"],
  metro: ["metro-lines", "metro-lines-planned", "metro-circle", "metro-label"],
  pois: ["pois-circle", "pois-label"],
  projects: [] as string[],
} as const;
export type LayerGroup = keyof typeof LAYER_GROUPS;

/** Layers you can point at, in the order the top one wins. */
export const POINTABLE = ["metro-circle", "links-dot", "pois-circle", "metro-lines", "localities-circle", "wards-fill", "corporations-fill", "areas-fill",
  "districts-fill", "states-fill"];


/** 3D buildings from the basemap's own building footprints. Works on every basemap. */
export function setBuildings(map: MapLibre, on: boolean, dark: boolean): void {
  const id = "pc-buildings-3d";
  if (!on) {
    if (map.getLayer(id)) map.removeLayer(id);
    return;
  }
  if (map.getLayer(id) || !map.getSource("openmaptiles")) return;
  const before = map.getStyle().layers.find((l) => l.type === "symbol")?.id;
  map.addLayer({ id, type: "fill-extrusion", source: "openmaptiles", "source-layer": "building", minzoom: 14, paint: {
    "fill-extrusion-color": dark ? "#2c3a40" : "#e2e7e9",
    "fill-extrusion-height": ["interpolate", ["linear"], ["zoom"], 14, 0, 15, ["coalesce", ["get", "render_height"], 8]],
    "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
    "fill-extrusion-opacity": 0.85,
  } }, before);
}
