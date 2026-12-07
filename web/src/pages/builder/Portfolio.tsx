// Portfolio: headline figures for the builder's projects, then the listings buyers see.
// Ported from app.py show_portfolio_page / show_builder_portfolio and portfolio_editor.py.
import { useState } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { http, qs } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Badge, Button, Card, Empty, ErrorNote, Select, Spinner } from "../../ui/kit";
import { Bars, Kpi, KpiRow, Meter, SourceNote, plural } from "./components/bits";
import { ListingEditor, type Listing, type ListingOptions } from "./components/ListingEditor";
import { useAct } from "./components/useAct";
import "./builder.css";

interface Summary {
  builder: { id: number; name: string }; cities: string[]; city: string;
  projects: { id: number; name: string; locality: string }[]; selected: number | null;
  sample: {
    bookings_30: number; bookings_prev_30: number; weeks: number[]; windows: Record<string, number>;
    completion: { name: string; pct: number }[]; units_available: number; stages: Record<string, number>;
    engaged_leads: number; followups_due: number;
  };
  requests: { waiting: number; upcoming: number; won: number };
  campaigns: { live: number; simulated_enquiries: number };
  counts: { projects: number; leads: number };
}
interface Listings { items: Listing[]; stand_in_note: string | null; blank: Listing["data"]; options: ListingOptions; demo_mode?: boolean }

function trend(now: number, before: number): string {
  if (!now && !before) return "No change on the 30 days before";
  if (!before) return "New this month";
  if (before < 10) return now > before ? `Up from ${before} the 30 days before` : now < before ? `Down from ${before} the 30 days before` : "Same as the 30 days before";
  const change = (now - before) / before;
  return `${change > 0 ? "Up" : "Down"} ${Math.abs(Math.round(change * 100))}% on the 30 days before`;
}

export default function Portfolio() {
  const [city, setCity] = useState("");
  const [project, setProject] = useState<number | "">("");
  const summary = useQuery({ queryKey: ["builder", "portfolio", city, project],
    queryFn: () => http.get<Summary>(`/api/builder/portfolio${qs({ city, project_id: project })}`) });
  const listings = useQuery({ queryKey: ["builder", "listings"], queryFn: () => http.get<Listings>("/api/builder/listings"),
    refetchInterval: 30_000 });
  const [editing, setEditing] = useState<Listing | "new" | null>(null);
  const { run, busy } = useAct([["builder", "listings"]]);
  const s = summary.data;
  const approved = listings.data?.items.filter((item) => item.review.has_approved_version) ?? [];
  const demoProjects = listings.data?.items.filter((item) => listings.data.demo_mode && item.review.legacy_catalogue) ?? [];
  const submissions = listings.data?.items.filter((item) => !item.review.has_approved_version && !demoProjects.includes(item)) ?? [];

  return (
    <AppShell>
      <PageTitle title="Portfolio" actions={s && (
        <div className="bw-row">
          {s.cities.length > 1 && <Select aria-label="Market" value={s.city} options={s.cities}
            onChange={(e) => { setCity(e.target.value); setProject(""); }} />}
          {s.projects.length > 1 && <Select aria-label="Project" value={String(project)}
            options={[["", "All projects"], ...s.projects.map((p) => [String(p.id), `${p.name} · ${p.locality}`] as [string, string])]}
            onChange={(e) => setProject(e.target.value ? Number(e.target.value) : "")} />}
        </div>
      )}>
        {s ? `${s.builder.name} · ${plural(approved.length, "approved project")}${demoProjects.length ? ` · ${plural(demoProjects.length, "catalogue demo project")}` : ""}.` : "Your projects, follow-ups and buyer interest in one place."}
      </PageTitle>

      {summary.isPending ? <Spinner label="Loading your portfolio" /> : summary.isError ? <ErrorNote error={summary.error} /> : !s!.projects.length ? (
        !approved.length && !demoProjects.length ? <Empty title="No approved projects yet">Add a project below and submit it for admin review. Approved projects appear in your portfolio; drafts and pending submissions stay separate.</Empty> : null
      ) : (
        <>
          <div className="bw-tiles">
            <Card className="bw-tile span-2">
              <div className="bw-tile-head"><span>Bookings, last 30 days</span><Badge tone="gen">Sample</Badge></div>
              <b className="bw-big">{s!.sample.bookings_30}</b>
              <small className="muted">{trend(s!.sample.bookings_30, s!.sample.bookings_prev_30)}</small>
              <Bars values={s!.sample.weeks} label="Bookings per week for the last 13 weeks, sample figures" />
              <div className="bw-windows">{Object.entries(s!.sample.windows).map(([k, v]) => <span key={k}><em>{k}</em>{v}</span>)}</div>
            </Card>
            <Card className="bw-tile">
              <div className="bw-tile-head"><span>Construction progress</span><Badge tone="gen">Sample</Badge></div>
              <div className="stack tight">
                {s!.sample.completion.slice(0, 4).map((c) => <div key={c.name}><small>{c.name}</small><Meter pct={c.pct} /></div>)}
              </div>
            </Card>
            <Card className="bw-tile">
              <div className="bw-tile-head"><span>Buyer requests</span><Link to="/builder" className="link">Enquiries</Link></div>
              <b className="bw-big">{s!.requests.waiting}</b>
              <small className="muted">waiting for a reply</small>
              <div className="bw-pills"><span>{plural(s!.requests.upcoming, "visit")} coming up</span><span>{s!.requests.won} won</span></div>
            </Card>
          </div>
          <KpiRow>
            <Kpi label="Engaged leads, 30 days" value={s!.sample.engaged_leads} tag="Sample" />
            <Kpi label="Follow-ups due" value={s!.sample.followups_due} tag="Sample" tone={s!.sample.followups_due ? "bad" : undefined}
              note={s!.sample.followups_due ? <Link className="link" to="/builder/leads">Open leads</Link> : "All caught up"} />
            <Kpi label="Units available" value={s!.sample.units_available.toLocaleString("en-IN")} tag="Sample"
              note={Object.entries(s!.sample.stages).map(([k, v]) => `${k} ${v}`).join(" · ")} />
            <Kpi label="Live campaigns" value={s!.campaigns.live}
              note={<>{s!.campaigns.simulated_enquiries.toLocaleString("en-IN")} simulated enquiries so far</>} />
          </KpiRow>
          <SourceNote kind="Sample">Bookings, units, leads and construction progress are sample figures for this demo. Buyer requests and campaigns come from your Enquiries and Campaigns pages, and campaign results are simulated.</SourceNote>

        </>
      )}
          <section className="stack">
            <div className="bw-section-head">
              <div>
                <h2>Projects and submissions</h2>
                <Link className="link" to="/builder/projects">Claim catalogue projects and check your assignments →</Link>
                <p className="muted">Submit new listings and edits for PropClue review. Buyers see the last approved version until your changes are approved.</p>
              </div>
              <Button tone="primary" onClick={() => setEditing("new")} disabled={!listings.data}>Add a project</Button>
            </div>
            {listings.isPending ? <Spinner label="Loading listings" /> : listings.isError ? <ErrorNote error={listings.error} /> : (
              <>
                <p className="muted small">
                  {listings.data.items.filter((i) => i.review.live).length} of {listings.data.items.length} projects are live for buyers.
                  {listings.data.stand_in_note && ` ${listings.data.stand_in_note}`}
                </p>
                {[...(demoProjects.length ? [{ title: "Catalogue demo projects", items: demoProjects, empty: "" }] : []),
                  { title: "Approved portfolio", items: approved, empty: "Projects appear here after PropClue admin approves them." },
                  { title: "Drafts and submissions", items: submissions, empty: "No drafts or projects awaiting their first approval." }].map((group) => (
                  <section className="stack" key={group.title}><h3>{group.title}</h3>
                  {!group.items.length ? <p className="muted">{group.empty}</p> : <div className="grid-cards">
                    {group.items.map((item) => (
                      <Card key={item.id} className="bw-listing">
                        <div className="bw-cover" style={item.cover ? { backgroundImage: `url("${item.cover}")` } : undefined}>
                          <Badge tone={item.review.live ? "good" : "neutral"}>{item.review.live ? "Live version available" : "Hidden from buyers"}</Badge>
                          <em>{item.photo_count} photos{item.representative ? " · representative" : ""}</em>
                        </div>
                        <div className="bw-listing-body">
                          <b>{item.name}</b>
                          <div><Badge tone={item.review.status === "approved" ? "good" : ["sent_back", "rejected"].includes(item.review.status) ? "bad" : "warn"}>
                            {({ pending: "Awaiting review", approved: "Approved", rejected: "Rejected", sent_back: "Sent back", superseded: "Draft changes", draft: "Draft" } as Record<string, string>)[item.review.status] ?? "Draft"}
                          </Badge></div>
                          {item.review.note && <p className="bw-files-note"><b>Staff note: </b>{item.review.note}</p>}
                          {item.review.live && item.review.status !== "approved" && <small className="muted">Your edits are not live. Buyers still see the previous version.</small>}
                          {item.review.legacy_catalogue && <small className="muted">The existing catalogue version is live. Submit your changes with a RERA certificate for staff review.</small>}
                          <small className="muted">{item.data.locality || "Area not set"} · {item.data.stage} · {plural(item.data.units?.length ?? 0, "unit type")}</small>
                          <Meter pct={item.score} />
                          {!!item.missing.length && <small className="bw-missing">To add: {item.missing.slice(0, 3).join(", ").toLowerCase()}{item.missing.length > 3 ? " and more" : ""}</small>}
                          <div className="bw-pills">
                            {item.activity.requests ? <span className="warn">{item.activity.requests} waiting for a reply</span> : null}
                            {item.activity.visits ? <span>{plural(item.activity.visits, "visit")} booked</span> : null}
                            {item.activity.campaign ? <span className="gen">{item.activity.campaign} simulated campaign enquiries</span> : null}
                            {!item.activity.requests && !item.activity.visits && !item.activity.campaign && <span className="quiet">No buyer activity yet</span>}
                          </div>
                          <div className="bw-listing-foot">
                            {item.review.live && <Button size="sm" disabled={!!busy} onClick={() => run(`live-${item.id}`,
                              () => http.patch(`/api/builder/listings/${item.id}/live`, { live: false }), `${item.name} is hidden from buyers.`)}>Hide listing</Button>}
                            {item.review.status !== "pending" && <Button size="sm" disabled={!!busy} onClick={() => run(`submit-${item.id}`,
                              () => http.post(`/api/builder/listings/${item.id}/submit`), "Submitted for PropClue review.")}>Submit for review</Button>}
                            <Button size="sm" onClick={() => setEditing(item)}>Edit details</Button>
                          </div>
                        </div>
                      </Card>
                    ))}
                  </div>}</section>
                ))}
              </>
            )}
          </section>
      {editing && listings.data && (
        <ListingEditor item={editing === "new" ? null : editing} blank={listings.data.blank} options={listings.data.options}
          onClose={() => setEditing(null)} />
      )}
    </AppShell>
  );
}
