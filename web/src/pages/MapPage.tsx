import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { AccountMenu, Bell, Brand } from "../shell/AppShell";
import { useQueryClient } from "@tanstack/react-query";
import { api, type Kind, type LocalityDetail, type PlaceDetail, type ProjectDetail, type SearchHit } from "../api";
import { MapView, type Focus, type Selection } from "../map/MapView";
import type { Basemap, LayerGroup } from "../map/layers";
import { Panel } from "../panels/Panel";
import { LayerMenu, Legend } from "../ui/LayerMenu";
import { SearchBox } from "../ui/SearchBox";

const KINDS: Kind[] = ["country", "state", "district", "corporation", "ward", "locality", "project"];
const ZOOM_FOR: Partial<Record<Kind, number>> = { locality: 13.5, project: 15 };

function readSelection(value: string | null): Selection | null {
  if (!value) return null;
  const at = value.indexOf(":");
  const kind = value.slice(0, at) as Kind;
  const id = value.slice(at + 1);
  return KINDS.includes(kind) && id ? { kind, id } : null;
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
  const selection = useMemo(() => readSelection(params.get("at")), [params]);
  const [focus, setFocus] = useState<Focus | null>(null);
  const prefs = load("pc.map", { basemap: "light" as Basemap,
    visible: { boundaries: true, localities: true, projects: true, metro: true, pois: false } as Record<LayerGroup, boolean>,
    poi: ["school", "hospital", "mall"] });
  const [basemap, setBasemap] = useState<Basemap>(prefs.basemap);
  const [visible, setVisible] = useState(prefs.visible);
  const [poiCategories, setPoiCategories] = useState<string[]>(prefs.poi);
  const client = useQueryClient();

  useEffect(() => save("pc.map", { basemap, visible, poi: poiCategories }), [basemap, visible, poiCategories]);

  const flyTo = useCallback(async (sel: Selection) => {
    const queryFn = (): Promise<PlaceDetail | LocalityDetail | ProjectDetail> =>
      sel.kind === "project" ? api.project(sel.id) : sel.kind === "locality" ? api.locality(sel.id) : api.place(sel.id);
    try {
      const data = await client.fetchQuery({ queryKey: [sel.kind, sel.id], queryFn });
      if ("bbox" in data && data.bbox) setFocus({ key: Date.now(), bbox: data.bbox });
      else if ("boundary" in data && data.boundary) setFocus({ key: Date.now(), bbox: data.boundary.bbox });
      else if ("lat" in data && data.lat != null && data.lon != null) {
        setFocus({ key: Date.now(), center: [data.lon, data.lat], zoom: ZOOM_FOR[sel.kind] });
      }
    } catch { /* the panel shows the error */ }
  }, [client]);

  const select = useCallback((sel: Selection, fly = true) => {
    setParams((p) => { p.set("at", `${sel.kind}:${sel.id}`); return p; });
    if (fly) void flyTo(sel);
  }, [setParams, flyTo]);

  const close = useCallback(() => setParams((p) => { p.delete("at"); return p; }), [setParams]);

  // Opening a shared link flies to the place once.
  useEffect(() => {
    if (selection) void flyTo(selection);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const onPick = (hit: SearchHit) => select({ kind: hit.kind, id: hit.id });

  return (
    <div className={`app ${selection ? "has-panel" : ""}`}>
      <MapView basemap={basemap} visible={visible} poiCategories={poiCategories} selection={selection}
        focus={focus} panelOpen={!!selection} onSelect={select} />
      <header className="topbar">
        <Brand />
        <SearchBox onPick={onPick} />
        <Link to="/search" className="float-button map-link">Homes</Link>
        <LayerMenu basemap={basemap} visible={visible} poiCategories={poiCategories} onBasemap={setBasemap}
          onToggle={(g) => setVisible((v) => ({ ...v, [g]: !v[g] }))} onPoiCategories={setPoiCategories} />
        <Bell />
        <AccountMenu />
      </header>
      <Legend visible={visible} />
      {selection && <Panel key={`${selection.kind}:${selection.id}`} selection={selection} onSelect={select} onClose={close} />}
    </div>
  );
}
