// Platform overview for admins: counts, accounts by role, the audit log, and the demo reset.
// Ported from app.py show_admin. The reset is destructive, so it sits behind a typed confirmation.
import { useState } from "react";
import { useNavigate } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../../lib/auth";
import { http } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Button, Card, ErrorNote, Field, Input, Modal, Spinner, useToast } from "../../ui/kit";
import { Kpi, KpiRow, SourceNote, when } from "../builder/components/bits";
import "../builder/builder.css";

interface PlatformData {
  demo_mode: boolean;
  counts: { buyers: number; projects: number; events: number; leads: number; requests: number };
  roles: { role: string; accounts: number }[];
  audit: { id: number; action: string; detail: string; actor: string; at: string }[];
  database: string; reset_word: string; reset_deletes: string[];
}
const ROLE: Record<string, string> = { buyer: "Buyers", builder: "Builders", channel_partner: "Channel partners", admin: "Admins" };

export default function Platform() {
  const q = useQuery({ queryKey: ["admin", "platform"], queryFn: () => http.get<PlatformData>("/api/admin/platform") });
  const [reset, setReset] = useState(false);
  const d = q.data;
  const peak = Math.max(1, ...(d?.roles.map((r) => r.accounts) ?? [1]));
  return (
    <AppShell>
      <PageTitle title="Platform" actions={d?.demo_mode ? <Button tone="danger" onClick={() => setReset(true)}>Reset demo data</Button> : undefined}>
        Accounts, activity and the audit trail for this PropClue demo.
      </PageTitle>
      {q.isPending ? <Spinner /> : q.isError ? <ErrorNote error={q.error} /> : (
        <>
          <KpiRow>
            <Kpi label="Buyers" value={d!.counts.buyers.toLocaleString("en-IN")} tag="Sample" />
            <Kpi label="Projects" value={d!.counts.projects.toLocaleString("en-IN")} />
            <Kpi label="Activity records" value={d!.counts.events.toLocaleString("en-IN")} tag="Sample" />
            <Kpi label="Leads" value={d!.counts.leads.toLocaleString("en-IN")} />
            <Kpi label="Buyer requests" value={d!.counts.requests.toLocaleString("en-IN")} />
          </KpiRow>
          {d!.demo_mode && <SourceNote kind="Sample">Most buyers, activity records and leads are synthetic records seeded for the demo. The app database is a {d!.database}.</SourceNote>}
          <div className="two-col">
            <Card className="stack">
              <h2 className="card-title">Accounts by role</h2>
              <div className="bw-mix">
                {d!.roles.map((r) => (
                  <div key={r.role} className="bw-mix-row">
                    <span>{ROLE[r.role] ?? r.role}</span>
                    <div className="bw-mix-bar"><i style={{ width: `${(r.accounts / peak) * 100}%` }} /></div>
                    <b>{r.accounts.toLocaleString("en-IN")}</b>
                  </div>
                ))}
              </div>
            </Card>
            <Card className="stack">
              <h2 className="card-title">Account access</h2>
              <p className="muted">Buyers, builders and channel partners choose their account type at signup. Admins review project claims and listing changes.</p>
            </Card>
            <Card className="stack span-2">
              <h2 className="card-title">Recent audit activity</h2>
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Action</th><th>Detail</th><th>By</th><th>When</th></tr></thead>
                  <tbody>{d!.audit.map((a) => (
                    <tr key={a.id}><td>{a.action.replace(/_/g, " ")}</td><td className="bw-wrap">{a.detail}</td><td>{a.actor}</td><td>{when(a.at)}</td></tr>
                  ))}</tbody>
                </table>
              </div>
            </Card>
          </div>
          {reset && <ResetDialog data={d!} onClose={() => setReset(false)} />}
        </>
      )}
    </AppShell>
  );
}

function ResetDialog({ data, onClose }: { data: PlatformData; onClose: () => void }) {
  const [word, setWord] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const client = useQueryClient();
  const { setUser } = useAuth();
  const navigate = useNavigate();
  const go = async () => {
    setBusy(true);
    try {
      const r = await http.post<{ message: string }>("/api/admin/reset-demo", { confirm: word });
      setUser(null);
      client.clear();
      toast(r.message);
      navigate("/signin");
    } catch (e) { toast((e as Error).message, "bad"); setBusy(false); }
  };
  return (
    <Modal open title="Reset the demo data?" onClose={onClose}
      footer={<><Button tone="ghost" onClick={onClose}>Keep the data</Button>
        <Button tone="danger" busy={busy} disabled={word !== data.reset_word} onClick={go}>Delete and reseed</Button></>}>
      <div className="stack">
        <p>This deletes everything in the app database and can't be undone:</p>
        <ul className="bw-list">{data.reset_deletes.map((x) => <li key={x}>{x}</li>)}</ul>
        <p className="muted">The synthetic demo records come back, and the demo accounts get their password again. You'll be signed out.</p>
        <Field label={`Type ${data.reset_word} to confirm`}><Input value={word} autoComplete="off" onChange={(e) => setWord(e.target.value)} /></Field>
      </div>
    </Modal>
  );
}
