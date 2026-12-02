import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { http, qs } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Button, Card, ErrorNote, Field, Input, Modal, Select, Spinner, Textarea } from "../../ui/kit";
import { when } from "../builder/components/bits";
import "../builder/builder.css";

type GrantRole = "buyer" | "builder" | "admin";
interface Account { id: number; name: string; email: string; role: string; builder: { id: number; name: string } | null }
interface AccountsData { items: Account[]; total: number; page: number; page_size: number }
interface Change { id: number; actor_id: number; actor_name: string; target_user_id: number; target_name: string;
  from_role: string; to_role: string; reason: string; at: string }
const names: Record<string, string> = { buyer: "Buyer", builder: "Builder", admin: "Admin", channel_partner: "Channel partner" };

export default function Accounts() {
  const [draft, setDraft] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Account | null>(null);
  const accounts = useQuery({ queryKey: ["admin", "accounts", search, page],
    queryFn: () => http.get<AccountsData>(`/api/admin/accounts${qs({ q: search, page })}`) });
  const history = useQuery({ queryKey: ["admin", "role-changes"],
    queryFn: () => http.get<{ items: Change[] }>("/api/admin/role-changes") });
  const data = accounts.data;
  return <AppShell>
    <PageTitle title="Account roles">New accounts are buyers. Only an existing admin can grant builder or admin access.</PageTitle>
    <Card className="stack">
      <form className="row wrap" onSubmit={event => { event.preventDefault(); setSearch(draft.trim()); setPage(1); }}>
        <Input aria-label="Find an account" placeholder="Name or email" value={draft} onChange={event => setDraft(event.target.value)} maxLength={180} />
        <Button type="submit">Search accounts</Button>
      </form>
      {accounts.isPending ? <Spinner label="Loading registered accounts" /> : accounts.isError ? <ErrorNote error={accounts.error} /> : data && <>
        <div className="table-wrap"><table className="table"><thead><tr><th>Account</th><th>Email</th><th>Current role</th><th>Workspace</th><th>Action</th></tr></thead>
          <tbody>{data.items.map(account => <tr key={account.id}><th>{account.name}</th><td>{account.email}</td>
            <td>{names[account.role] ?? account.role}</td><td>{account.builder?.name ?? "None"}</td>
            <td><Button size="sm" onClick={() => setSelected(account)} aria-label={`Change role for ${account.name}`}>Change role</Button></td></tr>)}</tbody>
        </table></div>
        {!data.items.length && <p>No registered accounts match this search.</p>}
        <div className="row between wrap"><span className="muted small">{data.total} registered accounts · Page {data.page}</span>
          <div className="row"><Button size="sm" disabled={page <= 1} onClick={() => setPage(p => p - 1)}>Previous</Button>
            <Button size="sm" disabled={page * data.page_size >= data.total} onClick={() => setPage(p => p + 1)}>Next</Button></div>
        </div>
      </>}
    </Card>
    <Card className="stack">
      <h2 className="card-title">Role change history</h2>
      {history.isPending ? <Spinner label="Loading role history" /> : history.isError ? <ErrorNote error={history.error} /> :
        <div className="table-wrap"><table className="table"><thead><tr><th>Account</th><th>Change</th><th>Changed by</th><th>Reason</th><th>When</th></tr></thead>
          <tbody>{history.data?.items.map(change => <tr key={change.id}>
            <td>{change.target_name} (#{change.target_user_id})</td><td>{names[change.from_role] ?? change.from_role} → {names[change.to_role] ?? change.to_role}</td>
            <td>{change.actor_name} (#{change.actor_id})</td><td>{change.reason}</td><td>{when(change.at)}</td>
          </tr>)}</tbody></table>
          {!history.data?.items.length && <p>No role changes recorded yet.</p>}
        </div>}
    </Card>
    {selected && <RoleDialog account={selected} onClose={() => setSelected(null)} />}
  </AppShell>;
}

function RoleDialog({ account, onClose }: { account: Account; onClose: () => void }) {
  const [role, setRole] = useState<GrantRole | "">("");
  const [company, setCompany] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const client = useQueryClient();
  const navigate = useNavigate();
  const needsCompany = role === "builder" && !account.builder;
  const save = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError(null);
    try {
      const result = await http.put<{ reauthenticate: boolean }>(`/api/admin/accounts/${account.id}/role`, {
        role, expected_role: account.role, reason: reason.trim(), builder_company: needsCompany ? company.trim() : ""
      });
      if (result.reauthenticate) {
        window.dispatchEvent(new Event("propclue:session-ended")); navigate("/signin", { replace: true }); return;
      }
      await client.invalidateQueries({ queryKey: ["admin"] });
      onClose();
    } catch (failure) { setError(failure); setBusy(false); }
  };
  return <Modal open title={`Change role for ${account.name}`} onClose={onClose}>
    <form className="form" onSubmit={save}>
      <p>{account.email} · Current role: {names[account.role] ?? account.role}</p>
      <p>The account will be signed out on every device and must sign in again. Builder access never skips listing review.</p>
      {error ? <><ErrorNote error={error} /><Button tone="ghost" onClick={() => { void client.invalidateQueries({ queryKey: ["admin", "accounts"] }); onClose(); }}>Reload accounts</Button></> : null}
      <Field label="New role"><Select aria-label="New role" required value={role} onChange={event => setRole(event.target.value as GrantRole)}
        options={[["", "Choose a role"], ...(["buyer", "builder", "admin"] as const).filter(value => value !== account.role).map(value => [value, names[value]] as [string, string])]} /></Field>
      {needsCompany && <Field label="Builder company" hint="Creates a private workspace. The builder must claim catalogue projects for staff approval.">
        <Input aria-label="Builder company" value={company} onChange={event => setCompany(event.target.value)} required maxLength={100} /></Field>}
      <Field label="Reason"><Textarea aria-label="Reason" value={reason} onChange={event => setReason(event.target.value)} required maxLength={500} /></Field>
      <div className="row"><Button tone="primary" type="submit" busy={busy} disabled={!role || !reason.trim() || (needsCompany && !company.trim())}>Save role change</Button>
        <Button tone="ghost" onClick={onClose}>Cancel</Button></div>
    </form>
  </Modal>;
}
