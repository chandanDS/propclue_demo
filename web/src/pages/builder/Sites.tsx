// Site insights (T125): where to build next, for a home size and budget. Demand set against what
// is already offered, what sits around each area and what homes cost there, with every figure
// labelled by how we know it. Filters live in the URL, so a comparison can be shared.
import type { ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { http, qs } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Badge, Button, Card, Chip, ErrorNote, Select, Spinner } from "../../ui/kit";
import { KpiRow, Kpi, SourceNote } from "./components/bits";
import "./builder.css";

interface DemandCount { matching: number; real: number; sample: number; enquiries: number; visits: number }
interface Project { id: string; name: string; builder: string; units: number | null; units_method: string; sizes: string[];
  price_min: number | null; price_max: number | null; matches: boolean }
interface Price { key: string; label: string; value: number | string | null; method: string | null }
interface Surroundings { radius_km: number; counts: Record<string, number>; metro: { open: number; planned: number };
  main_road: { name: string; km: number } | null; ward: { id: string; name: string; population: number | null } | null }
interface Summary { slug: string; name: string; demand: DemandCount; supply_matching: number; projects: number; gap: number }
interface Compared extends Summary { supply: { projects: Project[]; units: number }; surroundings: Surroundings; prices: Price[];
  not_available: { label: string; why: string }[] }
interface Insights {
  markets: { slug: string; label: string }[]; market: string; sizes: string[]; budgets: string[]; size: string; budget: string;
  areas: { slug: string; name: string }[]; compare: Compared[]; shortlist: Summary[];
  totals: { matching: number; real: number; sample: number; areas_with_demand: number }; method: string; note: string;
}

const MAX = 3;
const crore = (v: number | null) => (v == null ? "?" : v >= 1e7 ? `₹${(v / 1e7).toFixed(2)} Cr` : `₹${Math.round(v / 1e5)} L`);
const n = (v: number) => v.toLocaleString("en-IN");

function Label({ kind }: { kind: string | null | undefined }) {
  if (!kind) return null;
  const tone = kind === "measured" ? "info" : kind === "sample" ? "gen" : kind === "generated" ? "gen" : "neutral";
  const word = kind === "generated" ? "Generated estimate" : kind === "sample" ? "Sample" : kind === "measured" ? "Measured" : "Unverified";
  return <Badge tone={tone}>{word}</Badge>;
}

function priceText(p: Price): string | null {
  if (p.value == null || p.value === "") return null;
  const v = Number(p.value);
  if (Number.isNaN(v)) return String(p.value);
  if (p.key === "price_psf") return `₹${n(Math.round(v))} per sq ft`;
  if (p.key === "price_trend_6m") return `${v > 0 ? "+" : ""}${v.toFixed(1)}%`;
  return `${v.toFixed(1)}%`;
}

function Row({ label, hint, cells }: { label: string; hint?: string; cells: ReactNode[] }) {
  return (
    <tr>
      <th scope="row">{label}{hint && <small>{hint}</small>}</th>
      {cells.map((c, i) => <td key={i}>{c}</td>)}
    </tr>
  );
}

const missing = (why?: string) => <span className="na-value" title={why}>Not available{why && <small>{why}</small>}</span>;

export default function Sites() {
  const [params, setParams] = useSearchParams();
  const query = { market: params.get("market") ?? "", size: params.get("size") ?? "3 BHK",
    budget: params.get("budget") ?? "₹1.5 Cr to ₹3 Cr", areas: params.get("areas") ?? "" };
  const q = useQuery({ queryKey: ["builder", "sites", query], queryFn: () => http.get<Insights>(`/api/builder/site-insights${qs(query)}`),
    placeholderData: keepPreviousData });
  const d = q.data;
  const chosen = d?.compare.map((a) => a.slug) ?? [];
  const set = (patch: Record<string, string>) => setParams((p) => {
    const next = new URLSearchParams(p);
    Object.entries(patch).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)));
    return next;
  }, { replace: true });
  const setAreas = (slugs: string[]) => set({ areas: slugs.slice(0, MAX).join(",") });
  const toggleArea = (slug: string) => setAreas(chosen.includes(slug) ? chosen.filter((s) => s !== slug) : [...chosen, slug]);

  return (
    <AppShell>
      <PageTitle title="Site insights" actions={d && <Select aria-label="Market" value={d.market}
        options={d.markets.map((m) => [m.slug, m.label] as [string, string])} onChange={(e) => set({ market: e.target.value, areas: "" })} />}>
        Pick a home size and budget. See where buyers want it, what's already offered there, and what's around each area.
      </PageTitle>
      {q.isPending ? <Spinner label="Working out where buyers are looking" /> : q.isError ? <ErrorNote error={q.error} /> : d && (
        <>
          <Card className="bw-filters">
            <div className="bw-filter"><span>Home size</span>
              <div className="chips-row">{d.sizes.map((s) => <Chip key={s} on={d.size === s} onClick={() => set({ size: d.size === s ? "" : s })}>{s}</Chip>)}</div>
            </div>
            <div className="bw-filter"><span>Budget</span>
              <div className="chips-row">{d.budgets.map((b) => <Chip key={b} on={d.budget === b} onClick={() => set({ budget: d.budget === b ? "" : b })}>{b}</Chip>)}</div>
            </div>
          </Card>

          <KpiRow>
            <Kpi label="Buyers wanting this" value={n(d.totals.matching)} tag="Sample" note={`${d.size || "Any size"}, ${d.budget || "any budget"}`} />
            <Kpi label="Of them, real requests" value={n(d.totals.real)} tone="accent" note="From the Enquiries board" />
            <Kpi label="Areas with this demand" value={n(d.totals.areas_with_demand)} note={`Of ${n(d.areas.length)} areas`} />
          </KpiRow>
          <SourceNote kind="Sample">
            {d.totals.real} of {n(d.totals.matching)} buyers here are real PropClue requests. The rest is sample interest made up for
            this demo, so treat the shortlist as a demonstration until real demand builds up.
          </SourceNote>

          <Card className="stack">
            <div className="bw-tile-head">
              <h2 className="card-title">Where demand runs ahead of supply</h2>
              {q.isFetching && <span className="muted small">Updating</span>}
            </div>
            <p className="muted small">{d.method}</p>
            {d.shortlist.length === 0 ? <p className="muted">No buyers want this size and budget here yet. Try a different size or budget.</p> : (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Area</th><th>Buyers wanting this</th><th>Projects offering it</th><th>Gap</th><th>Working</th><th /></tr></thead>
                  <tbody>{d.shortlist.map((a) => (
                    <tr key={a.slug} className={chosen.includes(a.slug) ? "is-selected" : ""}>
                      <td><b>{a.name}</b></td>
                      <td>{n(a.demand.matching)} <span className="muted small">({a.demand.real} real, {a.demand.sample} sample)</span></td>
                      <td>{a.supply_matching} of {a.projects} on PropClue</td>
                      <td><b>{a.gap.toFixed(1)}</b></td>
                      <td className="muted small">{a.demand.matching} ÷ ({a.supply_matching} + 1)</td>
                      <td><Button size="sm" tone={chosen.includes(a.slug) ? "secondary" : "ghost"} onClick={() => toggleArea(a.slug)}
                        disabled={!chosen.includes(a.slug) && chosen.length >= MAX}>{chosen.includes(a.slug) ? "Comparing" : "Compare"}</Button></td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            )}
          </Card>

          <Card className="stack">
            <div className="bw-tile-head">
              <h2 className="card-title">Compare areas</h2>
              {chosen.length < MAX && (
                <Select className="site-picker" aria-label="Add an area" value="" onChange={(e) => e.target.value && setAreas([...chosen, e.target.value])}
                  options={[["", "Add an area"], ...d.areas.filter((a) => !chosen.includes(a.slug)).map((a) => [a.slug, a.name] as [string, string])]} />
              )}
            </div>
            {d.compare.length === 0 ? <p className="muted">Pick areas from the shortlist or the list above to compare them.</p> : (
              <div className="table-wrap">
                <table className="table site-compare">
                  <thead>
                    <tr><th />{d.compare.map((a) => (
                      <th key={a.slug}>
                        <b>{a.name}</b>
                        <span className="site-actions">
                          <Link to={`/map?at=${encodeURIComponent(`locality:${a.slug}`)}`} target="_blank" rel="noopener">Open on map</Link>
                          <button type="button" className="link-button" onClick={() => toggleArea(a.slug)}>Remove</button>
                        </span>
                      </th>
                    ))}</tr>
                  </thead>
                  <tbody>
                    <tr className="site-group"><th colSpan={d.compare.length + 1}>Demand for {d.size || "any size"}, {d.budget || "any budget"}</th></tr>
                    <Row label="Buyers wanting this" cells={d.compare.map((a) => <>{n(a.demand.matching)} <Label kind="sample" /></>)} />
                    <Row label="Real requests" cells={d.compare.map((a) => a.demand.real ? <b>{a.demand.real}</b> : <span className="muted">None yet</span>)} />
                    <Row label="Enquiries and visits" cells={d.compare.map((a) => <>{a.demand.enquiries} <Label kind="sample" /></>)} />
                    <Row label="Gap" hint="Buyers per matching project" cells={d.compare.map((a) => <><b>{a.gap.toFixed(1)}</b> <span className="muted small">{a.demand.matching} ÷ ({a.supply_matching} + 1)</span></>)} />

                    <tr className="site-group"><th colSpan={d.compare.length + 1}>Supply on PropClue</th></tr>
                    <Row label="Projects" cells={d.compare.map((a) => a.projects || <span className="muted">None listed</span>)} />
                    <Row label="Offering this size in budget" cells={d.compare.map((a) => <>{a.supply_matching} <Label kind="sample" /></>)} />
                    <Row label="Listed projects" cells={d.compare.map((a) => a.supply.projects.length ? (
                      <ul className="site-projects">{a.supply.projects.map((p) => (
                        <li key={p.id}><b>{p.name}</b> <span className="muted small">{p.builder}</span>
                          <small>{[p.sizes.join(", "), `${crore(p.price_min)} to ${crore(p.price_max)}`, p.units ? `${n(p.units)} units` : null].filter(Boolean).join(" · ")}</small></li>
                      ))}</ul>) : <span className="muted">None listed</span>)} />

                    <tr className="site-group"><th colSpan={d.compare.length + 1}>Around the area, within {d.compare[0].surroundings.radius_km} km</th></tr>
                    <Row label="Ward" cells={d.compare.map((a) => a.surroundings.ward
                      ? <>{a.surroundings.ward.name}{a.surroundings.ward.population ? <small>{n(Math.round(a.surroundings.ward.population))} people</small> : null} <Label kind="measured" /></>
                      : missing("Outside the GBA ward map"))} />
                    {([["school", "Schools"], ["hospital", "Hospitals"], ["office", "Offices and tech parks"], ["park", "Parks"], ["mall", "Malls"]] as const).map(([k, label]) => (
                      <Row key={k} label={label} cells={d.compare.map((a) => <>{n(a.surroundings.counts[k] ?? 0)} <Label kind="measured" /></>)} />
                    ))}
                    <Row label="Metro stations" cells={d.compare.map((a) => <>{a.surroundings.metro.open} open, {a.surroundings.metro.planned} planned <Label kind="measured" /></>)} />
                    <Row label="Nearest main road" cells={d.compare.map((a) => a.surroundings.main_road
                      ? <>{a.surroundings.main_road.name} <small>{a.surroundings.main_road.km.toFixed(1)} km</small></> : missing())} />

                    <tr className="site-group"><th colSpan={d.compare.length + 1}>Prices</th></tr>
                    {d.compare[0].prices.map((p, i) => (
                      <Row key={p.key} label={p.label} cells={d.compare.map((a) => {
                        const price = a.prices[i];
                        const text = priceText(price);
                        return text ? <>{text} <Label kind={price.method} /></> : missing();
                      })} />
                    ))}

                    <tr className="site-group"><th colSpan={d.compare.length + 1}>Not held yet</th></tr>
                    {d.compare[0].not_available.map((x) => (
                      <Row key={x.label} label={x.label} cells={d.compare.map(() => missing(x.why))} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <p className="muted small">{d.note} Counts around each area come from OpenStreetMap and the GBA ward map. Area locations come from the PropClue catalogue; if a ward looks wrong, the area's pin is probably off.</p>
          </Card>
        </>
      )}
    </AppShell>
  );
}
