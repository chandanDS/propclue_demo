import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { http } from "../../../lib/http";
import type { CareSummary, CareConsent } from "../../../lib/care";
import { CareHistory } from "../../../ui/CareHistory";
import { Button, Checkbox, ErrorNote, Field, Input, Select } from "../../../ui/kit";

export function CarePreferences({ requestId, initial }: { requestId: number; initial: CareSummary }) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const query = useQuery({ queryKey: ["request-care", requestId], queryFn: () => http.get<CareSummary>(`/api/me/requests/${requestId}/care`),
    initialData: initial, enabled: open, refetchInterval: 30_000 });
  const [form, setForm] = useState(initial.consent);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (query.data) setForm(query.data.consent); }, [query.data?.consent.version]);
  const data = query.data ?? initial;
  const update = <K extends keyof CareConsent>(key: K, value: CareConsent[K]) => { setForm((old) => ({ ...old, [key]: value })); setSaved(false); };
  const save = async (withdraw = false) => {
    setBusy(true); setError(null); setSaved(false);
    const body = withdraw ? { expected_version: form.version, email: false, whatsapp: false, cab: false, loan: false, reminders: false } : {
      expected_version: form.version, email: form.email, whatsapp: form.whatsapp, cab: form.cab, loan: form.loan, reminders: form.reminders,
      reminder_channel: form.reminder_channel, pickup: form.pickup,
      cab_partner: data.options.cab_partner.key, loan_partner: data.options.loan_partner.key,
    };
    try {
      const result = await http.put<CareSummary>(`/api/me/requests/${requestId}/care-consent`, body);
      client.setQueryData(["request-care", requestId], result); setForm(result.consent); setSaved(true);
      client.invalidateQueries({ queryKey: ["saved"] }); client.invalidateQueries({ queryKey: ["listing"] });
    } catch (issue) { setError(issue); }
    finally { setBusy(false); }
  };
  return <details className="stack tight" onToggle={(event) => setOpen(event.currentTarget.open)}><summary className="link">Visit help, permissions and delivery status</summary>
    <div className="stack" style={{ padding: "12px 0" }}>
      <p className="small">Choose how your builder may send project information and arrange help. These choices apply only to this request.</p>
      {!form.contact_allowed && <p className="error-note">Contact sharing is off in <Link to="/privacy">Privacy and sign-in</Link>. You can withdraw permissions here.</p>}
      <Checkbox label="Email my docket, location and visit updates to my account inbox" checked={form.email}
        disabled={busy || !form.email && (!data.options.email_ready || !form.email_updates_enabled || !form.contact_allowed)}
        hint={!data.options.email_ready ? "Email delivery is not connected yet." : !form.email_updates_enabled ? "Enable request emails in Privacy and sign-in first." : undefined}
        onChange={(e) => update("email", e.target.checked)} />
      <Checkbox label="Send my docket, location and visit updates to my request phone by WhatsApp" checked={form.whatsapp}
        disabled={busy || !form.whatsapp && (!data.options.whatsapp_ready || !form.contact_allowed)}
        hint={!data.options.whatsapp_ready ? "WhatsApp delivery is not connected yet." : "You can withdraw this choice here at any time."}
        onChange={(e) => update("whatsapp", e.target.checked)} />
      <Checkbox label="Remind me 24 hours and 2 hours before a confirmed visit" checked={form.reminders} disabled={busy}
        hint="Only future reminder times are scheduled. Times use Asia/Kolkata."
        onChange={(e) => update("reminders", e.target.checked)} />
      {form.reminders && <Field label="Reminder channel"><Select value={form.reminder_channel} disabled={busy}
        options={[["email", "Email"], ["whatsapp", "WhatsApp"]]} onChange={(e) => update("reminder_channel", e.target.value as "email" | "whatsapp")} /></Field>}
      <Checkbox label={data.options.cab_partner.ready ? `Share my name, phone, account email and pickup address with ${data.options.cab_partner.name} for a visit cab` : "Cab partner is not connected yet"}
        checked={form.cab} disabled={busy || !form.cab && (!data.options.cab_partner.ready || !form.contact_allowed)} onChange={(e) => update("cab", e.target.checked)} />
      {form.cab && <Field label="My cab pickup address" hint="The builder must use this address. Pickup is 45 minutes before the confirmed visit slot.">
        <Input value={form.pickup} maxLength={300} disabled={busy} onChange={(e) => update("pickup", e.target.value)} /></Field>}
      <Checkbox label={data.options.loan_partner.ready ? `Share my name, phone and account email with ${data.options.loan_partner.name} for home-loan assistance` : "Loan partner is not connected yet"}
        checked={form.loan} disabled={busy || !form.loan && (!data.options.loan_partner.ready || !form.contact_allowed)} onChange={(e) => update("loan", e.target.checked)} />
      <p className="fine">A loan referral does not mean loan approval. Withdrawing permission stops pending actions. If a cab was already booked, cancellation must be confirmed by the partner.</p>
      <div className="bw-row"><Button size="sm" busy={busy} onClick={() => void save()}>Save permissions</Button>
        <Button size="sm" disabled={busy} onClick={() => void save(true)}>Withdraw all visit-help permissions</Button></div>
      {saved && <p role="status">Your permissions are saved.</p>}
      {error !== null && <ErrorNote error={error} />}
      {query.isError && <ErrorNote error={query.error} />}
      <CareHistory jobs={data.jobs} />
    </div>
  </details>;
}
