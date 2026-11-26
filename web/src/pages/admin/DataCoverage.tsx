// Data coverage: the tracked datasets and their licensing (app.py show_coverage), plus a
// read-only view of the pipeline status (pipelines.status.export).
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { http } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Badge, Card, ErrorNote, Input, Spinner, Tabs } from "../../ui/kit";
import { Kpi, KpiRow, when } from "../builder/components/bits";
import "../builder/builder.css";

interface Sources {
  items: { dataset: string; category: string; source: string; type: string; coverage: string; licensing: string;
    verification: string; priority: string; substitute: string }[];
  tracked: number; synthetic: number;
}
interface Pipelines {
  available: boolean; reason?: string; generated_at?: string; job_counts?: Record<string, number>;
  sources?: { id: string; name: string; owner: string; licence: string; status: string;
    freshness: { state: string; age_hours: number | null; last_ok: string | null }; current_facts: number;
    last_run: { status: string; started: string; message: string | null } | null }[];
  schema?: { entity: string; label: string; count: number; filled: number }[];
}
const FRESH: Record<string, "good" | "warn" | "bad" | "neutral"> = { fresh: "good", due: "warn", stale: "bad", never: "bad" };

export default function DataCoverage() {
  const [tab, setTab] = useState<"sources" | "pipelines">("sources");
  return (
    <AppShell>
      <PageTitle title="Data coverage">What is synthetic, what is connected, and what still needs an authorised source.</PageTitle>
      <Tabs value={tab} onChange={setTab} tabs={[["sources", "Datasets and licensing"], ["pipelines", "Pipeline status"]]} />
      {tab === "sources" ? <DataSources /> : <PipelineStatus />}
    </AppShell>
  );
}

function DataSources() {
  const q = useQuery({ queryKey: ["admin", "sources"], queryFn: () => http.get<Sources & { connected: { name: string; licence: string; facts: number }[] }>("/api/admin/data-sources") });
  const [find, setFind] = useState("");
  if (q.isPending) return <Spinner />;
  if (q.isError) return <ErrorNote error={q.error} />;
  const needle = find.trim().toLowerCase();
  const rows = q.data.items.filter((r) => !needle || Object.values(r).some((v) => v.toLowerCase().includes(needle)));
  return (
    <div className="stack">
      <KpiRow>
        <Kpi label="Tracked datasets" value={q.data.tracked} />
        <Kpi label="Open data sources loading" value={q.data.connected.length}
          note={q.data.connected.length ? "Through the pipelines. No paid or licensed feed is connected yet" : "None loading, or the pipeline database is down"} />
        <Kpi label="Synthetic demo sources" value={q.data.synthetic} tag="Generated" />
      </KpiRow>
      <Input aria-label="Filter datasets" placeholder="Filter by dataset, source or status" value={find} onChange={(e) => setFind(e.target.value)} />
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Dataset</th><th>Category</th><th>Candidate source</th><th>Type</th><th>Coverage</th><th>Licensing</th><th>Verification</th><th>Priority</th><th>Demo stand-in</th></tr></thead>
          <tbody>{rows.map((r, i) => (
            <tr key={i}><td><b>{r.dataset}</b></td><td>{r.category}</td><td>{r.source}</td><td>{r.type}</td><td>{r.coverage}</td>
              <td>{r.licensing}</td><td>{r.verification}</td><td><Badge tone={r.priority === "Critical" ? "bad" : r.priority === "High" ? "warn" : "neutral"}>{r.priority}</Badge></td><td>{r.substitute}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <Card className="stack">
        <h2 className="card-title">Procurement shortlist</h2>
        <ol className="bw-list">
          <li>Critical: state-authorised transaction, land and legal records, and RERA project approvals.</li>
          <li>High: licensed building footprints, parcels, builder inventory, rental listings and places of interest.</li>
          <li>Medium: environmental and infrastructure observations, with their refresh cadence and permitted use.</li>
        </ol>
        <p className="muted small">The candidate suppliers aren't connected or endorsed. Check licence, geography, update cadence and permitted use before you buy.</p>
      </Card>
    </div>
  );
}

function PipelineStatus() {
  const q = useQuery({ queryKey: ["admin", "pipelines"], queryFn: () => http.get<Pipelines>("/api/admin/pipelines") });
  if (q.isPending) return <Spinner label="Reading the pipeline status" />;
  if (q.isError) return <ErrorNote error={q.error} />;
  const d = q.data;
  if (!d.available) return <p className="error-note">{d.reason} Start the pipeline database and try again.</p>;
  return (
    <div className="stack">
      <p className="muted small">Read-only. Generated {when(d.generated_at)}. Jobs: {Object.entries(d.job_counts ?? {}).map(([k, v]) => `${v} ${k}`).join(", ") || "none"}.</p>
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Source</th><th>Licence</th><th>Freshness</th><th>Last good run</th><th>Current facts</th><th>Last run</th></tr></thead>
          <tbody>{d.sources!.map((s) => (
            <tr key={s.id}><td><b>{s.name}</b><div className="muted small">{s.owner}</div></td><td>{s.licence}</td>
              <td><Badge tone={FRESH[s.freshness.state] ?? "neutral"}>{s.freshness.state}</Badge></td>
              <td>{when(s.freshness.last_ok)}</td><td>{s.current_facts.toLocaleString("en-IN")}</td>
              <td>{s.last_run ? <>{s.last_run.status}{s.last_run.message && <div className="muted small bw-wrap">{s.last_run.message}</div>}</> : "Never run"}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <h2 className="card-title">Schema coverage</h2>
      <KpiRow>{d.schema!.map((e) => <Kpi key={e.entity} label={e.label} value={e.count.toLocaleString("en-IN")} note={`Fields ${e.filled}% filled on average`} />)}</KpiRow>
    </div>
  );
}
