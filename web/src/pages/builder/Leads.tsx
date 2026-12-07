// Leads: the lead pipeline with updates, the consent-checked CSV export, project inventory and a
// campaign preview. Ported from app.py show_leads and show_builder_inventory. Nothing is sent:
// the Streamlit page's live Twilio test is not part of this app.
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { http, qs } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Badge, Button, Card, Checkbox, Empty, ErrorNote, Field, Input, Modal, Select, Spinner, Tabs, Textarea, rupees } from "../../ui/kit";
import { Kpi, KpiRow, SourceNote, localIso, when } from "./components/bits";
import { useAct } from "./components/useAct";
import "./builder.css";

interface Lead {
  request_id?: number; request_url?: string; visit_when?: string | null;
  id: number; ref: string; buyer_name: string; city: string; locality: string; budget: string; configuration: string; timeline: string;
  project: string; intent: string; last_activity: string; marketing_eligible: boolean; status: string; owner: string; next_action: string;
  source: string; sample: boolean; contact_preference: string; contact_email: string; requested_documents: string; followup_due: boolean;
  history: { at: string; action: string; status: string; note: string; visit_at: string | null; due_at: string | null }[];
}
interface LeadsData {
  builder: { id: number; name: string }; cities: string[]; city: string; items: Lead[];
  metrics: { workflow: number; first_response_hours: number | null; visits: number; bookings: number; closed: number;
    contacted: number; contacted_to_visit: number; visited: number; visit_to_booking: number };
  options: { statuses: string[]; actions: string[] };
}
type Tab = "pipeline" | "inventory" | "campaign";
type Queue = "" | "due" | "week" | "visit";
const pct = (a: number, b: number) => (b ? `${((a / b) * 100).toFixed(1)}%` : null);

export default function Leads() {
  const [city, setCity] = useState("");
  const [tab, setTab] = useState<Tab>("pipeline");
  const q = useQuery({ queryKey: ["builder", "leads", city], queryFn: () => http.get<LeadsData>(`/api/builder/leads${qs({ city })}`), refetchInterval: 30_000 });
  const d = q.data;
  return (
    <AppShell>
      <PageTitle title="Leads" actions={d && d.cities.length > 1 && (
        <Select aria-label="Market" value={d.city} options={d.cities} onChange={(e) => setCity(e.target.value)} />)}>
        Work buyer requests from first contact to booking, keep your inventory current, and preview a campaign for buyers who said yes to marketing.
      </PageTitle>
      {q.isPending ? <Spinner /> : q.isError ? <ErrorNote error={q.error} /> : (
        <>
          <KpiRow>
            <Kpi label="Workflow leads" value={d!.metrics.workflow} note="Buyer requests and partner referrals. Sample leads aren't counted." />
            <Kpi label="Average first response" value={d!.metrics.first_response_hours === null ? "No responses yet" : `${d!.metrics.first_response_hours} h`} />
            <Kpi label="Visits scheduled or done" value={d!.metrics.visits} />
            <Kpi label="Bookings" value={d!.metrics.bookings} tone="good" />
            <Kpi label="Closed or cancelled" value={d!.metrics.closed} />
          </KpiRow>
          <KpiRow>
            <Kpi label="Contact to visit" value={pct(d!.metrics.contacted_to_visit, d!.metrics.contacted) ?? "No contact records"}
              note={`${d!.metrics.contacted_to_visit} of ${d!.metrics.contacted} contacted leads have a visit record.`} />
            <Kpi label="Visit to booking" value={pct(d!.metrics.visit_to_booking, d!.metrics.visited) ?? "No visit records"}
              note={`${d!.metrics.visit_to_booking} of ${d!.metrics.visited} leads with a visit are booked.`} />
          </KpiRow>
          <Tabs value={tab} onChange={setTab} tabs={[["pipeline", "Lead pipeline"], ["inventory", "Project inventory"], ["campaign", "Campaign preview"]]} />
          {tab === "pipeline" && <Pipeline data={d!} />}
          {tab === "inventory" && <Inventory city={d!.city} />}
          {tab === "campaign" && <CampaignPreview city={d!.city} />}
        </>
      )}
    </AppShell>
  );
}

function Pipeline({ data }: { data: LeadsData }) {
  const [locality, setLocality] = useState("");
  const [status, setStatus] = useState("");
  const [queue, setQueue] = useState<Queue>("");
  const [open, setOpen] = useState<Lead | null>(null);
  const localities = useMemo(() => [...new Set(data.items.map((r) => r.locality))].sort(), [data.items]);
  const statuses = useMemo(() => [...new Set(data.items.map((r) => r.status))].sort(), [data.items]);
  const now = Date.now();
  const shown = data.items.filter((r) => (!locality || r.locality === locality) && (!status || r.status === status)
    && (queue !== "due" || r.followup_due) && (queue !== "week" || now - new Date(r.last_activity + "Z").getTime() <= 7 * 864e5)
    && (queue !== "visit" || ["Site visit requested", "Site visit scheduled", "Negotiation"].includes(r.status)));
  if (!data.items.length) return <Empty title="No leads in this market">Leads for your projects show up here when buyers enquire or partners refer them.</Empty>;
  const csv = `/api/builder/leads.csv${qs({ city: data.city, locality, status, queue })}`;
  return (
    <div className="stack">
      <div className="bw-grid3">
        <Field label="Locality"><Select value={locality} onChange={(e) => setLocality(e.target.value)} options={[["", "All"], ...localities.map((l) => [l, l] as [string, string])]} /></Field>
        <Field label="Follow-up status"><Select value={status} onChange={(e) => setStatus(e.target.value)} options={[["", "All"], ...statuses.map((s) => [s, s] as [string, string])]} /></Field>
        <Field label="Work queue"><Select value={queue} onChange={(e) => setQueue(e.target.value as Queue)}
          options={[["", "All leads"], ["due", "Follow-up due"], ["week", "Active in the last 7 days"], ["visit", "Site visit or negotiation"]]} /></Field>
      </div>
      <KpiRow>
        <Kpi label="Leads in view" value={shown.length} />
        <Kpi label="Follow-up due" value={shown.filter((r) => r.followup_due).length} tone={shown.some((r) => r.followup_due) ? "bad" : undefined} />
        <Kpi label="Marketing consent given" value={shown.filter((r) => r.marketing_eligible).length}
          note={<a className="link" href={csv} download>Download these as CSV</a>} />
      </KpiRow>
      <div className="table-wrap">
        <table className="table bw-leads">
          <thead><tr><th>Buyer</th><th>Project</th><th>Budget</th><th>Status</th><th>Next action</th><th>Source</th><th>Last activity</th><th><span className="bw-sr">Open</span></th></tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.id}>
                <td><b>{r.buyer_name}</b><div className="muted small">{r.locality} · {r.configuration} · {r.timeline}</div></td>
                <td>{r.project}{r.visit_when && <div className="muted small">{r.visit_when}</div>}</td>
                <td>{r.budget}</td>
                <td><span className="bw-status">{r.status}</span>{r.followup_due && <> <Badge tone="bad">Follow-up due</Badge></>}</td>
                <td>{r.next_action}</td>
                <td>{r.sample ? <Badge tone="gen">Sample lead</Badge> : r.source}</td>
                <td>{when(r.last_activity, false)}</td>
                <td>{r.request_id ? <Link className="btn btn-secondary btn-sm" to={r.request_url!}>Open request</Link> : <Button size="sm" onClick={() => setOpen(r)}>Work this lead</Button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">The CSV has only the buyers in this view who gave builder-marketing consent. PropClue records each download in the audit log.</p>
      {open && <LeadDialog lead={data.items.find((r) => r.id === open.id) ?? open} options={data.options} onClose={() => setOpen(null)} />}
    </div>
  );
}

function LeadDialog({ lead, options, onClose }: { lead: Lead; options: LeadsData["options"]; onClose: () => void }) {
  const [status, setStatus] = useState(options.statuses.includes(lead.status) ? lead.status : "New");
  const [owner, setOwner] = useState(lead.owner || "Unassigned");
  const [action, setAction] = useState(options.actions[0]);
  const [due, setDue] = useState(false);
  const [dueDate, setDueDate] = useState(new Date(Date.now() + 864e5).toISOString().slice(0, 10));
  const [dueTime, setDueTime] = useState("17:00");
  const [visit, setVisit] = useState(false);
  const [visitDate, setVisitDate] = useState(new Date(Date.now() + 3 * 864e5).toISOString().slice(0, 10));
  const [visitTime, setVisitTime] = useState("11:00");
  const [note, setNote] = useState("");
  const { run, busy } = useAct([["builder", "leads"]]);
  const save = async () => {
    const ok = await run("save", () => http.post(`/api/builder/leads/${lead.id}`, {
      status, owner, action, note, due_at: due ? localIso(dueDate, dueTime) : null, visit_at: visit ? localIso(visitDate, visitTime) : null,
    }), "Lead updated. The change is in its history and the audit log.");
    if (ok) onClose();
  };
  return (
    <Modal open wide title={`${lead.ref} · ${lead.buyer_name}`} onClose={onClose}
      footer={<><Button tone="ghost" onClick={onClose}>Cancel</Button><Button tone="primary" busy={busy === "save"} onClick={save}>Save lead update</Button></>}>
      <div className="two-col">
        <div className="stack">
          <h3 className="bw-sub">Contact and history</h3>
          <p className="muted small">Contact: {lead.contact_email} · Preferred channel: {lead.contact_preference}</p>
          {lead.requested_documents && <p className="muted small">Asked for: {lead.requested_documents}</p>}
          {lead.history.length ? (
            <ol className="enq-tl">
              {lead.history.map((h, i) => (
                <li key={i}><b>{h.action}</b> · {h.status} · {when(h.at)}{h.note && <div>{h.note}</div>}
                  {h.visit_at && <div>Visit {when(h.visit_at)}</div>}{h.due_at && <div>Response due {when(h.due_at)}</div>}</li>
              ))}
            </ol>
          ) : <p className="muted small">No history yet. This is a sample lead.</p>}
        </div>
        <div className="stack">
          <Field label="Pipeline status"><Select options={options.statuses} value={status} onChange={(e) => setStatus(e.target.value)} /></Field>
          <Field label="Assigned to"><Input value={owner} maxLength={80} onChange={(e) => setOwner(e.target.value)} /></Field>
          <Field label="Activity to record"><Select options={options.actions} value={action} onChange={(e) => setAction(e.target.value)} /></Field>
          <Checkbox label="Set a follow-up deadline" checked={due} onChange={(e) => setDue(e.target.checked)} />
          {due && <div className="bw-grid2"><Field label="Follow-up date"><Input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} /></Field>
            <Field label="Time"><Input type="time" value={dueTime} onChange={(e) => setDueTime(e.target.value)} /></Field></div>}
          <Checkbox label="Record a site visit time" checked={visit} onChange={(e) => setVisit(e.target.checked)} />
          {visit && <div className="bw-grid2"><Field label="Visit date"><Input type="date" value={visitDate} onChange={(e) => setVisitDate(e.target.value)} /></Field>
            <Field label="Time"><Input type="time" value={visitTime} onChange={(e) => setVisitTime(e.target.value)} /></Field></div>}
          <Field label="Outcome or next step"><Textarea rows={3} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        </div>
      </div>
    </Modal>
  );
}

interface InventoryData {
  city: string; states: string[];
  projects: { id: number; name: string; locality: string; units: { id: number; unit: string; availability: string; asking_price: number; source: string; verification: string; updated_at: string }[] }[];
}

function Inventory({ city }: { city: string }) {
  const q = useQuery({ queryKey: ["builder", "inventory", city], queryFn: () => http.get<InventoryData>(`/api/builder/inventory${qs({ city })}`) });
  const [project, setProject] = useState<number | null>(null);
  const { run, busy } = useAct([["builder", "inventory"]]);
  if (q.isPending) return <Spinner />;
  if (q.isError) return <ErrorNote error={q.error} />;
  const p = q.data.projects.find((x) => x.id === project) ?? q.data.projects[0];
  if (!p) return <Empty title="No projects in this market">Your projects in this market show up here with their units.</Empty>;
  return (
    <div className="stack">
      <SourceNote kind="Sample">These are sample units. You can change their state for the demo. PropClue stamps each change with the time and marks it as not externally verified. A real inventory feed should replace them.</SourceNote>
      <Field label="Project"><Select value={String(p.id)} onChange={(e) => setProject(Number(e.target.value))}
        options={q.data.projects.map((x) => [String(x.id), `${x.name} · ${x.locality}`] as [string, string])} /></Field>
      <KpiRow>{q.data.states.map((s) => <Kpi key={s} label={s} value={p.units.filter((u) => u.availability === s).length} tag="Sample" />)}</KpiRow>
      {p.units.length ? (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Unit</th><th>State</th><th>Indicative ask</th><th>Source</th><th>Updated</th><th>Verification</th></tr></thead>
            <tbody>{p.units.map((u) => (
              <tr key={u.id}>
                <td>{u.unit}</td>
                <td><Select aria-label={`State of ${u.unit}`} value={u.availability} options={q.data.states} disabled={busy === `u-${u.id}`}
                  onChange={(e) => run(`u-${u.id}`, () => http.post(`/api/builder/inventory/${u.id}`, { availability: e.target.value }), `${u.unit} is now ${e.target.value.toLowerCase()}.`)} /></td>
                <td>{rupees(u.asking_price)}</td><td>{u.source}</td><td>{when(u.updated_at)}</td><td>{u.verification}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      ) : <Empty title="No units for this project">There are no sample units for this project.</Empty>}
    </div>
  );
}

interface Audience {
  city: string; submitted: number; eligible: number; localities: string[]; projects: string[]; recency: string[]; channels: string[];
  segment: { ref: string; buyer_name: string; project: string; locality: string; budget: string; configuration: string; source: string; status: string }[];
  previews: { id: number; name: string; segment: string; audience: number; eligible: number; simulated_responses: number; status: string; created_at: string }[];
}

function CampaignPreview({ city }: { city: string }) {
  const [locality, setLocality] = useState("");
  const [project, setProject] = useState("");
  const [recency, setRecency] = useState("Last 30 days");
  const [channel, setChannel] = useState("SMS");
  const [name, setName] = useState(`${city} buyer update`);
  const [message, setMessage] = useState("Hello, we have a project update that may match your stated preferences. Would you like more details?");
  const params = { city, locality, project, recency };
  const q = useQuery({ queryKey: ["builder", "audience", params], queryFn: () => http.get<Audience>(`/api/builder/audience${qs(params)}`) });
  const { run, busy } = useAct([["builder", "audience"]]);
  if (q.isPending) return <Spinner />;
  if (q.isError) return <ErrorNote error={q.error} />;
  const a = q.data;
  const preview = () => run("preview", () => http.post<{ simulated_responses: number; eligible: number }>("/api/builder/campaign-preview",
    { ...params, name, channel, message }), (r) => `Preview done: ${r.eligible} eligible buyers, ${r.simulated_responses} simulated responses. Nothing was sent.`);
  return (
    <div className="stack">
      <p className="muted">Submitted requests, then a consent check, then a relevant audience, then a preview. Sample leads, closed leads and bookings are left out, and each buyer appears once.</p>
      <div className="bw-steps">
        <div><small>1 · Audience</small><b>{a.submitted} submitted requests</b><span>Buyer requests and partner referrals only.</span></div>
        <div><small>2 · Consent check</small><b>{a.eligible} eligible</b><span>Leaves out anyone without builder-marketing consent.</span></div>
        <div><small>3 · Channel</small><b>{channel}</b><span>A preview only. No message is sent.</span></div>
        <div><small>4 · Outcome</small><b>Simulated</b><span>Response counts are made up for the demo.</span></div>
      </div>
      {!a.submitted ? <Empty title="No submitted requests yet">Buyer requests and partner referrals for your projects show up here. Buyers need marketing consent before they can be in a preview.</Empty> : (
        <>
          <div className="bw-grid3">
            <Field label="Locality"><Select value={locality} onChange={(e) => setLocality(e.target.value)} options={[["", "Any locality"], ...a.localities.map((l) => [l, l] as [string, string])]} /></Field>
            <Field label="Project"><Select value={project} onChange={(e) => setProject(e.target.value)} options={[["", "Any project"], ...a.projects.map((l) => [l, l] as [string, string])]} /></Field>
            <Field label="Recent activity"><Select value={recency} onChange={(e) => setRecency(e.target.value)} options={a.recency} /></Field>
          </div>
          {a.segment.length ? (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Buyer</th><th>Project</th><th>Locality</th><th>Budget</th><th>Source</th><th>Status</th></tr></thead>
                <tbody>{a.segment.map((r) => <tr key={r.ref}><td>{r.buyer_name}</td><td>{r.project}</td><td>{r.locality}</td><td>{r.budget}</td><td>{r.source}</td><td>{r.status}</td></tr>)}</tbody>
              </table>
            </div>
          ) : <Empty title="No one matches yet">No active buyers with marketing consent match these filters. Widen the filters, or check consent in the lead pipeline.</Empty>}
        </>
      )}
      <Card className="stack">
        <div className="bw-grid3">
          <Field label="Channel"><Select value={channel} onChange={(e) => setChannel(e.target.value)} options={a.channels} /></Field>
          <Field label="Campaign name"><Input value={name} maxLength={140} onChange={(e) => setName(e.target.value)} /></Field>
        </div>
        <Field label="Draft message"><Textarea rows={3} maxLength={1000} value={message} onChange={(e) => setMessage(e.target.value)} /></Field>
        <div><Button tone="primary" busy={busy === "preview"} disabled={!a.segment.length} onClick={preview}>Run campaign preview</Button></div>
        <p className="muted small">A preview saves the audience counts and a simulated response count. No SMS, WhatsApp message or call goes out. Live sending isn't part of this app.</p>
      </Card>
      {!!a.previews.length && (
        <Card className="stack">
          <h3 className="card-title">Earlier previews</h3>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Name</th><th>Segment</th><th>Audience</th><th>Eligible</th><th>Responses</th><th>When</th></tr></thead>
              <tbody>{a.previews.map((c) => (
                <tr key={c.id}><td>{c.name}</td><td>{c.segment}</td><td>{c.audience}</td><td>{c.eligible}</td>
                  <td>{c.simulated_responses} <Badge tone="gen">Simulated</Badge></td><td>{when(c.created_at)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
