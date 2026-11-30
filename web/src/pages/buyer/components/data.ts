import type { CareSummary } from "../../../lib/care";
// Types and small hooks shared by the buyer pages: the catalogue shapes from api/buyer.py, the
// compare tray, favourites, and travel estimates.
import { useCallback, useSyncExternalStore } from "react";
import { useLocation, useNavigate } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import type { NearbyPlace } from "../../../api";
import { useAuth } from "../../../lib/auth";
import { http } from "../../../lib/http";
import type { Amenity } from "../../../lib/profile";
import { scoreHome, type HomeScore, type Nearest } from "../../../lib/score";
import { useToast } from "../../../ui/kit";

export interface Photo { url: string; thumb: string; label: string }
export interface NearbyBlock { places: Record<string, NearbyPlace | null>; method: string; computed_at: string | null }

export interface ListingCard {
  show_price: boolean;
  take_visits: boolean;
  take_enquiries: boolean;
  listing_source: "builder" | "catalogue";
  builder_claimed: boolean;
  approved_at: string | null;
  unit_types: { Configuration?: string; "Carpet area (sq ft)"?: number | null; "Price from (₹ L)"?: number | null; "Units available"?: number | null }[];
  amenities: string[];
  banks: string[];
  id: number;
  name: string;
  builder: string | null;
  type: string | null;
  type_label: string | null;
  status: string | null;
  status_label: string | null;
  price_min: number | null;
  price_max: number | null;
  units: number | null;
  possession: string | null;
  ready: boolean;
  rera_registered: boolean;
  city_slug: string;
  city: string;
  locality: string | null;
  area_slug: string | null;
  configurations: string[];
  area_sqft: string | null;
  sample_fields: string[];
  has_sample: boolean;
  representative_photos: boolean;
  pipeline_id: string | null;
  on_map: boolean;
  point: [number, number] | null;
  nearby: NearbyBlock | null;
  updated_at: string | null;
  photos: Photo[];
  photo_count: number;
  favourite?: boolean;
}

export interface City { slug: string; name: string; projects: number }

export interface BuyerRequest {
  care?: CareSummary;
  id: number;
  kind: "visit" | "enquiry";
  kind_label: string;
  listing_id: number;
  project_name: string;
  builder_name: string;
  locality: string;
  status: string;
  open: boolean;
  closed: boolean;
  when: string | null;
  visitors: number;
  message: string;
  created_at: string;
  updated_at: string;
  updated_text: string;
  steps: { status: string; done: boolean }[];
  events: { actor: string; status: string; note: string; at: string }[];
}

export interface ListingDetail extends ListingCard {
  documents?: Record<string, string>;
  media?: Record<string, string[]>;
  media_files?: Record<string, { url: string; name: string; content_type: string }[]>;
  description?: string | null;
  slug: string | null;
  rera_number: string | null;
  address: string | null;
  area_note: string | null;
  details: Record<string, unknown>;
  is_top_builder: boolean | null;
  links: { project?: string; brochure?: string; floor_plan?: string };
  facts: { label: string; key?: string; value?: string | null; sample: boolean }[];
  detail_rows: { key: string; label: string; value: string; list: string[] | null }[];
  photo_note: string | null;
  requests: BuyerRequest[];
  slots: string[];
  earliest_visit: string;
  latest_visit: string;
}

export interface MatrixCell { text: string; mark: "best" | "worst" | null; missing: boolean }
export interface MatrixSection { title: string; generated?: boolean; rows: { label: string; hint: string; tag: string; cells: MatrixCell[] }[] }

/** Server times are UTC without a zone. */
export function when(iso: string, withTime = false): string {
  const date = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + "Z");
  return date.toLocaleString("en-IN", withTime ? { dateStyle: "medium", timeStyle: "short" } : { dateStyle: "medium" });
}

// ---------- compare tray: up to four projects, kept in this browser ----------
const TRAY_KEY = "pc.compare.tray";
export const TRAY_MAX = 4;
const listeners = new Set<() => void>();

function readTray(): number[] {
  try {
    const ids = JSON.parse(localStorage.getItem(TRAY_KEY) ?? "[]");
    return Array.isArray(ids) ? ids.filter((n) => Number.isInteger(n)).slice(0, TRAY_MAX) : [];
  } catch {
    return [];
  }
}
let snapshot = readTray();
function writeTray(ids: number[]) {
  try { localStorage.setItem(TRAY_KEY, JSON.stringify(ids)); } catch { /* private mode: lasts this visit */ }
  snapshot = ids;
  listeners.forEach((l) => l());
}
if (typeof window !== "undefined") {
  window.addEventListener("storage", (e) => { if (e.key === TRAY_KEY) { snapshot = readTray(); listeners.forEach((l) => l()); } });
}

export function useTray() {
  const tray = useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, () => snapshot);
  const toast = useToast();
  const toggle = useCallback((id: number) => {
    if (snapshot.includes(id)) { writeTray(snapshot.filter((x) => x !== id)); return; }
    if (snapshot.length >= TRAY_MAX) { toast("You can compare up to four projects. Remove one first.", "bad"); return; }
    writeTray([...snapshot, id]);
  }, [toast]);
  return { tray, toggle, set: writeTray, clear: () => writeTray([]) };
}

// ---------- favourites and other buyer-only actions ----------

/** Run an action that needs a buyer account. Visitors go to sign in first and come back here. */
export function useBuyerAction() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const toast = useToast();
  return useCallback((run: () => void) => {
    if (!user) { navigate(`/signin?next=${encodeURIComponent(location.pathname + location.search)}`); return; }
    if (user.role !== "buyer" && user.role !== "admin") { toast("This is for buyer accounts. Sign in as a buyer to use it.", "bad"); return; }
    run();
  }, [user, navigate, location, toast]);
}

export function useFavourite() {
  const client = useQueryClient();
  const toast = useToast();
  const guard = useBuyerAction();
  return useCallback((id: number, name: string, on: boolean) => guard(async () => {
    try {
      if (on) await http.put(`/api/me/favourites/${id}`);
      else await http.del(`/api/me/favourites/${id}`);
      toast(on ? `Saved ${name} to your favourites.` : "Removed from favourites.");
      client.invalidateQueries({ queryKey: ["catalogue"] });
      client.invalidateQueries({ queryKey: ["listing", id] });
      client.invalidateQueries({ queryKey: ["saved"] });
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  }), [client, toast, guard]);
}

// ---------- the buyer's fit and travel ----------

export function fitFor(nearby: NearbyBlock | null | undefined, priorities: Amenity[] | undefined): HomeScore | null {
  if (!nearby?.places) return null;
  const nearest: Partial<Record<Amenity, Nearest | null>> = {};
  for (const [key, place] of Object.entries(nearby.places)) {
    if (place) nearest[key as Amenity] = { km: place.km, minutes: place.minutes, name: place.name };
  }
  return scoreHome(nearest, priorities ?? []);
}

// Same estimate as pipelines/ondemand.py: straight line x 1.35 for roads, at 22 km/h in the city.
const ROAD_FACTOR = 1.35;
const CITY_SPEED_KMPH = 22;

export function straightKm(a: [number, number], b: [number, number]): number {
  const [lat1, lon1] = a, [lat2, lon2] = b;
  const p1 = (lat1 * Math.PI) / 180, p2 = (lat2 * Math.PI) / 180;
  const h = Math.sin((p2 - p1) / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(((lon2 - lon1) * Math.PI) / 360) ** 2;
  return 6371 * 2 * Math.asin(Math.sqrt(h));
}

export function travelMinutes(km: number): number {
  return Math.max(1, Math.round((km * ROAD_FACTOR) / CITY_SPEED_KMPH * 60));
}

// ---------- cities: the profile uses everyday names, the catalogue uses slugs ----------
const CITY_ALIASES: Record<string, string> = { bengaluru: "bangalore", "delhi ncr": "delhi", gurugram: "delhi", noida: "delhi" };

export function cityFor(name: string | undefined, cities: City[]): string {
  if (!name) return "";
  const key = name.trim().toLowerCase();
  const slug = CITY_ALIASES[key] ?? key.replace(/\s+/g, "-");
  return cities.find((c) => c.slug === slug || c.name.toLowerCase() === key)?.slug ?? "";
}

export function mapLink(pipelineId: string): string {
  return `/map?at=project:${encodeURIComponent(pipelineId)}`;
}

// Areas picked for comparison, kept on this device so "Compare" on the map adds to the same set.
const AREA_TRAY_KEY = "pc.compare.areas";
export const AREA_TRAY_MAX = 4;
export function readAreaTray(): string[] {
  try {
    const slugs = JSON.parse(localStorage.getItem(AREA_TRAY_KEY) ?? "[]");
    return Array.isArray(slugs) ? slugs.filter((s) => typeof s === "string").slice(0, AREA_TRAY_MAX) : [];
  } catch { return []; }
}
export function writeAreaTray(slugs: string[]) {
  try { localStorage.setItem(AREA_TRAY_KEY, JSON.stringify(slugs.slice(0, AREA_TRAY_MAX))); } catch { /* private mode */ }
}
