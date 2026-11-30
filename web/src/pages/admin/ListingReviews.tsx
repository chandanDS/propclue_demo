import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { http } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Badge, Button, Card, Checkbox, Empty, ErrorNote, Field, Input, Select, Spinner, Textarea } from "../../ui/kit";
import { useAct } from "../builder/components/useAct";
import type { ListingData } from "../builder/components/ListingEditor";
import { when } from "../buyer/components/data";
import "../builder/builder.css";
import "./reviews.css";

interface Review {
  id: number; listing_id: number; name: string; builder: string; status: string; data: ListingData;
  documents: Record<string, { name: string; url: string }>; submitted_at: string; reviewed_at: string | null;
  reviewed_by: string | null; note: string; approved_data: ListingData | null; live: boolean;
}
const statuses: Record<string, string> = { pending: "Awaiting review", approved: "Approved", sent_back: "Sent back", superseded: "Replaced by builder" };
const display = (value: unknown): string => value == null || value === "" ? "Not provided" : typeof value === "object" ? JSON.stringify(value, null, 2) : String(value);

export default function ListingReviews() {
  const [status, setStatus] = useState("pending");
  const [find, setFind] = useState("");
  const [selected, setSelected] = useState<number | null>(null);
  const q = useQuery({ queryKey: ["listing-reviews", status], queryFn: () => http.get<{ items: Review[] }>(`/api/admin/listing-reviews?status=${status}`), refetchInterval: 30_000 });
  const rows = q.data?.items.filter((r) => `${r.name} ${r.builder} ${r.data.rera}`.toLowerCase().includes(find.toLowerCase())) ?? [];
  const current = rows.find((r) => r.id === selected) ?? rows[0];
  return <AppShell>
    <PageTitle title="Listing reviews">Check the RERA number and supporting documents before publishing a new listing or an edit.</PageTitle>
    <div className="review-toolbar">
      <Input aria-label="Search reviews" placeholder="Search project, builder or RERA number" value={find} onChange={(e) => setFind(e.target.value)} />
      <Select aria-label="Review status" value={status} onChange={(e) => { setStatus(e.target.value); setSelected(null); }}
        options={[["pending", "Awaiting review"], ["sent_back", "Sent back"], ["approved", "Approved"], ["all", "All submissions"]]} />
    </div>
    {q.isPending ? <Spinner label="Loading review queue" /> : q.isError ? <ErrorNote error={q.error} /> : !rows.length ?
      <Empty title={status === "pending" ? "No listings waiting for review" : "No matching submissions"}>Builder submissions will appear here with their RERA details and documents.</Empty> :
      <div className="review-layout">
        <nav className="review-list" aria-label="Listing submissions">{rows.map((r) => <button key={r.id} type="button" className={`review-pick ${r.id === current?.id ? "selected" : ""}`}
          aria-current={r.id === current?.id ? "true" : undefined} onClick={() => setSelected(r.id)}>
          <b>{r.name}</b><span>{r.builder}</span><small>Submitted {when(r.submitted_at, true)}</small>
          <Badge tone={r.status === "approved" ? "good" : r.status === "sent_back" ? "bad" : "warn"}>{statuses[r.status]}</Badge>
        </button>)}</nav>
        {current && <ReviewDetail key={`${current.id}-${current.status}`} item={current} />}
      </div>}
  </AppShell>;
}

function ReviewDetail({ item }: { item: Review }) {
  const [rera, setRera] = useState(false);
  const [documents, setDocuments] = useState(false);
  const [note, setNote] = useState("");
  const { run, busy } = useAct([["listing-reviews"], ["builder", "listings"], ["catalogue"], ["listing"]]);
  const changed = Object.keys(item.data).filter((key) => !["documents", "photos", "floor_plans", "model_3d", "brochure", "show_price", "take_visits", "take_enquiries"].includes(key)
    && (!item.approved_data || JSON.stringify(item.data[key]) !== JSON.stringify(item.approved_data[key])));
  const decide = (decision: string) => run(decision, () => http.post(`/api/admin/listing-reviews/${item.id}/decision`,
    { decision, note, rera_checked: rera, documents_checked: documents }), decision === "approved" ? "Listing approved and published." : "Sent back to the builder with your note.");
  return <Card className="stack review-detail">
    <div className="bw-section-head"><div><h2>{item.name}</h2><p className="muted">{item.builder} · Submission #{item.id}</p></div>
      <Badge tone={item.status === "approved" ? "good" : "warn"}>{statuses[item.status]}</Badge></div>
    <p className="review-public-note">{item.live ? "Buyers keep seeing the existing live version until this submission is approved." : "This listing is hidden from buyers until staff approve it."} Buyer price and request controls take effect when the builder saves them and are separate from this content review.</p>
    <div className="bw-grid2"><div><small className="muted">RERA number</small><p><strong>{item.data.rera || "Not provided"}</strong></p></div>
      <div><small className="muted">Project location</small><p>{item.data.address} · {item.data.locality}</p></div></div>
    <section className="stack tight"><h3>Supporting documents</h3>
      {Object.entries(item.documents).map(([kind, doc]) => <a key={kind} className="review-document" href={doc.url} target="_blank" rel="noreferrer">
        <b>{kind}</b><span>{doc.name} ↗</span>
      </a>)}
      {!Object.keys(item.documents).length && <p className="error-note">No stored documents were supplied.</p>}
    </section>
    {["photos", "floor_plans", "brochure", "model_3d"].map((kind) => {
      const urls = (item.data[kind] as string[] | undefined) ?? [];
      return urls.length > 0 && <section className="stack tight" key={kind}><h3>{kind.replaceAll("_", " ")}</h3>
        {urls.map((url, i) => <a key={url} className="review-document" href={url} target="_blank" rel="noreferrer">File {i + 1} &#8599;</a>)}
      </section>;
    })}
    <section className="stack tight"><h3>{item.approved_data ? "Changes from the last approved version" : "Submitted listing details"}</h3>
      {!changed.length ? <p className="muted">No detail changes. Check the submitted documents.</p> : <div className="table-wrap"><table className="table review-changes"><thead><tr><th>Detail</th>{item.approved_data && <th>Last approved</th>}<th>Submitted</th></tr></thead>
        <tbody>{changed.map((key) => <tr key={key}><th>{key.replaceAll("_", " ")}</th>{item.approved_data && <td><pre>{display(item.approved_data[key])}</pre></td>}<td><pre>{display(item.data[key])}</pre></td></tr>)}</tbody></table></div>}
    </section>
    {item.status === "pending" ? <section className="stack">
      <h3>Review decision</h3>
      <Checkbox label="I checked the RERA number against the registration record" checked={rera} onChange={(e) => setRera(e.target.checked)} />
      <Checkbox label="I checked the supporting documents for this project" checked={documents} onChange={(e) => setDocuments(e.target.checked)} />
      <Field label="Note to the builder" hint="Required when sending back. Explain exactly what needs to change."><Textarea rows={3} value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} /></Field>
      <div className="bw-row"><Button tone="primary" disabled={!rera || !documents || !!busy} busy={busy === "approved"} onClick={() => decide("approved")}>Approve and publish</Button>
        <Button disabled={!note.trim() || !!busy} busy={busy === "sent_back"} onClick={() => decide("sent_back")}>Send back with note</Button></div>
    </section> : <div className="review-public-note"><b>{statuses[item.status]}</b>{item.reviewed_by && <> by {item.reviewed_by}</>}{item.reviewed_at && <> · {when(item.reviewed_at, true)}</>}{item.note && <p>{item.note}</p>}</div>}
  </Card>;
}
