// Social campaigns for the builder's projects. Ported from campaign_studio.py. A simulation:
// nothing is posted, no money is spent, and every result figure is labelled as simulated.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { http } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Badge, Button, Card, Chip, Empty, ErrorNote, Field, Input, Modal, Select, Spinner, Textarea } from "../../ui/kit";
import { Bars, Kpi, KpiRow, SourceNote, plural } from "./components/bits";
import { useAct } from "./components/useAct";
import "./builder.css";

type Platforms = Record<string, { colour: string; format: string; limit: number }>;
interface Totals { "People reached": number; Clicks: number; Enquiries: number; "Spent (₹)": number }
interface CampaignItem {
  id: number; project_name: string; listing_id: number; goal: string; tone: string; platforms: string[];
  budget_per_day: number; days: number; status: string; sample: boolean; progress: number; day: number; clock: string;
  totals: Totals; spark: number[];
}
interface CampaignDetail extends CampaignItem {
  numbers: (Record<string, number | string | null>)[]; posts: Record<string, string>; photos: Record<string, string>;
  stages: string[]; cta: string;
}
interface Board {
  items: CampaignItem[]; columns: string[];
  kpis: { live: number; reach: number; enquiries: number; last_minute: number; spent: number; cost_per_enquiry: number | null };
  feed: { platform: string; project_name: string; day: number; campaign_id: number }[];
  projects: { id: number; name: string; locality: string }[]; stand_in_note: string | null;
  options: { platforms: Platforms; goals: Record<string, string>; tones: string[] };
}

const KEY = ["builder", "campaigns"];
const inr = (v: number) => (v >= 1e5 ? `₹${(v / 1e5).toFixed(1)} L` : `₹${Math.round(v).toLocaleString("en-IN")}`);

export default function Campaigns() {
  const q = useQuery({ queryKey: KEY, queryFn: () => http.get<Board>("/api/builder/campaigns"),
    refetchInterval: (query) => (query.state.data?.kpis.live ? 5000 : false) });
  const [setup, setSetup] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const { run, busy } = useAct([KEY]);
  const act = (c: CampaignItem, action: string, done: string) =>
    run(`${action}-${c.id}`, () => http.post(`/api/builder/campaigns/${c.id}/${action}`), done);
  const d = q.data;

  return (
    <AppShell>
      <PageTitle title="Campaigns" actions={<Button tone="primary" onClick={() => setSetup(true)} disabled={!d?.projects.length}>New campaign</Button>}>
        Plan social media campaigns for your projects and watch the enquiries come in. This is a simulation: nothing is posted and no money is spent.
      </PageTitle>
      {q.isPending ? <Spinner /> : q.isError ? <ErrorNote error={q.error} /> : (
        <>
          <KpiRow>
            <Kpi label="Live now" value={d!.kpis.live} note={d!.kpis.live ? "Updating every few seconds" : "Launch one to see it move"} tone={d!.kpis.live ? "accent" : undefined} />
            <Kpi label="People reached" value={d!.kpis.reach.toLocaleString("en-IN")} tag="Simulated" />
            <Kpi label="Enquiries" value={d!.kpis.enquiries.toLocaleString("en-IN")} tag="Simulated"
              note={d!.kpis.last_minute ? `${d!.kpis.last_minute} in the last minute` : undefined} />
            <Kpi label="Spent so far" value={inr(d!.kpis.spent)} tag="Simulated" />
            <Kpi label="Cost per enquiry" value={d!.kpis.cost_per_enquiry ? inr(d!.kpis.cost_per_enquiry) : "None yet"} tag="Simulated" />
          </KpiRow>
          <div className="bw-split">
            <div className="bw-board" style={{ gridTemplateColumns: `repeat(${d!.columns.length}, minmax(200px, 1fr))` }}>
              {d!.columns.map((col) => {
                const items = d!.items.filter((c) => c.status === col);
                return (
                  <section key={col} className={`bw-col camp-${col.toLowerCase()}`} aria-label={col}>
                    <header className="bw-col-head"><span>{col}</span><b>{items.length}</b></header>
                    {!items.length && <div className="bw-col-empty">{col === "Draft" ? "Use New campaign to start one" : "Nothing here"}</div>}
                    {items.map((c) => (
                      <article key={c.id} className="bw-card camp-card">
                        <div className="camp-plats">
                          {c.platforms.map((p) => <b key={p} style={{ background: d!.options.platforms[p]?.colour }} title={p}>{p[0]}</b>)}
                          {c.sample && <Badge tone="gen">Sample</Badge>}
                        </div>
                        <b className="camp-name">{c.project_name}</b>
                        <small className="muted">{c.goal} · ₹{c.budget_per_day.toLocaleString("en-IN")} a day · {c.status === "Draft" ? `${c.days} days planned` : `Day ${c.day} of ${c.days}`}</small>
                        <div className="camp-bar"><i style={{ width: `${c.progress * 100}%` }} /></div>
                        {c.status !== "Draft" ? (
                          <>
                            <div className="camp-stats">
                              <div><b>{c.totals["People reached"].toLocaleString("en-IN")}</b><small>Reached</small></div>
                              <div><b>{c.totals.Clicks.toLocaleString("en-IN")}</b><small>Clicks</small></div>
                              <div><b>{c.totals.Enquiries.toLocaleString("en-IN")}</b><small>Enquiries</small></div>
                            </div>
                            <Bars values={c.spark} label="Simulated enquiries over the run so far" />
                          </>
                        ) : <small className="muted">Not launched yet.</small>}
                        <div className="enq-actions">
                          {c.status === "Draft" && <Button size="sm" tone="primary" busy={busy === `launch-${c.id}`} onClick={() => act(c, "launch", "Campaign launched. It's a simulation, so nothing is posted.")}>Launch</Button>}
                          {c.status === "Live" && <Button size="sm" busy={busy === `pause-${c.id}`} onClick={() => act(c, "pause", "Campaign paused.")}>Pause</Button>}
                          {c.status === "Paused" && <Button size="sm" tone="primary" busy={busy === `resume-${c.id}`} onClick={() => act(c, "resume", "Campaign resumed.")}>Resume</Button>}
                          {(c.status === "Live" || c.status === "Paused") && <Button size="sm" tone="ghost" busy={busy === `end-${c.id}`} onClick={() => act(c, "end", "Campaign ended.")}>End</Button>}
                          <Button size="sm" tone="ghost" onClick={() => setOpen(c.id)}>Details</Button>
                        </div>
                      </article>
                    ))}
                  </section>
                );
              })}
            </div>
            <Card className="camp-feed">
              <h3>Live activity <Badge tone="gen">Simulated</Badge></h3>
              {d!.feed.length ? d!.feed.map((e, i) => (
                <div key={i} className="camp-ev">
                  <b style={{ background: d!.options.platforms[e.platform]?.colour }}>{e.platform[0]}</b>
                  <div>New enquiry via {e.platform}<small>{e.project_name} · day {e.day}</small></div>
                </div>
              )) : <p className="muted small">Enquiries show up here as campaigns run.</p>}
            </Card>
          </div>
          <SourceNote kind="Simulated">One campaign day passes every minute on the demo clock (every hour for sample campaigns). Reach, clicks, enquiries and spend come from a simple model. Nothing is posted and no money is spent.</SourceNote>
          {setup && <Setup board={d!} onClose={() => setSetup(false)} />}
          {open !== null && <Details id={open} platforms={d!.options.platforms} onClose={() => setOpen(null)} />}
        </>
      )}
    </AppShell>
  );
}

interface Draft { posts: Record<string, string>; photos: { thumb: string; label: string }[]; representative: boolean; headline: string; handle: string; cta: string }

function Setup({ board, onClose }: { board: Board; onClose: () => void }) {
  const [listing, setListing] = useState(board.projects[0]?.id ?? 0);
  const [goal, setGoal] = useState("Site visits");
  const [platforms, setPlatforms] = useState<string[]>(["Instagram", "Facebook", "WhatsApp channel"]);
  const [tone, setTone] = useState(board.options.tones[0]);
  const [budget, setBudget] = useState(5000);
  const [days, setDays] = useState(14);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [pick, setPick] = useState<Record<string, number>>({});
  const { run, busy } = useAct([KEY, ["builder", "portfolio"]]);
  const setupBody = { listing_id: listing, platforms, goal, tone };
  const create = async () => {
    const r = await run("draft", () => http.post<Draft>("/api/builder/campaigns/draft", setupBody));
    if (r) { setDraft(r); setPick(Object.fromEntries(platforms.map((p, i) => [p, r.photos.length ? i % r.photos.length : 0]))); }
  };
  const save = async (launch: boolean) => {
    if (!draft) return;
    const photos = Object.fromEntries(platforms.map((p) => [p, draft.photos[pick[p] ?? 0]?.thumb ?? ""]));
    const ok = await run(launch ? "launch" : "save", () => http.post("/api/builder/campaigns",
      { ...setupBody, budget_per_day: budget, days, posts: draft.posts, photos, launch }),
      launch ? "Campaign launched. It's a simulation, so nothing is posted." : "Saved as a draft.");
    if (ok) onClose();
  };
  const changeSetup = <T,>(fn: (v: T) => void) => (v: T) => { fn(v); setDraft(null); };
  return (
    <Modal open wide title="New campaign" onClose={onClose}
      footer={draft ? <>
        <Button tone="ghost" busy={busy === "save"} onClick={() => save(false)}>Save as draft</Button>
        <Button tone="primary" busy={busy === "launch"} onClick={() => save(true)}>Launch now</Button>
      </> : <Button tone="primary" busy={busy === "draft"} disabled={!platforms.length || !listing} onClick={create}>Create content</Button>}>
      <div className="stack">
        {board.stand_in_note && <p className="muted small">{board.stand_in_note}</p>}
        <h3 className="bw-step">1. Set it up</h3>
        <div className="bw-grid2">
          <Field label="Project"><Select value={String(listing)} onChange={(e) => changeSetup(setListing)(Number(e.target.value))}
            options={board.projects.map((p) => [String(p.id), `${p.name}${p.locality ? ` · ${p.locality}` : ""}`] as [string, string])} /></Field>
          <Field label="Goal"><Select value={goal} options={Object.keys(board.options.goals)} onChange={(e) => changeSetup(setGoal)(e.target.value)} /></Field>
        </div>
        <Field label="Platforms"><div className="chips-row">
          {Object.keys(board.options.platforms).map((p) => (
            <Chip key={p} on={platforms.includes(p)} onClick={() => changeSetup(setPlatforms)(platforms.includes(p) ? platforms.filter((x) => x !== p) : [...platforms, p])}>{p}</Chip>
          ))}
        </div></Field>
        <div className="bw-grid3">
          <Field label="Tone"><Select value={tone} options={board.options.tones} onChange={(e) => changeSetup(setTone)(e.target.value)} /></Field>
          <Field label="Budget per day (₹)"><Input type="number" min={500} max={200000} step={500} value={budget} onChange={(e) => setBudget(Number(e.target.value))} /></Field>
          <Field label={`Runs for ${days} days`}><input type="range" min={3} max={30} value={days} onChange={(e) => setDays(Number(e.target.value))} /></Field>
        </div>
        {!draft ? <p className="muted small">Create content to see the posts before anything goes out. Captions are written from the project's own facts using templates.</p> : (
          <>
            <h3 className="bw-step">2. Content studio</h3>
            <div className="camp-posts">
              {platforms.map((p) => {
                const info = board.options.platforms[p];
                const photo = draft.photos[pick[p] ?? 0];
                return (
                  <article key={p} className="camp-post">
                    <header><b style={{ background: info.colour }}>{p[0]}</b><div>{draft.handle}<small>{p} · {info.format}</small></div></header>
                    <div className="camp-ph" style={photo ? { backgroundImage: `url("${photo.thumb}")` } : undefined}><em>Preview</em><span>{draft.headline}</span></div>
                    <Textarea aria-label={`${p} caption`} rows={6} maxLength={info.limit} value={draft.posts[p] ?? ""}
                      onChange={(e) => setDraft({ ...draft, posts: { ...draft.posts, [p]: e.target.value } })} />
                    <small className="muted">{(draft.posts[p] ?? "").length} of {info.limit} characters</small>
                    {draft.photos.length > 1 && <Select aria-label={`${p} photo`} value={String(pick[p] ?? 0)}
                      options={draft.photos.map((ph, i) => [String(i), `${i + 1}. ${ph.label}`] as [string, string])}
                      onChange={(e) => setPick({ ...pick, [p]: Number(e.target.value) })} />}
                    <div className="camp-cta" style={{ background: info.colour }}>{draft.cta}</div>
                  </article>
                );
              })}
            </div>
            {draft.representative && <p className="muted small">Previews use representative photos, not photos of this project.</p>}
            <p className="muted small">{plural(platforms.length, "platform")} · ₹{budget.toLocaleString("en-IN")} a day for {days} days · ₹{(budget * days).toLocaleString("en-IN")} in all, if it were real.</p>
          </>
        )}
      </div>
    </Modal>
  );
}

function Details({ id, platforms, onClose }: { id: number; platforms: Platforms; onClose: () => void }) {
  const q = useQuery({ queryKey: [...KEY, id], queryFn: () => http.get<CampaignDetail>(`/api/builder/campaigns/${id}`),
    refetchInterval: (query) => (query.state.data?.status === "Live" ? 3000 : false) });
  const c = q.data;
  const cols = ["Platform", "People reached", "Clicks", "Enquiries", "Spent (₹)", "Cost per enquiry (₹)"];
  return (
    <Modal open wide title={c ? c.project_name : "Campaign details"} onClose={onClose} footer={<Button onClick={onClose}>Close</Button>}>
      {q.isPending ? <Spinner /> : q.isError ? <ErrorNote error={q.error} /> : (
        <div className="stack">
          <p className="muted">{c!.goal} · {c!.tone} · ₹{c!.budget_per_day.toLocaleString("en-IN")} a day for {c!.days} days · {c!.status}</p>
          {c!.status !== "Draft" && (
            <div className="camp-pipe">
              {c!.platforms.map((p) => (
                <div key={p} className="camp-pipe-row">
                  <span><i style={{ background: platforms[p]?.colour }} />{p}</span>
                  <div>{c!.stages.map((s) => <em key={s} style={{ background: platforms[p]?.colour }}>{s}</em>)}</div>
                </div>
              ))}
            </div>
          )}
          {c!.numbers.length ? (
            <>
              <div className="table-wrap">
                <table className="table">
                  <thead><tr>{cols.map((h) => <th key={h}>{h}</th>)}</tr></thead>
                  <tbody>{c!.numbers.map((row, i) => (
                    <tr key={i}>{cols.map((h) => <td key={h}>{typeof row[h] === "number" ? (row[h] as number).toLocaleString("en-IN") : row[h] ?? "None yet"}</td>)}</tr>
                  ))}</tbody>
                </table>
              </div>
              <SourceNote kind="Simulated">Day {c!.day} of {c!.days} on the demo clock. {c!.clock}. Figures come from a simple model. Nothing is posted.</SourceNote>
            </>
          ) : <Empty title="Not launched yet">Launch the campaign to see simulated results.</Empty>}
          {Object.keys(c!.posts).length > 0 && (
            <>
              <h3 className="bw-step">Posts</h3>
              <div className="camp-posts">
                {c!.platforms.map((p) => (
                  <article key={p} className="camp-post">
                    <header><b style={{ background: platforms[p]?.colour }}>{p[0]}</b><div>{p}<small>{platforms[p]?.format}</small></div></header>
                    {c!.photos[p] && <div className="camp-ph" style={{ backgroundImage: `url("${c!.photos[p]}")` }}><span>{c!.project_name}</span></div>}
                    <p className="camp-text">{c!.posts[p]}</p>
                    <div className="camp-cta" style={{ background: platforms[p]?.colour }}>{c!.cta}</div>
                  </article>
                ))}
              </div>
            </>
          )}
        </div>
      )}
    </Modal>
  );
}
