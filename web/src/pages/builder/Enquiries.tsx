import type { CareSummary } from "../../lib/care";
import { CareHistory } from "../../ui/CareHistory";
// The builder's enquiries board: buyer requests moved along the sales workflow. Ported from
// builder_ui.py render_builder_enquiries. Each step tells the buyer in PropClue. Nothing else is sent.
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { http } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Badge, Button, Chip, Empty, ErrorNote, Field, Input, Modal, Select, Spinner } from "../../ui/kit";
import { initials, Kpi, KpiRow, Segmented, SourceNote, when } from "./components/bits";
import { useAct } from "./components/useAct";
import "./builder.css";

interface EnquiryEvent { at: string; who: string; status: string; note: string; age: string }
interface Enquiry {
  care: CareSummary;
  id: number; kind: "enquiry" | "visit"; kind_label: string; status: string; status_label: string; column: string;
  contact_name: string; sample: boolean; phone: string; email: string; project_name: string; locality: string;
  message: string; visit_date: string | null; visit_slot: string; visitors: number; when: string | null; pickup_time: string;
  age: string; overdue: boolean; steps_total: number; steps_done: number;
  next: { status: string; action: string; books_visit: boolean } | null; can_close: boolean; events: EnquiryEvent[];
}
interface Board {
  demo_mode: boolean;
  builder: { id: number; name: string }; stand_in_note: string | null; columns: string[];
  metrics: { waiting: number; upcoming: number; in_progress: number; won: number; win_rate: number | null };
  items: Enquiry[];
  options: { slots: string[]; close_reasons: string[]; docket_items: string[]; cab_types: Record<string, string>;
    loan_partners: string[]; earliest_visit: string };
}

const KEY = ["builder", "enquiries"];
type Filter = "all" | "visit" | "enquiry";
type Dialog = { kind: "book" | "lost" | "care"; item: Enquiry } | null;

export default function Enquiries() {
  const [params, setParams] = useSearchParams();
  const requestId = params.get("request");
  const q = useQuery({ queryKey: KEY, queryFn: () => http.get<Board>("/api/builder/enquiries"), refetchInterval: 30_000 });
  const [filter, setFilter] = useState<Filter>("all");
  const [dialog, setDialog] = useState<Dialog>(null);
  const { run, busy } = useAct([KEY, ["builder", "leads"]]);
  const shown = useMemo(() => (q.data?.items ?? []).filter((i) => (filter === "all" || i.kind === filter) && (!requestId || String(i.id) === requestId)), [q.data, filter, requestId]);

  const advance = (item: Enquiry, body: object = {}) =>
    run(`next-${item.id}`, () => http.post<{ told: string }>(`/api/builder/enquiries/${item.id}/advance`, body),
      (r) => r.told ? `${item.contact_name} has been told: ${r.told}.` : "Moved to the next step.");
  const sample = () => run("sample", () => http.post("/api/builder/enquiries/sample"), "A sample request is on your board.");

  return (
    <AppShell>
      <PageTitle title="Enquiries and site visits"
        actions={q.data?.demo_mode ? <Button onClick={sample} busy={busy === "sample"} title="Creates a request from a sample buyer for one of your projects">Add a sample request</Button> : undefined}>
        {q.data ? `Requests from buyers for ${q.data.builder.name} projects.` : "Requests from buyers for your projects."} Move each one along and the buyer gets a notification at every step.
      </PageTitle>
      {q.isPending ? <Spinner /> : q.isError ? <ErrorNote error={q.error} /> : (
        <>
          {q.data.stand_in_note && <p className="muted small">{q.data.stand_in_note}</p>}
          <KpiRow>
            <Kpi label="Waiting for a reply" value={q.data.metrics.waiting} tone={q.data.metrics.waiting ? "warn" : undefined} />
            <Kpi label="Visits coming up" value={q.data.metrics.upcoming} />
            <Kpi label="In progress" value={q.data.metrics.in_progress} />
            <Kpi label="Won" value={q.data.metrics.won} tone="good" />
            <Kpi label="Win rate" value={q.data.metrics.win_rate === null ? "No decisions yet" : `${Math.round(q.data.metrics.win_rate * 100)}%`} />
          </KpiRow>
          <div className="bw-toolbar">
            <Segmented label="Show" value={filter} onChange={setFilter}
              options={[["all", "All"], ["visit", "Site visits"], ["enquiry", "Enquiries"]]} />
          </div>
          {requestId && <p className="muted small">{shown.length ? `Showing request #${requestId}.` : "This request is not available on your board."} <Button tone="ghost" size="sm" onClick={() => setParams(p => { p.delete("request"); return p; })}>Show all requests</Button></p>}
          {!q.data.items.length ? (
            <Empty title="No requests yet">Requests for your confirmed projects appear here. Claim your projects from Your projects and wait for staff confirmation.{q.data.demo_mode && " Use Add a sample request to try the demo workflow."}</Empty>
          ) : (
            <div className="bw-board" style={{ gridTemplateColumns: `repeat(${q.data.columns.length}, minmax(200px, 1fr))` }}>
              {q.data.columns.map((col) => {
                const items = shown.filter((i) => i.column === col);
                return (
                  <section key={col} className={`bw-col col-${col.toLowerCase().replace(/\s+/g, "-")}`} aria-label={col}>
                    <header className="bw-col-head"><span>{col}</span><b>{items.length}</b></header>
                    {!items.length && <div className="bw-col-empty">Nothing here</div>}
                    {items.map((item) => (
                      <EnquiryCard key={item.id} item={item} busy={busy === `next-${item.id}`}
                        onNext={() => item.next?.books_visit ? setDialog({ kind: "book", item }) : advance(item)}
                        onLost={() => setDialog({ kind: "lost", item })} onCare={() => setDialog({ kind: "care", item })} />
                    ))}
                  </section>
                );
              })}
            </div>
          )}
          <SourceNote kind="Simulated">This is a simulation of the sales workflow. Buyers get notifications inside PropClue only. No SMS, email or call is sent, and cab bookings are made up.</SourceNote>
          {dialog?.kind === "book" && <BookVisit item={q.data.items.find((i) => i.id === dialog.item.id) ?? dialog.item} options={q.data.options} onClose={() => setDialog(null)}
            onBook={async (body) => { if (await advance(dialog.item, body)) setDialog(null); }} busy={busy === `next-${dialog.item.id}`} />}
          {dialog?.kind === "lost" && <CloseLost item={q.data.items.find((i) => i.id === dialog.item.id) ?? dialog.item} reasons={q.data.options.close_reasons} onClose={() => setDialog(null)} />}
          {dialog?.kind === "care" && <CareDialog item={q.data.items.find((i) => i.id === dialog.item.id) ?? dialog.item}
            options={q.data.options} onClose={() => setDialog(null)} />}
        </>
      )}
    </AppShell>
  );
}

function EnquiryCard({ item, busy, onNext, onLost, onCare }: {
  item: Enquiry; busy: boolean; onNext: () => void; onLost: () => void; onCare: () => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <article className={`bw-card enq-card col-${item.column.toLowerCase().replace(/\s+/g, "-")}`}>
      <div className="enq-top">
        <Badge tone={item.kind === "visit" ? "info" : "neutral"}>{item.kind_label}</Badge>
        {item.sample && <Badge tone="gen">Sample</Badge>}
        {item.overdue && <Badge tone="bad">Reply due</Badge>}
        <span className="enq-age">{item.age}</span>
      </div>
      <div className="enq-who">
        <span className="enq-av" aria-hidden="true">{initials(item.contact_name)}</span>
        <div><b>{item.contact_name}</b><span>{item.project_name}{item.locality ? ` · ${item.locality}` : ""}</span></div>
      </div>
      <div className="enq-meta">{item.phone} · {item.email}</div>
      {item.when && <div className="enq-visit">Visit · {item.when} · {item.visitors} {item.visitors === 1 ? "person" : "people"}</div>}
      {item.message && <p className="enq-msg">"{item.message.slice(0, 160)}"</p>}
      <div className="enq-steps" aria-label={`Step ${item.steps_done} of ${item.steps_total}`}>
        {Array.from({ length: item.steps_total }, (_, i) => <i key={i} className={i < item.steps_done ? "on" : ""} />)}
      </div>
      <div className="enq-status">{item.status_label}</div>
      <div className="enq-actions">
        {item.next && <Button tone="primary" size="sm" busy={busy} onClick={onNext}>{item.next.action}</Button>}
        {item.can_close && <Button size="sm" tone="ghost" onClick={onLost}>Lost</Button>}
        {item.status !== "Closed" && <Button size="sm" onClick={onCare}>Customer care</Button>}
      </div>
      <button type="button" className="link-button enq-tl-toggle" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {open ? "Hide timeline" : `Timeline (${item.events.length})`}
      </button>
      {open && (
        <ol className="enq-tl">
          {item.events.map((e, i) => (
            <li key={i}><b>{e.status}</b> · {e.who} · <span title={when(e.at)}>{e.age}</span>{e.note && <div>{e.note}</div>}</li>
          ))}
        </ol>
      )}
    </article>
  );
}

function BookVisit({ item, options, onClose, onBook, busy }: {
  item: Enquiry; options: Board["options"]; onClose: () => void; busy: boolean;
  onBook: (body: { visit_date: string; visit_slot: string }) => void;
}) {
  const first = new Date(options.earliest_visit);
  first.setDate(first.getDate() + 1);
  const [day, setDay] = useState(first.toISOString().slice(0, 10));
  const [slot, setSlot] = useState(options.slots[0]);
  return (
    <Modal open title={`Book a site visit for ${item.contact_name}`} onClose={onClose}
      footer={<><Button tone="ghost" onClick={onClose}>Cancel</Button>
        <Button tone="primary" busy={busy} onClick={() => onBook({ visit_date: day, visit_slot: slot })}>Book and tell the buyer</Button></>}>
      <div className="stack">
        <p className="muted">{item.project_name}. The buyer gets a notification with the date and time.</p>
        <Field label="Visit date"><Input type="date" value={day} min={options.earliest_visit} onChange={(e) => setDay(e.target.value)} /></Field>
        <Field label="Time"><Select options={options.slots} value={slot} onChange={(e) => setSlot(e.target.value)} /></Field>
      </div>
    </Modal>
  );
}

function CloseLost({ item, reasons, onClose }: { item: Enquiry; reasons: string[]; onClose: () => void }) {
  const [reason, setReason] = useState(reasons[0]);
  const { run, busy } = useAct([KEY, ["builder", "leads"]]);
  const go = async () => {
    const ok = await run("lost", () => http.post(`/api/builder/enquiries/${item.id}/close`, { reason }), `${item.contact_name} moved to Lost.`);
    if (ok) onClose();
  };
  return (
    <Modal open title="Move to Lost" onClose={onClose}
      footer={<><Button tone="ghost" onClick={onClose}>Cancel</Button><Button tone="danger" busy={busy === "lost"} onClick={go}>Move to Lost</Button></>}>
      <div className="stack">
        <p className="muted">{item.contact_name} will be told the request is closed, with this reason.</p>
        <Field label="Why is it lost?"><Select options={reasons} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      </div>
    </Modal>
  );
}

function CareDialog({ item, options, onClose }: { item: Enquiry; options: Board["options"]; onClose: () => void }) {
  const { run, busy } = useAct([KEY, ["builder", "leads"]]);
  const [docs, setDocs] = useState(["Brochure", "Floor plans"]);
  const [channel, setChannel] = useState<"email" | "whatsapp">("email");
  const [cab, setCab] = useState(item.visitors <= 4 ? "Sedan" : "SUV");
  const [keys] = useState(() => new Map<string, string>());
  const consent = item.care.consent, services = item.care.options;
  const allowed = consent.contact_allowed && (channel === "email" ? consent.email && consent.email_updates_enabled && services.email_ready : consent.whatsapp && services.whatsapp_ready);
  const care = (action: string, body: object = {}) => {
    const signature = JSON.stringify({ action, channel, ...body });
    if (!keys.has(signature)) keys.set(signature, crypto.randomUUID());
    return run(action, () => http.post<{ message: string }>(`/api/builder/enquiries/${item.id}/care`,
      { action, channel, idempotency_key: keys.get(signature), ...body }), (r) => r.message);
  };
  const visit = item.status === "Confirmed" && !!item.visit_date;
  return <Modal open wide title={`Customer care for ${item.contact_name}`} onClose={onClose} footer={<Button onClick={onClose}>Done</Button>}>
    <div className="stack">
      <p className="muted">Only the buyer can grant these permissions from their request card. Queued actions are not treated as delivered or booked until the provider confirms.</p>
      {!consent.contact_allowed && <p className="error-note">The buyer has withdrawn contact sharing.</p>}
      <Field label="Docket and location channel"><Select value={channel} onChange={(e) => setChannel(e.target.value as "email" | "whatsapp")}
        options={[["email", "Email"], ["whatsapp", "WhatsApp"]]} /></Field>
      {!allowed && <p className="muted small">This channel needs buyer permission and a connected provider. Email also respects the buyer's unsubscribe choice.</p>}
      <section className="bw-care"><h3>Information docket</h3>
        <div className="chips-row">{options.docket_items.map((d) => <Chip key={d} on={docs.includes(d)}
          onClick={() => setDocs((old) => old.includes(d) ? old.filter((v) => v !== d) : [...old, d])}>{d}</Chip>)}</div>
        <p className="small muted">Only published materials can be shared. Missing documents must be uploaded and approved first.</p>
        <Button size="sm" busy={busy === "docket"} disabled={!allowed || !docs.length || !!busy} onClick={() => care("docket", { items: docs })}>Send docket</Button>
        <Button size="sm" busy={busy === "location"} disabled={!allowed || !!busy} onClick={() => care("location")}>Send site location</Button>
      </section>
      <section className="bw-care"><h3>Cab for a confirmed visit</h3>
        <p>{services.cab_partner.ready ? services.cab_partner.name : "Cab partner is not connected."}</p>
        <p className="small">Buyer-approved pickup: {consent.pickup || "Not provided"}. Pickup at {item.pickup_time} IST, 45 minutes before the confirmed visit.</p>
        <Field label="Vehicle"><Select value={cab} onChange={(e) => setCab(e.target.value)} options={Object.keys(options.cab_types)} /></Field>
        <Button size="sm" busy={busy === "cab"} disabled={!visit || !consent.cab || !consent.contact_allowed || !services.cab_partner.ready || !!busy}
          onClick={() => care("cab", { cab_type: cab })}>Request cab booking</Button>
      </section>
      <section className="bw-care"><h3>Visit reminders</h3>
        <p className="small">24 hours and 2 hours before the visit, using the buyer's chosen {consent.reminder_channel} channel. Future reminders are scheduled automatically when permission and a confirmed visit are in place.</p>
        <Button size="sm" busy={busy === "reminder"} disabled={!visit || !consent.reminders || !consent.contact_allowed || !!busy}
          onClick={() => care("reminder")}>Schedule visit reminders</Button>
      </section>
      <section className="bw-care"><h3>Home-loan assistance</h3>
        <p>{services.loan_partner.ready ? services.loan_partner.name : "Loan partner is not connected."}</p>
        <Button size="sm" busy={busy === "loan"} disabled={!consent.loan || !consent.contact_allowed || !services.loan_partner.ready || !!busy}
          onClick={() => care("loan", { partner: services.loan_partner.name })}>Send consented referral</Button>
      </section>
      <CareHistory jobs={item.care.jobs} />
    </div>
  </Modal>;
}
