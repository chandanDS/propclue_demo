import { useState } from "react";
import { useSearchParams } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { http } from "../lib/http";
import { AppShell, PageTitle } from "../shell/AppShell";
import { Button, Card, Checkbox, ErrorNote, Spinner } from "../ui/kit";

interface Preference { request_updates: boolean; essential_password_resets: boolean }

export function EmailSettings() {
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const q = useQuery({ queryKey: ["email-preferences"], queryFn: () => http.get<Preference>("/api/me/email-preferences") });
  return <Card className="stack">
    <h2 className="card-title">Email notifications</h2>
    {q.isPending ? <Spinner /> : q.isError ? <ErrorNote error={q.error} /> : <Checkbox
      label="Email me about my requests" checked={q.data.request_updates} disabled={busy}
      hint="Builder inbox: new enquiries and site visit requests. Buyer inbox: request status changes."
      onChange={async (e) => {
        const enabled = e.target.checked; setBusy(true); setError(null);
        try { client.setQueryData(["email-preferences"], await http.put<Preference>("/api/me/email-preferences", { request_updates: enabled })); }
        catch (issue) { setError(issue as Error); }
        finally { setBusy(false); }
      }} />}
    <p className="fine">Password reset emails are essential and cannot be turned off. In-app notifications continue with either choice.</p>
    {error && <ErrorNote error={error} />}
  </Card>;
}

export default function EmailPreferences() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const valid = /^[A-Za-z0-9_-]{43}$/.test(token);
  return <AppShell>
    <meta name="referrer" content="no-referrer" />
    <PageTitle title="Email preferences">Choose whether to receive request updates from PropClue.</PageTitle>
    <Card className="stack">
      {done ? <p role="status">You are unsubscribed from request-update emails.</p> : valid ? <>
        <p>Stop emails about new enquiries, site visits and request status changes?</p>
        <Button tone="primary" busy={busy} onClick={async () => {
          setBusy(true); setError(null);
          try { await http.post(`/api/email/unsubscribe/${encodeURIComponent(token)}`); setDone(true); }
          catch (issue) { setError(issue as Error); }
          finally { setBusy(false); }
        }}>Unsubscribe from request updates</Button>
      </> : <p>This email preference link is invalid. You can change your email choices under Privacy and sign-in after signing in.</p>}
      <p className="fine">Password reset emails remain available. In-app notifications continue. You can turn request emails back on under Privacy and sign-in.</p>
      {error && <ErrorNote error={error} />}
    </Card>
  </AppShell>;
}
