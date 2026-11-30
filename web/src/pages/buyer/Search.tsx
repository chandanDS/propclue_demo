// Search: the PropClue catalogue as cards, with the Streamlit filters. Filters sit in a sidebar on
// a wide screen and in a bottom sheet on a phone. They live in the URL, so a search can be shared
// or bookmarked. Ported from app.show_source_catalog.
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../../lib/auth";
import { http, qs } from "../../lib/http";
import { LIVE_LISTINGS } from "../../lib/listingFreshness";
import { useBuyerProfile } from "../../lib/profile";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Button, Chip, Empty, ErrorNote, Input, Modal, Select, Spinner } from "../../ui/kit";
import { CompareTray } from "./components/CompareTray";
import { cityFor, type City, type ListingCard } from "./components/data";
import {
  activeChips, activeCount, BUDGETS, budgetLabel, EMPTY, FilterPanel, hasFilters, readFilters, writeFilters,
  type Facets, type Filters,
} from "./components/Filters";
import { ProjectCard } from "./components/ProjectCard";
import "./buyer.css";

interface Result { items: ListingCard[]; total: number; cities: City[]; facets: Facets; favourites: number; has_sample: boolean }

const SORTS: [string, string][] = [["updated", "Recently updated"], ["price_low", "Price: low to high"],
  ["price_high", "Price: high to low"], ["name", "Project name"]];
const VIEW_KEY = "pc.search.view";

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => { const t = window.setTimeout(() => setV(value), ms); return () => window.clearTimeout(t); }, [value, ms]);
  return v;
}

function readView(): "grid" | "list" {
  try { return localStorage.getItem(VIEW_KEY) === "list" ? "list" : "grid"; } catch { return "grid"; }
}

export default function Search() {
  const [params, setParams] = useSearchParams();
  const { user } = useAuth();
  const { profile } = useBuyerProfile();
  const isBuyer = user?.role === "buyer" || user?.role === "admin";
  const client = useQueryClient();
  const [draft, setDraft] = useState(params.get("q") ?? "");
  const [sheet, setSheet] = useState<Filters | null>(null);
  const [fromProfile, setFromProfile] = useState(false);
  const [view, setView] = useState<"grid" | "list">(readView);
  const applied = useRef(false);

  const filters = readFilters(params);
  const setFilters = (f: Filters) => setParams((p) => writeFilters(p, f), { replace: true });
  const setParam = (k: string, v: string | null) => setParams((p) => { if (v) p.set(k, v); else p.delete(k); return p; }, { replace: true });
  const changeView = (v: "grid" | "list") => { setView(v); try { localStorage.setItem(VIEW_KEY, v); } catch { /* this visit only */ } };

  // Filters apply as they change. The request waits for a short pause, so a run of clicks is one search.
  const settled = useDebounced(params.toString(), 250);
  const query = useMemo(() => {
    const f = readFilters(new URLSearchParams(settled));
    const p = new URLSearchParams(settled);
    const [bmin, bmax] = f.budget.split("-");
    return {
      q: p.get("q") ?? "", city: f.city, areas: f.areas, size: f.size, sort: p.get("sort") || "updated",
      budget_min: bmin || undefined, budget_max: bmax || undefined, types: f.types, statuses: f.statuses, builders: f.builders,
      documents: f.docs, possession: f.possession, include_unpriced: f.unpriced ? undefined : "false", favourites: f.fav ? "true" : undefined,
    };
  }, [settled]);
  useEffect(() => {
    if (user?.role !== "buyer" || (!query.q.trim() && !query.areas.length)) return;
    const timer = window.setTimeout(() => {
      void http.post("/api/me/demand/search", { query: query.q, city: query.city, areas: query.areas }).catch(() => {});
    }, 1800);
    return () => window.clearTimeout(timer);
  }, [query.q, query.city, JSON.stringify(query.areas), user?.id, user?.role]);

  const result = useQuery({
    ...LIVE_LISTINGS,
    queryKey: ["catalogue", query],
    queryFn: () => http.get<Result>(`/api/catalogue${qs(query)}`),
    placeholderData: keepPreviousData,
  });
  const cities = result.data?.cities ?? [];

  // Start from the buyer's preferences the first time, when the link carries no filters.
  useEffect(() => {
    if (applied.current || !cities.length) return;
    applied.current = true;
    if (hasFilters(params) || params.has("q") || !profile) return;
    const next: Filters = { ...EMPTY };
    next.city = cityFor(profile.city, cities);
    if (profile.budget?.min || profile.budget?.max) next.budget = `${profile.budget.min ?? ""}-${profile.budget.max ?? ""}`;
    if (profile.configuration && profile.configuration !== "Villa") next.size = profile.configuration;
    if (next.city || next.budget || next.size) { setFilters(next); setFromProfile(true); }
  }, [cities, profile]); // eslint-disable-line react-hooks/exhaustive-deps

  // Preferences that match nothing would greet the buyer with an empty page. Widen them one
  // step at a time (budget, then size) and say what changed.
  const [widened, setWidened] = useState<string | null>(null);
  useEffect(() => {
    if (!fromProfile || settled !== params.toString() || result.isFetching || !result.data || result.data.items.length) return;
    if (filters.budget) { setFilters({ ...filters, budget: "" }); setWidened("Nothing matched your budget, so this shows every budget."); }
    else if (filters.size) { setFilters({ ...filters, size: "" }); setWidened("Nothing matched your budget or size, so this shows every budget and size."); }
  }, [fromProfile, settled, result.isFetching, result.data]); // eslint-disable-line react-hooks/exhaustive-deps

  // Typing filters as you go. A search is saved to your recent ones on Enter, or once you pause.
  const historyCity = filters.city;
  const recent = useQuery({
    queryKey: ["searches", historyCity],
    queryFn: () => http.get<{ items: string[] }>(`/api/me/searches${qs({ city: historyCity })}`),
    enabled: isBuyer,
  });
  const record = async (text: string) => {
    if (!isBuyer || text.trim().length < 3) return;
    try { client.setQueryData(["searches", historyCity], await http.post<{ items: string[] }>("/api/me/searches", { query: text.trim(), city: historyCity })); }
    catch { /* history is a convenience; the search still works */ }
  };
  useEffect(() => {
    if (draft === (params.get("q") ?? "")) return;
    const t = window.setTimeout(() => setParam("q", draft.trim() || null), 300);
    return () => window.clearTimeout(t);
  }, [draft]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (draft.trim().length < 3) return;
    const t = window.setTimeout(() => record(draft), 1800);
    return () => window.clearTimeout(t);
  }, [draft]); // eslint-disable-line react-hooks/exhaustive-deps

  const ownBudget = profile?.budget && (profile.budget.min || profile.budget.max) ? `${profile.budget.min ?? ""}-${profile.budget.max ?? ""}` : "";
  const budgets = useMemo(() => {
    const options = [...BUDGETS];
    for (const v of [ownBudget, filters.budget]) {
      if (v && !options.some(([x]) => x === v)) options.splice(1, 0, [v, budgetLabel(v, ownBudget)]);
    }
    return options;
  }, [ownBudget, filters.budget]);

  const facets = result.data?.facets;
  const count = activeCount(filters);
  const chips = activeChips(filters, facets, cities);
  const resetAll = () => { setFromProfile(false); setFilters({ ...EMPTY, city: filters.city }); };
  const items = result.data?.items ?? [];
  const recents = (recent.data?.items ?? []).filter((r) => r.toLowerCase() !== draft.trim().toLowerCase());
  const panel = (value: Filters, onChange: (f: Filters) => void) => (
    <FilterPanel value={value} onChange={onChange} facets={facets} cities={cities} budgets={budgets} isBuyer={isBuyer}
      favourites={result.data?.favourites ?? 0} />
  );

  return (
    <AppShell>
      <PageTitle title="Find a home">Projects from the PropClue catalogue, with photos, prices, RERA and possession dates.</PageTitle>
      <div className="b-search-layout">
        <aside className="b-sidebar" aria-label="Filters">
          <div className="b-sidebar-head">
            <b>Filters{count > 0 && <em>{count}</em>}</b>
            {count > 0 && <button type="button" className="b-fclear" onClick={resetAll}>Reset all</button>}
          </div>
          {fromProfile && <p className="b-from-profile">{widened ?? "Starting from your preferences."} Change anything.</p>}
          {panel(filters, setFilters)}
        </aside>

        <section className="b-results-col">
          <form className="b-search" role="search" onSubmit={(e) => { e.preventDefault(); setParam("q", draft.trim() || null); record(draft); }}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
            <Input type="search" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Search a project, builder or area"
              aria-label="Search a project, builder or area" />
            <Button type="submit" tone="primary">Search</Button>
          </form>
          {recents.length > 0 && (
            <div className="b-recent">
              <span>Recent</span>
              {recents.map((r) => <Chip key={r} onClick={() => { setDraft(r); setParam("q", r); }}>{r}</Chip>)}
            </div>
          )}

          <div className="b-toolbar">
            <button type="button" className="btn btn-secondary btn-md b-filters-button" onClick={() => setSheet(filters)} aria-haspopup="dialog">
              Filters{count ? ` · ${count}` : ""}
            </button>
            <p className="b-count">
              {result.data ? <><b>{items.length} {items.length === 1 ? "project" : "projects"}</b>
                {items.length !== result.data.total && <span> of {result.data.total}</span>}</> : "Loading"}
              {result.isFetching && result.data && <span className="spinner" aria-label="Updating" />}
            </p>
            <div className="b-toolbar-right">
              <Select aria-label="Sort by" value={params.get("sort") || "updated"} onChange={(e) => setParam("sort", e.target.value === "updated" ? null : e.target.value)} options={SORTS} />
              <div className="b-viewtoggle" role="group" aria-label="Show results as">
                <button type="button" aria-pressed={view === "grid"} onClick={() => changeView("grid")} aria-label="Grid">
                  <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="7" height="7" rx="1.5" /><rect x="13" y="4" width="7" height="7" rx="1.5" /><rect x="4" y="13" width="7" height="7" rx="1.5" /><rect x="13" y="13" width="7" height="7" rx="1.5" /></svg>
                </button>
                <button type="button" aria-pressed={view === "list"} onClick={() => changeView("list")} aria-label="List">
                  <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="5" width="16" height="5" rx="1.5" /><rect x="4" y="14" width="16" height="5" rx="1.5" /></svg>
                </button>
              </div>
            </div>
          </div>
          {chips.length > 0 && (
            <div className="b-activechips" aria-label="Active filters">
              {chips.map(([key, label, without]) => (
                <button key={key} type="button" className="b-activechip" onClick={() => setFilters(without)} aria-label={`Remove filter: ${label}`}>
                  {label}<span aria-hidden="true">×</span>
                </button>
              ))}
            </div>
          )}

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
            <div className={`b-grid ${view === "list" ? "is-list" : ""}`}>{items.map((item) => <ProjectCard key={item.id} item={item} />)}</div>
          ) : (
            <Empty title="No projects match these filters" action={count ? <Button onClick={resetAll}>Reset all filters</Button> : undefined}>
              Try a wider budget, another area or size, or remove a filter above.
            </Empty>
          )}
        </section>
      </div>

      <Modal open={sheet !== null} title="Filters" onClose={() => setSheet(null)}
        footer={<>
          <Button tone="ghost" onClick={() => setSheet({ ...EMPTY, city: sheet?.city ?? "" })}>Clear</Button>
          <Button tone="primary" onClick={() => { if (sheet) { setFromProfile(false); setFilters(sheet); } setSheet(null); }}>Apply</Button>
        </>}>
        {sheet && panel(sheet, setSheet)}
      </Modal>
      <CompareTray />
    </AppShell>
  );
}
