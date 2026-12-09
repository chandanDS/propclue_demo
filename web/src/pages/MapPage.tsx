import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { api, type Kind, type LocalityDetail, type PlaceDetail, type ProjectDetail, type SearchHit } from "../api";
import { MapView, type Focus, type Selection } from "../map/MapView";
import { CITY_PRICES, type Basemap, type LayerGroup } from "../map/layers";
import { Panel } from "../panels/Panel";
import { useBuyerProfile, type Amenity } from "../lib/profile";
import { AccountMenu, Bell, Brand } from "../shell/AppShell";
import { AmenityMenu, POI_AMENITIES } from "../ui/AmenityMenu";
import { AskPanel, type Ranked } from "../ui/AskPanel";
import { HoverCard } from "../panels/ProjectHero";
import { LayerMenu, Legend } from "../ui/LayerMenu";
import { SearchBox } from "../ui/SearchBox";
import { CITIES } from "./Onboarding";

const KINDS: Kind[] = ["country", "state", "district", "corporation", "ward", "locality", "project"];
const ZOOM_FOR: Partial<Record<Kind, number>> = { locality: 14, project: 15.2 };

function readSelection(value: string | null): Selection | null {
  if (!value) return null;
  const at = value.indexOf(":");
  const kind = value.slice(0, at) as Kind;
  const id = value.slice(at + 1);
  return KINDS.includes(kind) && id ? { kind, id } : null;
}

const DATA_CITY: Record<string, string> = { Bengaluru: "Bangalore", "Delhi NCR": "Delhi" };

// The covered city closest to a point, if one is within 300 km. Further away, the caller keeps its default.
function nearestCity(lon: number, lat: number): (typeof CITIES)[number] | null {
  const rad = Math.PI / 180;
  const km = ([clon, clat]: [number, number]) => {
    const a = Math.sin((clat - lat) * rad / 2) ** 2
      + Math.cos(lat * rad) * Math.cos(clat * rad) * Math.sin((clon - lon) * rad / 2) ** 2;
    return 12742 * Math.asin(Math.sqrt(a));
  };
  let best: (typeof CITIES)[number] | null = null;
  let bestKm = 300;
  for (const c of CITIES) { const d = km(c[1]); if (d < bestKm) { best = c; bestKm = d; } }
  return best;
}

function load<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? { ...fallback, ...JSON.parse(raw) } : fallback;
  } catch {
    return fallback;
  }
}

function save(key: string, value: unknown) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private mode: keep going */ }
}

export default function MapPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const { profile, shouldAsk } = useBuyerProfile();
  const selection = useMemo(() => readSelection(params.get("at")), [params]);
  const [focus, setFocus] = useState<Focus | null>(null);
  const prefs = load("pc.map", { basemap: "light" as Basemap,
    visible: { boundaries: true, localities: true, projects: true, metro: true, pois: true } as Record<LayerGroup, boolean>,
    amenities: null as Amenity[] | null, street3d: true, seenPriorities: "" });
  const [basemap, setBasemap] = useState<Basemap>(prefs.basemap);
  const [visible, setVisible] = useState(prefs.visible);
  const [amenities, setAmenities] = useState<Amenity[]>(prefs.amenities ?? profile?.priorities ?? ["school", "hospital", "metro"]);
  const [buildings3d, setBuildings3d] = useState<boolean>(prefs.street3d);
  const [links, setLinks] = useState<GeoJSON.FeatureCollection | null>(null);
  const askParam = params.get("ask");
  const [askOpen, setAskOpen] = useState(Boolean(askParam));
  const [ranked, setRanked] = useState<Ranked[]>([]);
  const [hover, setHoverNow] = useState<{ id: string; x: number; y: number; score: number | null } | null>(null);
  // Leaving a marker waits a moment, so the pointer can travel onto its card.
  const hoverTimer = useRef(0);
  const setHover = useCallback((next: typeof hover) => {
    window.clearTimeout(hoverTimer.current);
    if (next) setHoverNow(next);
    else hoverTimer.current = window.setTimeout(() => setHoverNow(null), 350);
  }, []);
  const [center, setCenter] = useState<[number, number] | null>(null);
  // The legend shows the rates of the city in view. The data spells two cities differently.
  const legendCity = center ? nearestCity(center[0], center[1]) : null;
  const dataCity = legendCity ? (DATA_CITY[legendCity[0]] ?? legendCity[0]) : null;
  const legendPrices = dataCity && CITY_PRICES[dataCity] ? { city: legendCity![0], range: CITY_PRICES[dataCity] } : null;
  const boundsRef = useRef<() => [number, number, number, number] | null>(() => null);
  const client = useQueryClient();

  const priorities = profile?.priorities?.join() ?? "";
  const [seenPriorities, setSeenPriorities] = useState(prefs.seenPriorities);
  useEffect(() => save("pc.map", { basemap, visible, amenities, street3d: buildings3d, seenPriorities }),
    [basemap, visible, amenities, buildings3d, seenPriorities]);
  // New or edited priorities from the questions replace the amenities on the map, once.
  useEffect(() => {
    if (priorities && priorities !== seenPriorities && profile?.priorities) {
      setAmenities(profile.priorities);
      setSeenPriorities(priorities);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [priorities]);

  // A first-time buyer goes through the questions before the map, once.
  useEffect(() => {
    if (shouldAsk && !params.get("at") && !params.get("ask")) navigate(`/start?next=${encodeURIComponent("/map" + window.location.search)}`, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shouldAsk]);

  const flyTo = useCallback(async (sel: Selection) => {
    const queryFn = (): Promise<PlaceDetail | LocalityDetail | ProjectDetail> =>
      sel.kind === "project" ? api.project(sel.id) : sel.kind === "locality" ? api.locality(sel.id) : api.place(sel.id);
    try {
      const data = await client.fetchQuery({ queryKey: [sel.kind, sel.id], queryFn });
      if ("bbox" in data && data.bbox) setFocus({ key: Date.now(), bbox: data.bbox });
      else if ("lat" in data && data.lat != null && data.lon != null) {
        setFocus({ key: Date.now(), center: [data.lon, data.lat], zoom: ZOOM_FOR[sel.kind] });
      }
    } catch { /* the panel shows the error */ }
  }, [client]);

  const select = useCallback((sel: Selection, fly = true) => {
    setParams((p) => { p.set("at", `${sel.kind}:${sel.id}`); return p; });
    if (fly) void flyTo(sel);
  }, [setParams, flyTo]);

  const close = useCallback(() => { setLinks(null); setParams((p) => { p.delete("at"); return p; }); }, [setParams]);

  // Opening a link flies to the place once. Otherwise start on the chosen city, or, with no city
  // chosen, on Bengaluru and then on the covered city nearest the visitor if the browser shares where they are.
  useEffect(() => {
    if (selection) { void flyTo(selection); return; }
    const city = CITIES.find(([name]) => name === (params.get("city") ?? profile?.city));
    if (city) { setFocus({ key: Date.now(), center: city[1], zoom: city[2], instant: true }); return; }
    const [, home, homeZoom] = CITIES[0];
    setFocus({ key: Date.now(), center: home, zoom: homeZoom, instant: true });
    if (!("geolocation" in navigator)) return;
    let cancelled = false;
    navigator.geolocation.getCurrentPosition((pos) => {
      if (cancelled) return;
      const near = nearestCity(pos.coords.longitude, pos.coords.latitude);
      if (near && near[0] !== CITIES[0][0]) setFocus({ key: Date.now(), center: near[1], zoom: near[2] });
    }, () => { /* refused or unavailable: stay on Bengaluru */ }, { timeout: 8000, maximumAge: 30 * 60_000 });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const onPick = (hit: SearchHit) => select({ kind: hit.kind, id: hit.id });
  const poiAmenities = amenities.filter((a) => POI_AMENITIES.includes(a));

  return (
    <div className={`app ${selection ? "has-panel" : ""}`}>
      <MapView basemap={basemap} visible={visible} amenities={poiAmenities} links={links} buildings3d={buildings3d}
        budget={profile?.budget} scoreAmenities={amenities} ranked={ranked} onReady={(get) => { boundsRef.current = get; }} onHoverProject={setHover} hideTip={!!hover}
        selection={selection} focus={focus} panelOpen={!!selection} onSelect={select} onCenter={setCenter} />
      <header className="topbar">
        <Brand />
        <SearchBox onPick={onPick} />
        <button type="button" className="float-button map-link ask-button" aria-expanded={askOpen} onClick={() => setAskOpen((o) => !o)}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16v11H8l-4 4V5Z" /></svg><span>Ask</span>
        </button>
        <Link to="/search" className="float-button">Homes</Link>
        <AmenityMenu value={amenities} priorities={profile?.priorities ?? []} onChange={setAmenities} />
        <LayerMenu basemap={basemap} visible={visible} buildings3d={buildings3d} onBasemap={setBasemap}
          onToggle={(g) => setVisible((v) => ({ ...v, [g]: !v[g] }))} onBuildings={setBuildings3d} />
        <Bell />
        <AccountMenu />
      </header>
      <Legend visible={visible} amenities={poiAmenities} prices={legendPrices} />
      {hover && <HoverCard pipelineId={hover.id} x={hover.x} y={hover.y} score={hover.score}
        onEnter={() => window.clearTimeout(hoverTimer.current)} onLeave={() => setHover(null)} />}
      <AskPanel initial={askParam} city={askParam ? params.get("city") : null} open={askOpen} onClose={() => setAskOpen(false)} bbox={() => boundsRef.current()} profile={profile}
        scope={profile?.city ?? ""} onAnswer={(r, focus) => { setRanked(r); if (focus) select({ kind: "locality", id: focus }); }}
        onPick={(id) => select({ kind: "locality", id })} />
      {selection && (
        <Panel key={`${selection.kind}:${selection.id}`} selection={selection} onSelect={select} onClose={close}
          amenities={amenities} onLinks={setLinks} workplace={profile?.workplace ?? null} />
      )}
    </div>
  );
}
