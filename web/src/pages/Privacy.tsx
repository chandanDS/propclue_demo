import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../lib/auth";
import { http } from "../lib/http";
import { AppShell, PageTitle } from "../shell/AppShell";
import { Button, Card, Checkbox, ErrorNote, Spinner, useToast } from "../ui/kit";

interface Consents {
  purposes: { key: string; label: string; granted: boolean }[];
  history: { purpose: string; granted: boolean; source: string; recorded_at: string }[];
}

export default function Privacy() {
  const q = useQuery({ queryKey: ["consents"], queryFn: () => http.get<Consents>("/api/me/consents") });
  const [choices, setChoices] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);
  const client = useQueryClient();
  const toast = useToast();
  const { setUser } = useAuth();
  const navigate = useNavigate();
  useEffect(() => { if (q.data) setChoices(Object.fromEntries(q.data.purposes.map((p) => [p.key, p.granted]))); }, [q.data]);

  const save = async () => {
    setBusy(true);
    try {
      client.setQueryData(["consents"], await http.put<Consents>("/api/me/consents", { choices }));
      toast("Your choices are saved, with the time you made them.");
    } catch (e) { toast((e as Error).message, "bad"); } finally { setBusy(false); }
  };
  const everywhere = async () => {
    await http.post("/api/auth/signout-everywhere");
    setUser(null);
    navigate("/signin");
  };

  return (
    <AppShell>
      <PageTitle title="Privacy and sign-in">Choose what PropClue may do with your data. Every change is kept with its date.</PageTitle>
      {q.isPending ? <Spinner /> : q.isError ? <ErrorNote error={q.error} /> : (
        <div className="two-col">
          <Card className="stack">
            <h2 className="card-title">Your choices</h2>
            {q.data.purposes.map((p) => (
              <Checkbox key={p.key} label={p.label} checked={!!choices[p.key]}
                hint={p.key === "builder_contact" ? "Turn off to hide your email and phone from builders. They still see the request and its status." : undefined}
                onChange={(e) => setChoices((c) => ({ ...c, [p.key]: e.target.checked }))} />
            ))}
            <div><Button tone="primary" busy={busy} onClick={save}>Save choices</Button></div>
          </Card>
          <Card className="stack">
            <h2 className="card-title">Signed-in devices</h2>
            <p className="muted">PropClue keeps you signed in for 14 days on each device where you ticked "Keep me signed in". If you used a shared or lost device, sign out everywhere. You'll need to sign in again here too.</p>
            <div><Button tone="danger" onClick={everywhere}>Sign out on all devices</Button></div>
          </Card>
          <Card className="stack span-2">
            <h2 className="card-title">History</h2>
            {q.data.history.length ? (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Purpose</th><th>Choice</th><th>Where</th><th>When</th></tr></thead>
                  <tbody>
                    {q.data.history.map((h, i) => (
                      <tr key={i}><td>{h.purpose}</td><td>{h.granted ? "Allowed" : "Not allowed"}</td><td>{h.source}</td>
                        <td>{new Date(h.recorded_at + "Z").toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <p className="muted">No choices recorded yet.</p>}
          </Card>
        </div>
      )}
    </AppShell>
  );
}
