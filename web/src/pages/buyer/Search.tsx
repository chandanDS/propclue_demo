// Search: the PropClue catalogue as cards, with the Streamlit filters. Filters live in the URL so
// a search can be shared or bookmarked. Ported from app.show_source_catalog.
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { rupees } from "../../format";
import { useAuth } from "../../lib/auth";
import { http, qs } from "../../lib/http";
import { useBuyerProfile } from "../../lib/profile";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Button, Checkbox, Chip, Empty, ErrorNote, Field, Input, Modal, Select, Spinner } from "../../ui/kit";
import { CompareTray } from "./components/CompareTray";
import { cityFor, type City, type ListingCard } from "./components/data";
import { ProjectCard } from "./components/ProjectCard";
import "./buyer.css";

interface Result {
  items: ListingCard[];
  total: number;
  cities: City[];
  facets: { areas: [string, string][]; types: [string, string][]; statuses: [string, string][]; builders: [string, string][]; sizes: string[] };
  favourites: number;
  has_sample: boolean;
}

const BUDGETS: [string, string][] = [["", "Any budget"], ["-10000000", "Under ₹1 Cr"], ["10000000-20000000", "₹1 Cr to ₹2 Cr"],
  ["20000000-30000000", "₹2 Cr to ₹3 Cr"], ["30000000-50000000", "₹3 Cr to ₹5 Cr"], ["50000000-", "Above ₹5 Cr"]];
const SORTS: [string, string][] = [["updated", "Recently updated"], ["price_low", "Price: low to high"],
  ["price_high", "Price: high to low"], ["name", "Project name"]];
const DOCS: [string, string][] = [["rera", "RERA reference"], ["brochure", "Brochure"], ["floor_plan", "Floor plan"]];
const MULTI = ["types", "statuses", "builders", "docs"] as const;
const FILTER_KEYS = ["city", "area", "budget", "size", ...MULTI, "unpriced", "fav"];

function list(value: string | null): string[] {
  return value ? value.split(",").filter(Boolean) : [];
}

function profileSize(configuration: string | undefined): string {
  if (!configuration || configuration === "Villa") return "";
  return configuration;
}

export default function Search() {
  const [params, setParams] = useSearchParams();
  const { user } = useAuth();
  const { profile } = useBuyerProfile();
  const isBuyer = user?.role === "buyer" || user?.role === "admin";
  const client = useQueryClient();
  const [draft, setDraft] = useState(params.get("q") ?? "");
  const [moreOpen, setMoreOpen] = useState(false);
  const [fromProfile, setFromProfile] = useState(false);
  const applied = useRef(false);

  const get = (k: string) => params.get(k) ?? "";
  const update = (changes: Record<string, string | string[] | null>) => setParams((p) => {
    for (const [k, v] of Object.entries(changes)) {
      const value = Array.isArray(v) ? v.join(",") : v;
      if (value) p.set(k, value); else p.delete(k);
    }
    return p;
  }, { replace: true });

  const [bmin, bmax] = get("budget").split("-");
  const query = {
    q: get("q"), city: get("city"), areas: get("area"), size: get("size"), sort: get("sort") || "updated",
    budget_min: bmin || undefined, budget_max: bmax || undefined, types: get("types"), statuses: get("statuses"),
    builders: get("builders"), documents: get("docs"), include_unpriced: get("unpriced") === "0" ? "false" : undefined,
    favourites: get("fav") === "1" ? "true" : undefined,
  };
  const result = useQuery({
    queryKey: ["catalogue", query],
    queryFn: () => http.get<Result>(`/api/catalogue${qs(query)}`),
    placeholderData: keepPreviousData,
  });
  const cities = result.data?.cities ?? [];

  // Start from the buyer's preferences the first time, when the link carries no filters.
  useEffect(() => {
    if (applied.current || !cities.length) return;
    applied.current = true;
    if (FILTER_KEYS.some((k) => params.has(k)) || params.has("q") || !profile) return;
    const changes: Record<string, string> = {};
    const city = cityFor(profile.city, cities);
    if (city) changes.city = city;
    if (profile.budget?.min || profile.budget?.max) changes.budget = `${profile.budget.min ?? ""}-${profile.budget.max ?? ""}`;
    const size = profileSize(profile.configuration);
    if (size) changes.size = size;
    if (Object.keys(changes).length) { update(changes); setFromProfile(true); }
  }, [cities, profile]); // eslint-disable-line react-hooks/exhaustive-deps

  // Typing filters as you go. A search is saved to your recent ones on Enter, or once you pause.
  const historyCity = get("city");
  const recent = useQuery({
    queryKey: ["searches", historyCity],
    queryFn: () => http.get<{ items: string[] }>(`/api/me/searches${qs({ city: historyCity })}`),
    enabled: isBuyer,
  });
  const record = async (text: string) => {
    if (!isBuyer || text.trim().length < 3) return;
    try {
      const r = await http.post<{ items: string[] }>("/api/me/searches", { query: text.trim(), city: historyCity });
      client.setQueryData(["searches", historyCity], r);
    } catch { /* history is a convenience; the search still works */ }
  };
  useEffect(() => {
    if (draft === get("q")) return;
    const apply = window.setTimeout(() => update({ q: draft.trim() || null }), 350);
    return () => window.clearTimeout(apply);
  }, [draft]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (draft.trim().length < 3) return;
    const save = window.setTimeout(() => record(draft), 1800);
    return () => window.clearTimeout(save);
  }, [draft]); // eslint-disable-line react-hooks/exhaustive-deps

  const budgets = useMemo(() => {
    const own = profile?.budget && (profile.budget.min || profile.budget.max) ? `${profile.budget.min ?? ""}-${profile.budget.max ?? ""}` : "";
    const options = [...BUDGETS];
    const current = get("budget");
    for (const value of [own, current]) {
      if (value && !options.some(([v]) => v === value)) {
        const [lo, hi] = value.split("-").map(Number);
        const label = lo && hi ? `${rupees(lo)} to ${rupees(hi)}` : hi ? `Under ${rupees(hi)}` : `Above ${rupees(lo)}`;
        options.splice(1, 0, [value, value === own ? `Your budget: ${label}` : label]);
      }
    }
    return options;
  }, [profile, params]); // eslint-disable-line react-hooks/exhaustive-deps

  const facets = result.data?.facets;
  const active = FILTER_KEYS.filter((k) => k !== "city" && params.get(k)).length + (get("q") ? 1 : 0);
  const moreActive = [...MULTI, "unpriced", "fav"].filter((k) => params.get(k)).length;
  const clearAll = () => { setDraft(""); setFromProfile(false); setParams((p) => { [...FILTER_KEYS, "q"].forEach((k) => k !== "city" && p.delete(k)); return p; }, { replace: true }); };
  const toggleIn = (key: (typeof MULTI)[number], value: string) => {
    const now = list(params.get(key));
    update({ [key]: now.includes(value) ? now.filter((v) => v !== value) : [...now, value] });
  };
  const cityName = cities.find((c) => c.slug === get("city"))?.name;
  const items = result.data?.items ?? [];
  const recents = (recent.data?.items ?? []).filter((r) => r.toLowerCase() !== draft.trim().toLowerCase());

  return (
    <AppShell>
      <PageTitle title="Find a home">Projects from the PropClue catalogue, with photos, prices, RERA and possession dates.</PageTitle>

      <section className="b-filters card" aria-label="Filters">
        <form className="b-search" role="search" onSubmit={(e) => { e.preventDefault(); update({ q: draft.trim() || null }); record(draft); }}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
          <Input type="search" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Search a project, builder or area"
            aria-label="Search a project, builder or area" />
          <Button type="submit" tone="primary">Search</Button>
        </form>
        {recents.length > 0 && (
          <div className="b-recent">
            <span>Recent</span>
            {recents.map((r) => <Chip key={r} onClick={() => { setDraft(r); update({ q: r }); }}>{r}</Chip>)}
          </div>
        )}
        <div className="b-quick">
          <Field label="City">
            <Select value={get("city")} onChange={(e) => update({ city: e.target.value || null, area: null })}
              options={[["", "All cities"], ...cities.map((c) => [c.slug, `${c.name} (${c.projects})`] as [string, string])]} />
          </Field>
          <Field label="Area">
            <Select value={get("area")} onChange={(e) => update({ area: e.target.value || null })}
              options={[["", "Any area"], ...(facets?.areas ?? [])]} />
          </Field>
          <Field label="Budget">
            <Select value={get("budget")} onChange={(e) => update({ budget: e.target.value || null })} options={budgets} />
          </Field>
          <Field label="Size">
            <Select value={get("size")} onChange={(e) => update({ size: e.target.value || null })}
              options={([["", "Any size"], ...(facets?.sizes ?? []).map((s) => [s, s]), ["4 BHK or more", "4 BHK or more"], ["Plot", "Plot"]] as [string, string][])
                .filter(([v], i, a) => a.findIndex(([x]) => x === v) === i)} />
          </Field>
          <Field label="Sort by">
            <Select value={get("sort") || "updated"} onChange={(e) => update({ sort: e.target.value === "updated" ? null : e.target.value })} options={SORTS} />
          </Field>
          <div className="b-quick-more">
            <Button onClick={() => setMoreOpen(true)} aria-haspopup="dialog">More filters{moreActive ? ` (${moreActive})` : ""}</Button>
          </div>
        </div>
        {(active > 0 || fromProfile) && (
          <div className="b-active">
            <span>{active} {active === 1 ? "filter" : "filters"} on{fromProfile ? ", starting from your preferences" : ""}.</span>
            <button type="button" className="link-button" onClick={clearAll}>Clear filters</button>
          </div>
        )}
      </section>

      <div className="b-resultbar">
        <p>
          {result.data ? <><b>{items.length} {items.length === 1 ? "project" : "projects"}</b> in {cityName ?? "every city"}
            {items.length !== result.data.total && ` · out of ${result.data.total}`}</> : "Loading projects"}
        </p>
        {result.isFetching && result.data && <span className="spinner" aria-label="Updating" />}
      </div>
      {result.data?.has_sample && (
        <p className="b-note">Some prices, unit counts and dates are sample data for this demo. Each one is marked Sample on its project page.</p>
      )}
      {items.some((i) => i.nearby) && (
        <p className="b-note b-note-info">
          Your fit scores how close each home is to the places you said matter{profile?.priorities?.length ? "" : " (schools, hospitals and metro until you choose your own)"}.
          It is derived from OpenStreetMap distances, not measured, and shows only where nearby places have been worked out.
        </p>
      )}

      {result.isPending ? <Spinner label="Loading projects" /> : result.isError ? <ErrorNote error={result.error} /> : items.length ? (
        <div className="b-grid">{items.map((item) => <ProjectCard key={item.id} item={item} />)}</div>
      ) : (
        <Empty title="No projects match these filters" action={active ? <Button onClick={clearAll}>Clear filters</Button> : undefined}>
          Try a wider budget, another area or size, or clear the filters.
        </Empty>
      )}

      <Modal open={moreOpen} title="More filters" onClose={() => setMoreOpen(false)}
        footer={<><Button tone="ghost" onClick={clearAll}>Clear all filters</Button><Button tone="primary" onClick={() => setMoreOpen(false)}>Show {items.length} projects</Button></>}>
        <ChipGroup title="Type" options={facets?.types ?? []} on={list(params.get("types"))} toggle={(v) => toggleIn("types", v)} />
        <ChipGroup title="Status" options={facets?.statuses ?? []} on={list(params.get("statuses"))} toggle={(v) => toggleIn("statuses", v)} />
        <ChipGroup title="Builder" options={facets?.builders ?? []} on={list(params.get("builders"))} toggle={(v) => toggleIn("builders", v)} />
        <ChipGroup title="Must have" options={DOCS} on={list(params.get("docs"))} toggle={(v) => toggleIn("docs", v)} />
        <Checkbox label="Include projects without a listed price" checked={get("unpriced") !== "0"}
          onChange={(e) => update({ unpriced: e.target.checked ? null : "0" })} />
        {isBuyer && (
          <Checkbox label={`Favourites only (${result.data?.favourites ?? 0})`} checked={get("fav") === "1"}
            onChange={(e) => update({ fav: e.target.checked ? "1" : null })} />
        )}
      </Modal>
      <CompareTray />
    </AppShell>
  );
}

function ChipGroup({ title, options, on, toggle }: { title: string; options: [string, string][]; on: string[]; toggle: (v: string) => void }) {
  if (!options.length) return null;
  return (
    <fieldset className="b-chipgroup">
      <legend>{title}</legend>
      <div className="chips-row">
        {options.map(([value, label]) => <Chip key={value} on={on.includes(value)} onClick={() => toggle(value)}>{label}</Chip>)}
      </div>
    </fieldset>
  );
}
