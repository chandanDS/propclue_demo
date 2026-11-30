import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { http } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Badge, Button, Card, Empty, ErrorNote, Field, Select, Spinner, Textarea } from "../../ui/kit";
import { useAct } from "../builder/components/useAct";
import { claimLabels, type ProjectClaim } from "../builder/ProjectClaims";
import { when } from "../buyer/components/data";
import "../builder/builder.css";
import "./reviews.css";

interface StaffClaim extends ProjectClaim { builder: string; claimant: string; email: string; workspaces: { id: number; name: string; city: string }[] }

export default function ProjectClaims() {
  const [status, setStatus] = useState("pending");
  const [selected, setSelected] = useState<number | null>(null);
  const q = useQuery({ queryKey: ["project-claims", status], queryFn: () => http.get<{ items: StaffClaim[] }>(`/api/admin/project-claims?status=${status}`), refetchInterval: 30_000 });
  const current = q.data?.items.find((claim) => claim.id === selected) ?? q.data?.items[0];
  return <AppShell><PageTitle title="Project claims">Confirm which account manages each catalogue project. Project and company names alone never grant access.</PageTitle>
    <div className="review-toolbar"><Select aria-label="Claim status" value={status} onChange={(e) => { setStatus(e.target.value); setSelected(null); }}
      options={[["pending", "Awaiting confirmation"], ["approved", "Confirmed"], ["rejected", "Sent back"], ["revoked", "Access removed"], ["all", "All claims"]]} /></div>
    {q.isPending ? <Spinner label="Loading project claims" /> : q.isError ? <ErrorNote error={q.error} /> : !q.data.items.length ? <Empty title="No claims in this queue">Builder claims will appear here for staff confirmation.</Empty> :
      <div className="review-layout"><nav className="review-list" aria-label="Project claims">{q.data.items.map((claim) => <button type="button" key={claim.id} className={`review-pick ${claim.id === current?.id ? "selected" : ""}`}
        aria-current={claim.id === current?.id ? "true" : undefined} onClick={() => setSelected(claim.id)}><b>{claim.project_name}</b><span>{claim.claimant} · {claim.builder}</span>
        <Badge tone={claim.status === "approved" ? "good" : "warn"}>{claimLabels[claim.status]}</Badge></button>)}</nav>
        {current && <ClaimDetail key={`${current.id}-${current.version}`} claim={current} />}</div>}
  </AppShell>;
}

function ClaimDetail({ claim }: { claim: StaffClaim }) {
  const [note, setNote] = useState("");
  const [workspace, setWorkspace] = useState("");
  const { run, busy } = useAct([["project-claims"], ["builder"], ["listing-reviews"]]);
  const decide = (decision: string) => run(decision, () => http.post(`/api/admin/project-claims/${claim.id}/decision`,
    { decision, version: claim.version, note, workflow_project_id: workspace ? Number(workspace) : null }),
    decision === "approved" ? "Project confirmed for this account." : "Claim sent back with your note.");
  return <Card className="stack review-detail"><h2>{claim.project_name}</h2>
    <p className="muted">Catalogue project #{claim.catalogue_id} · {claim.city}</p>
    <dl className="b-rows"><div className="row"><dt>Claiming account</dt><dd>{claim.claimant} · {claim.email}</dd></div>
      <div className="row"><dt>Builder workspace</dt><dd>{claim.builder}</dd></div><div className="row"><dt>Catalogue builder label</dt><dd>{claim.catalogue_builder || "Not provided"}</dd></div></dl>
    <section><h3>Connection supplied by the builder</h3><p style={{ whiteSpace: "pre-wrap" }}>{claim.evidence}</p><small className="muted">Submitted {when(claim.submitted_at, true)}</small></section>
    {claim.note && <p className="review-public-note"><b>Previous decision: </b>{claim.note}</p>}
    {claim.status === "pending" && <>
      <p className="review-public-note">Confirm this account’s authority to manage the project. Once confirmed, only this account receives its catalogue enquiries. Ownership of a listing still requires the separate RERA review before publication.</p>
      <Field label="Existing project workspace (optional)" hint="Link only if the existing leads and inventory belong to this catalogue project. Without a link, older lead records stay hidden.">
        <Select value={workspace} onChange={(e) => setWorkspace(e.target.value)} options={[["", "No existing workspace to link"], ...claim.workspaces.map((p) => [String(p.id), `${p.name} · ${p.city} (#${p.id})`] as [string, string])]} /></Field>
    </>}
    {(claim.status === "pending" || claim.status === "approved") && <Field label={claim.status === "approved" ? "Reason for removing access" : "Note to the builder"} hint="A note is required to send back a claim or remove access.">
      <Textarea value={note} rows={4} maxLength={2000} onChange={(e) => setNote(e.target.value)} /></Field>}
    {claim.status === "pending" && <div className="bw-row"><Button tone="primary" busy={busy === "approved"} disabled={!!busy} onClick={() => decide("approved")}>Confirm project assignment</Button>
      <Button busy={busy === "rejected"} disabled={!note.trim() || !!busy} onClick={() => decide("rejected")}>Send back with note</Button></div>}
    {claim.status === "approved" && <div><Button tone="danger" disabled={!note.trim() || !!busy} busy={busy === "revoke"} onClick={() => run("revoke",
      () => http.post(`/api/admin/project-claims/${claim.id}/revoke`, { version: claim.version, note }), "Project access removed immediately.")}>Remove project access</Button></div>}
  </Card>;
}
