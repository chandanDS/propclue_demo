// Buyer demand: where interest comes from and who the buyers are. Ported from app.py
// show_builder_demand and builder_demand.py. Real PropClue requests plus a labelled sample.
import { useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { http, qs } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Badge, Card, Chip, ErrorNote, Select, Spinner } from "../../ui/kit";
import { Kpi, KpiRow, MixBars, Segmented, SourceNote } from "./components/bits";
import { DemandMap } from "./components/DemandMap";
import "./builder.css";

interface Area {
  slug: string; name: string; lat: number; lon: number; price_psf: number | null; lifestyle: number | null; connectivity: number | null;
  interest: number; enquiries: number; visits: number; budget: number | null; real: number;
  mix: { sizes: Record<string, number>; budgets: Record<string, number>; timelines: Record<string, number>; buyers: Record<string, number>;
    ages: Record<string, number>; households: Record<string, number>; wants: Record<string, number> };
}
interface Demand {
  markets: { slug: string; label: string }[]; market: string; areas: Area[];
  totals: { interest: number; enquiries: number; visits: number; real: number; budget: number | null };
  filters: Record<string, string[]>; orders: Record<string, string[]>; note: string;
}
type Metric = "interest" | "enquiries" | "visits" | "budget";
const METRIC: Record<Metric, string> = { interest: "Buyer interest", enquiries: "Enquiries and visits", visits: "Site visits", budget: "Average budget" };
const FILTER_LABEL: Record<string, string> = { budget: "Budget", size: "Size", buyer: "Buyer type", age: "Age", household: "Household", timeline: "Timeline" };
const crore = (v: number | null) => (v ? `₹${(v / 1e7).toFixed(2)} Cr` : "Not available");

function merge(areas: Area[], key: keyof Area["mix"]): Record<string, number> {
  const out: Record<string, number> = {};
  areas.forEach((a) => Object.entries(a.mix[key]).forEach(([k, v]) => { out[k] = (out[k] ?? 0) + v; }));
  return out;
}

export default function Demand() {
  const [market, setMarket] = useState("");
  const [chosen, setChosen] = useState<Record<string, string[]>>({});
  const [metric, setMetric] = useState<Metric>("interest");
  const [selected, setSelected] = useState<string | null>(null);
  const params = { market, ...Object.fromEntries(Object.entries(chosen).map(([k, v]) => [k, v.join("|")])) };
  const q = useQuery({ queryKey: ["builder", "demand", params], queryFn: () => http.get<Demand>(`/api/builder/demand${qs(params)}`),
    placeholderData: keepPreviousData });
  const d = q.data;
  const areas = d?.areas ?? [];
  const focus = areas.find((a) => a.slug === selected) ?? null;
  const points = useMemo(() => {
    const value = (a: Area) => (metric === "budget" ? a.budget ?? 0 : a[metric]);
    const peak = Math.max(1, ...areas.map(value));
    return areas.map((a) => ({ slug: a.slug, name: a.name, lat: a.lat, lon: a.lon, value: (value(a) / peak) * 60,
      text: metric === "budget" ? `Average budget ${crore(a.budget)}` : `${value(a).toLocaleString("en-IN")} ${METRIC[metric].toLowerCase()}` }));
  }, [areas, metric]);
  const scope = focus ? [focus] : areas;
  const toggle = (key: string, value: string) => setChosen((c) => {
    const list = c[key] ?? [];
    return { ...c, [key]: list.includes(value) ? list.filter((x) => x !== value) : [...list, value] };
  });

  return (
    <AppShell>
      <PageTitle title="Buyer demand" actions={d && <Select aria-label="Market" value={d.market}
        options={d.markets.map((m) => [m.slug, m.label] as [string, string])} onChange={(e) => { setMarket(e.target.value); setSelected(null); }} />}>
        Where buyer interest comes from, and what those buyers want. Buyer details are only ever shown as totals.
      </PageTitle>
      {q.isPending ? <Spinner label="Mapping buyer demand" /> : q.isError ? <ErrorNote error={q.error} /> : (
        <>
          <KpiRow>
            <Kpi label="Buyers interested" value={d!.totals.interest.toLocaleString("en-IN")} tag="Sample" />
            <Kpi label="Enquiries and visits" value={d!.totals.enquiries.toLocaleString("en-IN")} tag="Sample" />
            <Kpi label="Site visits" value={d!.totals.visits.toLocaleString("en-IN")} tag="Sample" />
            <Kpi label="Average budget" value={crore(d!.totals.budget)} tag="Sample" />
            <Kpi label="Real requests on PropClue" value={d!.totals.real.toLocaleString("en-IN")} tone="accent" note="From the Enquiries board" />
          </KpiRow>
          <SourceNote kind="Sample">{d!.note} Every total above includes the sample, except real requests.</SourceNote>
          <Card className="bw-filters">
            {Object.entries(d!.filters).map(([key, values]) => (
              <div key={key} className="bw-filter">
                <span>{FILTER_LABEL[key]}</span>
                <div className="chips-row">{values.map((v) => <Chip key={v} on={chosen[key]?.includes(v)} onClick={() => toggle(key, v)}>{v}</Chip>)}</div>
              </div>
            ))}
          </Card>
          <div className="bw-demand">
            <div className="bw-map-wrap">
              <div className="bw-map-top">
                <Segmented label="Colour the map by" value={metric} onChange={setMetric} options={Object.entries(METRIC) as [Metric, string][]} />
                {q.isFetching && <span className="muted small">Updating</span>}
              </div>
              <DemandMap points={points} selected={selected} onSelect={setSelected} label={`Map of ${METRIC[metric].toLowerCase()} by area`} />
            </div>
            <Card className="bw-area stack">
              <div className="bw-tile-head">
                <h2 className="card-title">{focus ? focus.name : `All areas in ${d!.markets.find((m) => m.slug === d!.market)?.label ?? "this market"}`}</h2>
                {focus && <button type="button" className="link-button" onClick={() => setSelected(null)}>Show all areas</button>}
              </div>
              <div className="stats">
                <div className="stat"><span>Buyers interested</span><b>{scope.reduce((a, b) => a + b.interest, 0).toLocaleString("en-IN")}</b><small>Includes sample</small></div>
                <div className="stat"><span>Real requests</span><b>{scope.reduce((a, b) => a + b.real, 0)}</b></div>
                {focus && <div className="stat"><span>Apartment price</span><b>{focus.price_psf ? `₹${Math.round(focus.price_psf).toLocaleString("en-IN")} / sq ft` : "Not available"}</b></div>}
                {focus && <div className="stat"><span>Livability</span><b>{focus.lifestyle ? `${focus.lifestyle.toFixed(1)} / 10` : "Not available"}</b></div>}
              </div>
              <h3 className="bw-sub">What they want <Badge tone="gen">Sample</Badge></h3>
              <MixBars counts={merge(scope, "wants")} order={d!.orders.wants} top={5} of={scope.reduce((a, b) => a + b.interest, 0)} />
              <h3 className="bw-sub">Home size</h3>
              <MixBars counts={merge(scope, "sizes")} order={d!.orders.sizes} />
              <h3 className="bw-sub">Budget</h3>
              <MixBars counts={merge(scope, "budgets")} order={d!.orders.budgets} />
              <h3 className="bw-sub">When they'll buy</h3>
              <MixBars counts={merge(scope, "timelines")} order={d!.orders.timelines} />
              <h3 className="bw-sub">Who they are</h3>
              <MixBars counts={merge(scope, "buyers")} order={[...d!.orders.buyers, "Not shared"]} />
            </Card>
          </div>
          <Card className="stack">
            <h2 className="card-title">Areas by {METRIC[metric].toLowerCase()}</h2>
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Area</th><th>Buyers interested</th><th>Enquiries and visits</th><th>Site visits</th><th>Average budget</th><th>Real requests</th></tr></thead>
                <tbody>
                  {[...areas].sort((a, b) => (metric === "budget" ? (b.budget ?? 0) - (a.budget ?? 0) : b[metric] - a[metric])).slice(0, 40).map((a) => (
                    <tr key={a.slug} className={a.slug === selected ? "is-selected" : ""}>
                      <td><button type="button" className="link-button" onClick={() => setSelected(a.slug)}>{a.name}</button></td>
                      <td>{a.interest.toLocaleString("en-IN")}</td><td>{a.enquiries}</td><td>{a.visits}</td><td>{crore(a.budget)}</td>
                      <td>{a.real ? <Badge tone="info">{a.real} real</Badge> : <span className="muted">Sample only</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {areas.length > 40 && <p className="muted small">Showing the top 40 of {areas.length} areas.</p>}
          </Card>
        </>
      )}
    </AppShell>
  );
}
