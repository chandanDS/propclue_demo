// The channel partner workspace: refer a buyer who asked to be put in touch, and follow your
// referrals. Ported from app.py show_channel_partner. Locked until the partner account is approved.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { http } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Badge, Button, Card, Checkbox, Empty, ErrorNote, Field, Input, Select, Spinner, Textarea } from "../../ui/kit";
import { localIso, when } from "../builder/components/bits";
import { useAct } from "../builder/components/useAct";
import "../builder/builder.css";

interface Referral { ref: string; buyer: string; project: string; status: string; submitted: string; updated: string; visit_at: string | null }
interface Workspace {
  approved: boolean; status: string; company?: string; builder?: { id: number; name: string } | null;
  projects?: { id: number; name: string; locality: string; city: string }[]; referrals?: Referral[];
}

const KEY = ["partner"];

export default function Partner() {
  const q = useQuery({ queryKey: KEY, queryFn: () => http.get<Workspace>("/api/partner") });
  const d = q.data;
  return (
    <AppShell>
      <PageTitle title="Referrals">
        {d?.approved ? `${d.company} · working with ${d.builder?.name ?? "your builder"}.` : "Refer buyers to your approved builder, with their consent."}
      </PageTitle>
      {q.isPending ? <Spinner /> : q.isError ? <ErrorNote error={q.error} /> : !d!.approved ? (
        <Empty title="Your partner account is waiting for approval">
          Referrals open once an admin approves your account and links it to a builder. Current status: {d!.status}.
        </Empty>
      ) : (
        <div className="two-col">
          <ReferralForm data={d!} />
          <Card className="stack">
            <h2 className="card-title">My referrals</h2>
            {d!.referrals!.length ? (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Request</th><th>Buyer</th><th>Project</th><th>Status</th><th>Sent</th></tr></thead>
                  <tbody>{d!.referrals!.map((r) => (
                    <tr key={r.ref}><td>{r.ref}</td><td>{r.buyer}</td><td>{r.project}</td><td><Badge tone="info">{r.status}</Badge></td><td>{when(r.submitted)}</td></tr>
                  ))}</tbody>
                </table>
              </div>
            ) : <p className="muted">No referrals yet. The ones you send show up here with the builder's latest status.</p>}
          </Card>
        </div>
      )}
    </AppShell>
  );
}

function ReferralForm({ data }: { data: Workspace }) {
  const projects = data.projects ?? [];
  const [project, setProject] = useState(projects[0]?.id ?? 0);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [visit, setVisit] = useState(false);
  const [day, setDay] = useState(new Date(Date.now() + 3 * 864e5).toISOString().slice(0, 10));
  const [time, setTime] = useState("11:00");
  const [note, setNote] = useState("");
  const [consent, setConsent] = useState(false);
  const { run, busy } = useAct([KEY]);
  if (!projects.length) return <Empty title="No projects yet">Your builder has no projects in PropClue yet, so there's nothing to refer to.</Empty>;
  const send = async () => {
    const ok = await run("send", () => http.post<{ ref: string; builder: string }>("/api/partner/referrals", {
      project_id: project, buyer_name: name, buyer_email: email, note, consent, visit_at: visit ? localIso(day, time) : null,
    }), (r) => `Referral sent to ${r.builder}. Request ID: ${r.ref}.`);
    if (ok) { setName(""); setEmail(""); setNote(""); setConsent(false); setVisit(false); }
  };
  return (
    <Card className="stack">
      <h2 className="card-title">Refer a buyer</h2>
      <p className="muted small">Only refer someone who has asked you to share their details with this builder. PropClue stores the referral for the builder. It doesn't message the buyer.</p>
      <Field label="Project"><Select value={String(project)} onChange={(e) => setProject(Number(e.target.value))}
        options={projects.map((p) => [String(p.id), `${p.name} · ${p.locality}`] as [string, string])} /></Field>
      <div className="bw-grid2">
        <Field label="Buyer name"><Input value={name} maxLength={100} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Buyer email"><Input type="email" value={email} maxLength={180} onChange={(e) => setEmail(e.target.value)} /></Field>
      </div>
      <Checkbox label="The buyer asked for a site visit" checked={visit} onChange={(e) => setVisit(e.target.checked)} />
      {visit && (
        <div className="bw-grid2">
          <Field label="Preferred visit date"><Input type="date" value={day} onChange={(e) => setDay(e.target.value)} /></Field>
          <Field label="Preferred time"><Input type="time" value={time} onChange={(e) => setTime(e.target.value)} /></Field>
        </div>
      )}
      <Field label="What the builder should know"><Textarea rows={3} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      <Checkbox label="The buyer agreed to share these details with this builder for follow-up" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
      <div><Button tone="primary" busy={busy === "send"} disabled={!name.trim() || !email.includes("@") || !consent} onClick={send}>Send referral to the builder</Button></div>
    </Card>
  );
}
