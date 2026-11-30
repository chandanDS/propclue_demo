import { CarePreferences } from "./CarePreferences";
// Site visits and enquiries: the form (app.request_panel) and the status card with its timeline
// (app.render_my_requests, with every builder action from EnquiryEvent).
import { useState } from "react";
import { Link } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../../../lib/auth";
import { http } from "../../../lib/http";
import { Badge, Button, Checkbox, Chip, ErrorNote, Field, Input, Modal, Select, Textarea, useToast } from "../../../ui/kit";
import { when, type BuyerRequest, type ListingDetail } from "./data";

const TOPICS = ["Price sheet", "Floor plans", "Payment plan", "Loan offers", "Possession date", "Unit availability"];

function phoneProblem(phone: string): string | null {
  let digits = phone.replace(/\D/g, "");
  if (digits.startsWith("91") && digits.length === 12) digits = digits.slice(2);
  return digits.length !== 10 || !"6789".includes(digits[0]) ? "Enter a 10 digit Indian mobile number, like 98765 43210." : null;
}

export function RequestModal({ listing, kind, onClose }: { listing: ListingDetail; kind: "visit" | "enquiry" | null; onClose: () => void }) {
  const { user } = useAuth();
  const client = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(user?.name ?? "");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState(user?.email ?? "");
  const [visitDate, setVisitDate] = useState(listing.earliest_visit);
  const [slot, setSlot] = useState(listing.slots[0] ?? "");
  const [visitors, setVisitors] = useState(2);
  const [topics, setTopics] = useState<string[]>([]);
  const [message, setMessage] = useState("");
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const builder = listing.builder ?? "the builder";
  const phoneError = phone ? phoneProblem(phone) : null;

  const send = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await http.post<{ message: string }>(`/api/listings/${listing.id}/requests`, {
        kind, name, phone, email, message, topics, visitors, consent,
        visit_date: kind === "visit" ? visitDate : null, visit_slot: kind === "visit" ? slot : "",
      });
      toast(r.message);
      client.invalidateQueries({ queryKey: ["listing", listing.id] });
      client.invalidateQueries({ queryKey: ["saved"] });
      client.invalidateQueries({ queryKey: ["notifications"] });
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  if (kind === null || (kind === "visit" ? !listing.take_visits : !listing.take_enquiries)) return null;

  return (
    <Modal open={kind !== null} title={kind === "visit" ? "Book a site visit" : "Ask the builder"} onClose={onClose}
      footer={<><Button tone="ghost" onClick={onClose}>Cancel</Button>
        <Button tone="primary" busy={busy} onClick={send}>{kind === "visit" ? "Request the visit" : "Send enquiry"}</Button></>}>
      <p className="muted">{listing.name}, by {builder}. They'll reply here and under the bell at the top.</p>
      <div className="b-form-grid">
        <Field label="Your name"><Input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} autoComplete="name" /></Field>
        <Field label="Mobile number" error={phoneError}>
          <Input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="98765 43210" inputMode="tel" maxLength={16} autoComplete="tel" />
        </Field>
        <div className="span-2"><Field label="Email"><Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={180} autoComplete="email" /></Field></div>
        {kind === "visit" ? (
          <>
            <Field label="Date"><Input type="date" value={visitDate} min={listing.earliest_visit} max={listing.latest_visit} onChange={(e) => setVisitDate(e.target.value)} /></Field>
            <Field label="Time"><Select value={slot} onChange={(e) => setSlot(e.target.value)} options={listing.slots} /></Field>
            <Field label="People coming"><Input type="number" min={1} max={10} value={visitors} onChange={(e) => setVisitors(Math.max(1, Math.min(10, Number(e.target.value) || 1)))} /></Field>
            <div className="span-2">
              <Field label="Anything the site team should know? (optional)">
                <Textarea value={message} onChange={(e) => setMessage(e.target.value)} maxLength={1000}
                  placeholder="For example: we'd like to see a 3 BHK show flat and the clubhouse." />
              </Field>
            </div>
          </>
        ) : (
          <>
            <div className="span-2 field">
              <span className="field-label">What would you like?</span>
              <div className="chips-row">
                {TOPICS.map((t) => <Chip key={t} on={topics.includes(t)} onClick={() => setTopics((x) => x.includes(t) ? x.filter((y) => y !== t) : [...x, t])}>{t}</Chip>)}
              </div>
            </div>
            <div className="span-2">
              <Field label="Your question">
                <Textarea value={message} onChange={(e) => setMessage(e.target.value)} maxLength={2000}
                  placeholder="For example: is a 3 BHK on a higher floor available?" />
              </Field>
            </div>
          </>
        )}
      </div>
      <Checkbox label={`Share my name, mobile number and email with ${builder} for this request.`} checked={consent}
        onChange={(e) => setConsent(e.target.checked)} />
      <p className="fine">After sending, open your request card to choose email, WhatsApp and partner permissions for visit help.</p>
      {error !== null && <ErrorNote error={error} />}
    </Modal>
  );
}

function statusTone(r: BuyerRequest): "good" | "neutral" | "info" | "warn" {
  if (r.status === "Booked") return "good";
  if (r.closed) return "neutral";
  if (r.status === "New" || r.status === "Requested") return "warn";
  return "info";
}

export function RequestCard({ r, showProject }: { r: BuyerRequest; showProject?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="b-request">
      <div className="b-request-head">
        <div>
          <b>{showProject ? <Link className="link" to={`/projects/${r.listing_id}`}>{r.project_name}</Link> : r.kind_label}</b>
          <small>{showProject ? `${r.kind_label} · ` : ""}{r.builder_name}{r.when ? ` · ${r.when}` : ""} · updated {r.updated_text}</small>
        </div>
        <Badge tone={statusTone(r)}>{r.status}</Badge>
      </div>
      {!r.closed && (
        <ol className="b-steps" aria-label="Progress">
          {r.steps.map((s) => <li key={s.status} className={s.done ? "done" : ""}><span>{s.status}</span></li>)}
        </ol>
      )}
      {r.care && <CarePreferences requestId={r.id} initial={r.care} />}
      <button type="button" className="link-button" style={{ justifySelf: "start", padding: 0 }} onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        {open ? "Hide the timeline" : `Show the timeline (${r.events.length})`}
      </button>
      {open && (
        <ol className="b-timeline">
          {r.events.map((e, i) => (
            <li key={i} className={e.actor}>
              <span>{e.note || e.status}</span>
              <small>{e.actor === "builder" ? r.builder_name : e.actor === "system" ? "PropClue service" : "You"} · {e.status} · {when(e.at, true)}</small>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
