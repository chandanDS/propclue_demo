import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { http, qs } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Badge, Button, Card, ErrorNote, Select, Spinner } from "../../ui/kit";
import { Kpi, KpiRow } from "./components/bits";
import { DemandMap } from "./components/DemandMap";
import "./builder.css";

type Metric = "interest" | "searches" | "saves" | "enquiries" | "visits";
interface Count { min: number; max: number; label: string }
interface Area { slug: string; name: string; lat: number; lon: number; counts: Record<Metric, Count | null> }
interface DemandData {
  validation_available?: boolean; validation_fixture?: boolean; validation_as_of?: string; synthetic_buyers?: number;
  validation_cases?: { slug: string; name: string; scenario: string; expected: Record<Metric, string | null>; actual: Record<Metric, string | null>; passed: boolean }[];
  market: string; markets: { slug: string; label: string }[]; areas: Area[];
  source: "measured" | "sample"; sample_available: boolean; minimum_buyers: number;
  totals: Record<Metric, Count | null>; period: { start: string; end_exclusive: string; timezone: string }; note: string;
}
const METRICS: [Metric, string][] = [["interest", "Distinct buyers"], ["searches", "Searches"], ["saves", "Saves"],
  ["enquiries", "Enquiries"], ["visits", "Visit requests"]];
const label = (count: Count | null) => count?.label ?? "Not published";

export default function Demand() {
  const [market, setMarket] = useState("");
  const [source, setSource] = useState("");
  const [metric, setMetric] = useState<Metric>("interest");
  const [selected, setSelected] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["builder", "demand", market, source],
    queryFn: () => http.get<DemandData>(`/api/builder/demand${qs({ market, source })}`) });
  const d = q.data;
  const visible = (d?.areas ?? []).filter(a => a.counts[metric]);
  const peak = Math.max(1, ...visible.map(a => a.counts[metric]!.min));
  const points = visible.map(a => ({ slug: a.slug, name: a.name, lat: a.lat, lon: a.lon,
    value: a.counts[metric]!.min / peak * 60,
    text: `${label(a.counts[metric])} buyers · ${d?.source === "sample" ? "Sample" : "Measured"}` }));
  return <AppShell>
    <PageTitle title="Buyer demand">Area-level interest from buyer searches, saves, enquiries and visit requests.</PageTitle>
    {q.isPending ? <Spinner label="Mapping buyer demand" /> : q.isError ? <ErrorNote error={q.error} /> : d && <>
      <Card className="stack">
        <div className="row between wrap">
          <Badge tone={d.source === "measured" ? "info" : "gen"}>{d.source === "measured" ? "Measured" : "Sample"}</Badge>
          <Select aria-label="Market" value={d.market} options={d.markets.map(m => [m.slug, m.label])}
            onChange={e => { setMarket(e.target.value); setSelected(null); }} />
          {d.sample_available && <Select aria-label="Demand source" value={d.validation_fixture ? "validation" : d.source}
            options={[["measured", "Measured buyer activity"], ["sample", "Sample preview"], ...(d.validation_available ? [["validation", "T100 synthetic validation"] as [string, string]] : [])]}
            onChange={e => { setSource(e.target.value); setSelected(null); }} />}
          <Select aria-label="Demand metric" value={metric} options={METRICS}
            onChange={e => setMetric(e.target.value as Metric)} />
        </div>
        <p>{d.note}</p>
        {(d.source === "measured" || d.validation_fixture) && <p className="muted small">Reporting period: {d.period.start} to {d.period.end_exclusive} (exclusive), UTC.
          Minimum group size: {d.minimum_buyers} distinct buyers for every area and signal. Not published includes zero and small groups.</p>}
        <KpiRow>{METRICS.map(([key, name]) => <Kpi key={key} label={name} value={label(d.totals[key])}
          tag={d.source === "measured" ? "Measured" : "Sample"} />)}</KpiRow>
      </Card>
      {d.validation_fixture && <Card className="stack">
        <h2 className="card-title">T100 validation results</h2>
        <p>{d.synthetic_buyers} synthetic buyers · As of {d.validation_as_of}. This preview does not add synthetic activity to measured buyer demand.</p>
        <div className="table-wrap"><table className="table"><thead><tr><th>Area</th><th>Scenario</th><th>Expected</th><th>Actual</th><th>Result</th></tr></thead>
          <tbody>{d.validation_cases?.map(test => <tr key={test.slug}><th>{test.name}</th><td>{test.scenario}</td>
            <td>{METRICS.map(([key, name]) => <div key={key}>{name}: {test.expected[key] ?? "Not published"}</div>)}</td>
            <td>{METRICS.map(([key, name]) => <div key={key}>{name}: {test.actual[key] ?? "Not published"}</div>)}</td>
            <td><Badge tone={test.passed ? "good" : "bad"}>{test.passed ? "Pass" : "Fail"}</Badge></td></tr>)}</tbody>
        </table></div>
      </Card>}
      {points.length ? <DemandMap points={points} selected={selected} onSelect={setSelected}
        label={`${d.source} ${METRICS.find(([key]) => key === metric)?.[1]} by area`} /> :
        <Card><p>No publishable {METRICS.find(([key]) => key === metric)?.[1].toLowerCase()} for this market and period.
          {d.source === "measured" && " Groups appear after enough distinct consenting buyers participate. Sample figures are never used to fill gaps."}</p></Card>}
      <Card className="stack">
        <h2 className="card-title">Published areas</h2>
        <div className="table-wrap"><table className="table"><thead><tr><th>Area</th>
          {METRICS.map(([key, name]) => <th key={key}>{name}</th>)}<th>Source</th></tr></thead>
          <tbody>{d.areas.map(area => <tr key={area.slug} className={selected === area.slug ? "is-selected" : ""}>
            <th><Button size="sm" tone="ghost" onClick={() => setSelected(area.slug)}>{area.name}</Button></th>
            {METRICS.map(([key]) => <td key={key}>{label(area.counts[key])}</td>)}
            <td>{d.source === "measured" ? "Measured" : "Sample"}</td>
          </tr>)}</tbody></table></div>
      </Card>
    </>}
  </AppShell>;
}
