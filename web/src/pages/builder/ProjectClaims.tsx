import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { http, qs } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Badge, Button, Card, Empty, ErrorNote, Field, Input, Modal, Spinner, Textarea } from "../../ui/kit";
import { useAct } from "./components/useAct";
import "./builder.css";

export interface ProjectClaim {
  id: number; catalogue_id: number; project_name: string; catalogue_builder: string; city: string; evidence: string;
  status: string; note: string; version: number; submitted_at: string; reviewed_at: string | null;
}
interface CatalogueProject { id: number; name: string; builder: string; city: string; locality: string; ownership: string; claim_status: string | null }
export const claimLabels: Record<string, string> = { pending: "Awaiting confirmation", approved: "Confirmed", rejected: "Sent back", revoked: "Access removed" };

export default function ProjectClaims() {
  const [find, setFind] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<CatalogueProject | null>(null);
  const [evidence, setEvidence] = useState("");
  const mine = useQuery({ queryKey: ["builder", "project-claims"], queryFn: () => http.get<{ items: ProjectClaim[]; demo_mode: boolean }>("/api/builder/project-claims"), refetchInterval: 30_000 });
  const catalogue = useQuery({ queryKey: ["builder", "project-catalogue", find, offset],
    queryFn: () => http.get<{ items: CatalogueProject[]; total: number }>(`/api/builder/project-catalogue${qs({ q: find, offset })}`) });
  const { run, busy } = useAct([["builder", "project-claims"], ["builder", "project-catalogue"]]);
  const submit = async () => {
    if (!selected) return;
    if (await run("claim", () => http.post("/api/builder/project-claims", { catalogue_id: selected.id, evidence }), "Claim sent to PropClue staff. Access opens after confirmation.")) setSelected(null);
  };
  return <AppShell>
    <PageTitle title="Your projects">Claim projects from the catalogue. PropClue staff confirm your connection before you can manage their listings or see their enquiries and leads.</PageTitle>
    {mine.data?.demo_mode && <p className="bw-files-note">Demo mode is enabled. Sample projects and stand-ins may be shown separately from confirmed claims.</p>}
    <section className="stack"><h2>Your claims</h2>
      {mine.isPending ? <Spinner label="Loading your claims" /> : mine.isError ? <ErrorNote error={mine.error} /> : !mine.data.items.length ?
        <Empty title="No project claims yet">Find a project below and explain your connection to it. An unconfirmed claim gives no access to buyer details.</Empty> :
        <div className="grid-cards">{mine.data.items.map((claim) => <Card key={claim.id} className="stack tight">
          <div><Badge tone={claim.status === "approved" ? "good" : claim.status === "pending" ? "warn" : "bad"}>{claimLabels[claim.status]}</Badge></div>
          <h3>{claim.project_name}</h3><p className="muted small">{claim.city} · Catalogue project #{claim.catalogue_id}</p>
          <p>{claim.evidence}</p>{claim.note && <p className="bw-files-note"><b>Staff note: </b>{claim.note}</p>}
        </Card>)}</div>}
    </section>
    <section className="stack"><h2>Find a catalogue project</h2>
      <Input aria-label="Search catalogue projects" placeholder="Project, builder, city or locality" value={find} onChange={(e) => { setFind(e.target.value); setOffset(0); }} />
      {catalogue.isPending ? <Spinner label="Loading catalogue projects" /> : catalogue.isError ? <ErrorNote error={catalogue.error} /> : !catalogue.data.items.length ?
        <Empty title="No matching projects">Try another project name, city or locality.</Empty> : <>
          <div className="grid-cards">{catalogue.data.items.map((project) => <Card key={project.id} className="stack tight">
            <h3>{project.name}</h3><p className="muted small">{project.builder} · {project.locality} · {project.city}</p>
            {project.ownership === "yours" ? <Badge tone="good">Confirmed for your account</Badge> : project.ownership === "assigned" ? <p className="muted small">Assigned to another account. Contact staff if this needs correcting.</p> : project.claim_status === "pending" ? <Badge tone="warn">Awaiting confirmation</Badge> :
              <Button onClick={() => { setSelected(project); setEvidence(""); }}>{project.claim_status ? "Submit a new claim" : "Claim this project"}</Button>}
          </Card>)}</div>
          <div className="bw-row"><Button disabled={!offset} onClick={() => setOffset((n) => Math.max(0, n - 50))}>Previous</Button>
            <span className="muted small">{offset + 1}–{offset + catalogue.data.items.length} of {catalogue.data.total}</span>
            <Button disabled={offset + 50 >= catalogue.data.total} onClick={() => setOffset((n) => n + 50)}>Next</Button></div>
        </>}
    </section>
    {selected && <Modal open title={`Claim ${selected.name}`} onClose={() => setSelected(null)} footer={<>
      <Button onClick={() => setSelected(null)}>Cancel</Button><Button tone="primary" busy={busy === "claim"} disabled={!evidence.trim()} onClick={submit}>Send claim for confirmation</Button>
    </>}><div className="stack"><p>Staff will check your connection to this project. Your account gets no buyer information while the claim is pending.</p>
      <Field label="Your connection to this project" hint="Describe your company’s role and how staff can verify it. Include a business contact or reference if helpful.">
        <Textarea rows={5} value={evidence} maxLength={2000} onChange={(e) => setEvidence(e.target.value)} /></Field></div></Modal>}
  </AppShell>;
}
