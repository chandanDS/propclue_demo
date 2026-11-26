// Typed calls to the PropClue API (api/main.py). Every path is relative, so the same build
// works behind the Vite proxy and behind nginx.

export type Level = "country" | "state" | "district" | "corporation" | "ward";
export type Kind = Level | "locality" | "project";

export interface Field {
  key: string;
  label: string;
  type: string;
  required: boolean;
  value: unknown;
  method: string | null;
  source: string | null;
  as_of: string | null;
}

export interface Crumb { id: string; name: string; level: Level }

export interface PlaceDetail {
  id: string;
  name: string;
  level: Level;
  bbox: [number, number, number, number] | null;
  chain: Crumb[];
  children: Crumb[];
  counts: Record<string, number>;
  median_locality_price_psf: { value: number; localities: number; method: string } | null;
  fields: Field[];
  updated_at: string | null;
  attrs?: { ward_number?: string; corporation?: string; zone?: string; assembly?: string };
  localities?: { id: string; name: string }[];
  projects?: { id: string; name: string }[];
  lat?: number | null;
  lon?: number | null;
}

export interface LocalityDetail {
  id: string;
  name: string;
  lat: number | null;
  lon: number | null;
  chain: Crumb[];
  fields: Field[];
  boundary: { method: string; note: string; bbox: [number, number, number, number] } | null;
  projects: { id: string; name: string }[];
}

export interface NearbyPlace {
  km: number; minutes?: number; road_km?: number; method?: "routed" | "estimated"; name: string; osm_id?: string;
  lat?: number; lon?: number; status?: string;
}

export interface ProjectDetail {
  id: string;
  name: string;
  lat: number | null;
  lon: number | null;
  chain: Crumb[];
  fields: Field[];
  nearby: { method: string; computed_at: string | null; places: Record<string, NearbyPlace | null> } | null;
}

export interface AreaAmenities extends GeoJSON.FeatureCollection {
  counts: Record<string, number>;
  reach: "boundary" | "circle";
  truncated: boolean;
}

export interface NearestResult {
  lat: number;
  lon: number;
  nearest: Record<string, NearbyPlace & { lat?: number; lon?: number }>;
  within_1km: Record<string, number>;
  method: string;
}

export interface SearchHit { id: string; kind: Kind; name: string; hint: string | null; lat: number | null; lon: number | null }

export class ApiError extends Error {}

async function get<T>(path: string): Promise<T> {
  const response = await fetch(path, { credentials: "same-origin" });
  if (!response.ok) {
    let message = "Something went wrong loading this. Try again in a moment.";
    try {
      const body = await response.json();
      if (body?.error) message = body.error;
    } catch { /* keep the default message */ }
    throw new ApiError(message);
  }
  return response.json() as Promise<T>;
}

export const api = {
  places: (level: Level) => get<GeoJSON.FeatureCollection>(`/api/places?level=${level}`),
  place: (id: string) => get<PlaceDetail>(`/api/places/${encodeURIComponent(id)}`),
  localities: () => get<GeoJSON.FeatureCollection>("/api/localities"),
  localityAreas: () => get<GeoJSON.FeatureCollection>("/api/locality-areas"),
  locality: (id: string) => get<LocalityDetail>(`/api/localities/${encodeURIComponent(id)}`),
  projects: () => get<GeoJSON.FeatureCollection>("/api/projects"),
  project: (id: string) => get<ProjectDetail>(`/api/projects/${encodeURIComponent(id)}`),
  metro: () => get<GeoJSON.FeatureCollection>("/api/metro"),
  metroLines: () => get<GeoJSON.FeatureCollection>("/api/metro-lines"),
  areaAmenities: (kind: "place" | "locality", id: string, categories: string[]) =>
    get<AreaAmenities>(`/api/area-amenities?kind=${kind}&id=${encodeURIComponent(id)}&categories=${categories.join(",")}`),
  nearest: (lat: number, lon: number) => get<NearestResult>(`/api/nearest?lat=${lat.toFixed(5)}&lon=${lon.toFixed(5)}`),
  methods: () => get<Record<string, string>>("/api/methods"),
  pois: (bbox: [number, number, number, number], categories: string[]) =>
    get<GeoJSON.FeatureCollection & { truncated?: boolean }>(
      `/api/pois?bbox=${bbox.map((n) => n.toFixed(5)).join(",")}&categories=${categories.join(",")}`),
  search: (q: string) => get<SearchHit[]>(`/api/search?q=${encodeURIComponent(q)}`),
};
