// The tabs of the project page: photos, nearby, area, legal and the buyer's fit.
// Ported from app.property_details_dialog, nearby.py, gallery.py and the area brief.
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type ProjectDetail } from "../../../api";
import { km as kmText, rupees } from "../../../format";
import { http } from "../../../lib/http";
import { AMENITIES, useBuyerProfile, type Amenity } from "../../../lib/profile";
import { scoreWord } from "../../../lib/score";
import { Button, Card, Empty, ErrorNote, Spinner, useToast } from "../../../ui/kit";
import { fitFor, straightKm, travelMinutes, useBuyerAction, when, type ListingDetail, type Photo } from "./data";

// ---------- photos ----------
export function Gallery({ photos, note }: { photos: Photo[]; note: string | null }) {
  const [i, setI] = useState(0);
  if (!photos.length) return <Empty title="No photos yet">Photos for this project will show here once the builder adds them.</Empty>;
  const n = photos.length;
  const show = (k: number) => setI((k + n) % n);
  const current = Math.min(i, n - 1);
  const p = photos[current];
  return (
    <div className="b-gallery" onKeyDown={(e) => { if (e.key === "ArrowLeft") show(current - 1); if (e.key === "ArrowRight") show(current + 1); }}>
      <div className="b-gallery-stage">
        <img src={p.url} alt={p.label} referrerPolicy="no-referrer" />
        <button type="button" className="b-strip-nav prev" aria-label="Previous photo" onClick={() => show(current - 1)}>‹</button>
        <button type="button" className="b-strip-nav next" aria-label="Next photo" onClick={() => show(current + 1)}>›</button>
        <span className="b-gallery-cap">{p.label} · {current + 1} of {n}</span>
      </div>
      <div className="b-thumbs">
        {photos.map((ph, k) => (
          <button key={k} type="button" aria-current={k === current} aria-label={`Photo ${k + 1}: ${ph.label}`} onClick={() => setI(k)}>
            <img src={ph.thumb} alt="" loading="lazy" referrerPolicy="no-referrer" />
          </button>
        ))}
      </div>
      {note && <p className="b-note" style={{ margin: 0 }}>{note} PropClue's own photos for this project will show here once they're available.</p>}
    </div>
  );
}

// ---------- nearby ----------
const NEARBY_KINDS: [Amenity, string][] = [
  ["metro", "Metro station"], ["major_road", "Main road"], ["school", "School or college"], ["hospital", "Hospital or clinic"],
  ["office", "Office or tech park"], ["mall", "Mall"], ["dining", "Restaurant or cafe"], ["park", "Park"],
];

type NearbyState = "ready" | "missing" | "queued" | "running" | "failed" | "no_location" | "unavailable";

export function useProjectContext(listing: ListingDetail) {
  return useQuery({
    queryKey: ["buyer-project", listing.pipeline_id],
    queryFn: () => api.project(listing.pipeline_id!),
    enabled: !!listing.pipeline_id,
    staleTime: 60_000,
  });
}

export function Nearby({ listing, project }: { listing: ListingDetail; project: ProjectDetail | undefined }) {
  const client = useQueryClient();
  const toast = useToast();
  const status = useQuery({
    queryKey: ["nearby", listing.id],
    queryFn: () => http.get<{ state: NearbyState; computed_at?: string }>(`/api/listings/${listing.id}/nearby`),
    refetchInterval: (q) => (q.state.data?.state === "queued" || q.state.data?.state === "running" ? 3000 : false),
  });
  const state = status.data?.state;
  useEffect(() => {
    if (state === "ready" && !project?.nearby) client.invalidateQueries({ queryKey: ["buyer-project", listing.pipeline_id] });
  }, [state, project, client, listing.pipeline_id]);
  const work = async () => {
    try {
      client.setQueryData(["nearby", listing.id], await http.post(`/api/listings/${listing.id}/nearby`));
    } catch (e) { toast((e as Error).message, "bad"); }
  };

  const places = project?.nearby?.places;
  if (places) {
    return (
      <div className="stack">
        <dl className="b-rows">
          {NEARBY_KINDS.map(([key, label]) => {
            const p = places[key];
            return (
              <div key={key} className={`row ${p ? "" : "na"}`}>
                <dt>{label}</dt>
                <dd>{p ? <>{p.name} · {kmText(p.road_km ?? p.km)}{p.road_km != null ? " by road" : ""}{p.minutes ? ` · ${p.method === "routed" ? "" : "about "}${p.minutes} min${p.method === "routed" ? " drive" : ", estimated"}` : ""}</> : "None found within 9 km"}</dd>
              </div>
            );
          })}
        </dl>
        <p className="fine">
          Worked out {project?.nearby?.computed_at ? when(project.nearby.computed_at) : "recently"}. {project?.nearby?.method} Map data from OpenStreetMap.
        </p>
      </div>
    );
  }
  if (status.isPending) return <Spinner label="Checking places nearby" />;
  if (state === "no_location") return <Empty title="Location not known yet">We don't have this project's location, so we can't work out what's nearby.</Empty>;
  if (state === "unavailable") return <Empty title="Nearby places aren't available right now">The rest of this project's details still work. Try again in a few minutes.</Empty>;
  if (state === "queued" || state === "running") {
    return <div className="loading" role="status"><span className="spinner" aria-hidden="true" />Finding schools, hospitals, offices and transport near this project. This takes up to a minute the first time.</div>;
  }
  return (
    <Empty title={state === "failed" ? "We couldn't find places near this project last time" : "Nearby places haven't been worked out yet"}
      action={<Button tone="primary" onClick={work}>{state === "failed" ? "Try again" : "Work it out"}</Button>}>
      {state === "failed" ? "The map service may have been busy." : "We'll look up the nearest school, hospital, office, mall, restaurant, metro station and main road from OpenStreetMap."}
    </Empty>
  );
}

// ---------- the buyer's fit ----------
export function FitPanel({ listing, project }: { listing: ListingDetail; project: ProjectDetail | undefined }) {
  const { profile, answered } = useBuyerProfile();
  const fit = fitFor(project?.nearby ?? listing.nearby, profile?.priorities);
  const point: [number, number] | null = project?.lat != null && project?.lon != null ? [project.lat, project.lon] : listing.point;
  const work = profile?.workplace;
  const workKm = work && point ? straightKm(point, [work.lat, work.lon]) : null;
  return (
    <Card className="stack">
      <div className="b-section-head">
        <h2 className="card-title">Your fit</h2>
        <span className="b-label info">Derived</span>
      </div>
      {fit && fit.score !== null ? (
        <>
          <div className="b-score">
            <div className="b-score-ring" style={{ ["--p" as string]: fit.score }}><span>{fit.score}</span></div>
            <div><b>{scoreWord(fit.score)}</b><p className="muted" style={{ fontSize: 13 }}>Out of 100, from how close the places you said matter are.</p></div>
          </div>
          <ul className="b-parts">
            {fit.parts.map((p) => (
              <li key={p.amenity}>
                <div className="top"><b>{AMENITIES.find((a) => a.key === p.amenity)?.label ?? p.label}</b><span>{p.points === null ? "No data" : `${p.points} / 100`}</span></div>
                <div className="b-bar"><i style={{ width: `${p.points ?? 0}%` }} /></div>
                <small>{p.km !== null ? `${p.name ?? "Nearest"}, ${kmText(p.km)}` : "None found nearby"} · counts {p.weight}x</small>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="muted">Your fit shows once places near this project are worked out. Open the Nearby tab to start.</p>
      )}
      {work && (
        <div className="b-fact">
          <span>To {work.name || "your workplace"}</span>
          {workKm !== null ? <b>{kmText(workKm)} straight line · about {travelMinutes(workKm)} min by road</b> : <b>We don't have this project's location yet</b>}
        </div>
      )}
      <p className="fine">
        Derived from OpenStreetMap distances, not measured. {profile?.priorities?.length ? "Weighted by the order of your priorities." : "Schools, hospitals and metro count until you choose your own."}
        {workKm !== null && " Travel time is straight line x 1.35 at 22 km/h, an estimate until routing is added."}
        {!answered && <> <Link className="link" to="/start">Tell us what matters</Link> to make it yours.</>}
        {answered && <> <Link className="link" to="/start?edit=1">Change your priorities</Link>.</>}
      </p>
    </Card>
  );
}

// ---------- area ----------
interface AreaSummary {
  slug: string; name: string; city: string; generated: boolean; source: string; has_dna: boolean; projects: number;
  sections: { title: string; rows: { label: string; hint: string; value: string; missing: boolean }[] }[];
  insight: string | null;
}

export function AreaPanel({ listing }: { listing: ListingDetail }) {
  const q = useQuery({ queryKey: ["listing-area", listing.id], queryFn: () => http.get<{ area: AreaSummary | null; note: string | null }>(`/api/listings/${listing.id}/area`) });
  const guard = useBuyerAction();
  const toast = useToast();
  const client = useQueryClient();
  if (q.isPending) return <Spinner label="Loading the area report" />;
  if (q.isError) return <ErrorNote error={q.error} />;
  const area = q.data.area;
  if (!area) return <Empty title="No area report yet">{q.data.note}</Empty>;
  const save = () => guard(async () => {
    try { await http.put(`/api/me/saved-areas/${encodeURIComponent(area.slug)}`); toast(`Saved ${area.name} to your areas.`); client.invalidateQueries({ queryKey: ["saved"] }); }
    catch (e) { toast((e as Error).message, "bad"); }
  });
  return (
    <div className="stack">
      <div className="b-section-head">
        <h3>{area.name}, {area.city}</h3>
        <div className="b-actions">
          <Button size="sm" onClick={save}>Save area</Button>
          <Link className="btn btn-ghost btn-sm" to={`/compare?areas=${encodeURIComponent(area.slug)}`}>Compare areas</Link>
        </div>
      </div>
      {q.data.note && <p className="b-note" style={{ margin: 0 }}>{q.data.note}</p>}
      <p className="b-label">{area.generated ? "Generated" : "Source"}: {area.source}</p>
      {area.insight && (
        <div className="b-callout"><b>Buyer insight {area.generated && <span className="b-sample">Generated</span>}</b><p>{area.insight}</p></div>
      )}
      {area.sections.map((s) => (
        <section key={s.title}>
          <h4 className="section-title" style={{ margin: "6px 0 2px" }}>{s.title}</h4>
          <dl className="b-rows">
            {s.rows.map((r) => (
              <div key={r.label} className={`row ${r.missing ? "na" : ""}`}>
                <dt>{r.label}{r.hint && <span className="b-row-hint">{r.hint}</span>}</dt>
                <dd>{r.value}{!r.missing && area.generated && r.label !== "Projects listed on PropClue" && <span className="b-sample">Generated</span>}</dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
      <p className="fine">Most area figures are AI-generated estimates from PropClue's research data. Check prices, approvals and risks with official sources before you decide.</p>
    </div>
  );
}

// ---------- legal and an illustrative return scenario ----------
const CHECKS: [string, string][] = [
  ["Title chain and encumbrance certificate", "Not connected"],
  ["Khata, tax receipts and technical clearance", "Not connected"],
  ["RERA reference", "Reference shown only, not verified"],
  ["Bank approval letter", "Not verified, no letter attached"],
];

export function LegalPanel({ listing }: { listing: ListingDetail }) {
  const [yieldPct, setYield] = useState(3);
  const [growth, setGrowth] = useState(5);
  const low = listing.price_min ?? listing.price_max;
  const high = listing.price_max ?? listing.price_min;
  const mid = low && high ? (low + high) / 2 : null;
  return (
    <div className="stack">
      <p className="b-label">Illustrative, not advice</p>
      <section>
        <h3 className="card-title">Legal, title and bank checks</h3>
        <dl className="b-rows">
          {CHECKS.map(([label, status]) => <div key={label} className="row na"><dt>{label}</dt><dd>{label === "RERA reference" && listing.approved_at ? "Number and supporting documents reviewed by PropClue" : status}</dd></div>)}
        </dl>
        {Object.entries(listing.documents ?? {}).map(([kind, url]) => <p key={kind}><a className="link" href={url} target="_blank" rel="noreferrer">{kind} ↗</a></p>)}
        <p className="fine">Staff review covers the submitted RERA number and supporting documents. Title, bank sanction and legal completion require separate checks.</p>
      </section>
      {listing.show_price && <section className="stack">
        <h3 className="card-title">What if: rent and value over time</h3>
        {mid === null ? <p className="muted">This project has no asking price in the catalogue, so there's nothing to work from.</p> : (
          <>
            <p className="muted" style={{ fontSize: 13.5 }}>
              A scenario you set, on the asking range midpoint of {rupees(mid)}. It isn't a forecast. The starting values (3% rent, 5% growth) are placeholders.
            </p>
            <div className="b-form-grid">
              <label className="field"><span className="field-label">Gross rent yield: {yieldPct.toFixed(1)}% a year</span>
                <input type="range" min={0} max={12} step={0.1} value={yieldPct} onChange={(e) => setYield(Number(e.target.value))} /></label>
              <label className="field"><span className="field-label">Value change: {growth > 0 ? "+" : ""}{growth.toFixed(1)}% a year</span>
                <input type="range" min={-5} max={15} step={0.5} value={growth} onChange={(e) => setGrowth(Number(e.target.value))} /></label>
            </div>
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>After</th><th>Value</th><th>Rent collected</th><th>Gross return</th></tr></thead>
                <tbody>
                  {[1, 3, 5].map((years) => {
                    const value = mid * (1 + growth / 100) ** years;
                    const rent = (mid * yieldPct) / 100 * years;
                    const total = ((value + rent) / mid - 1) * 100;
                    return <tr key={years}><td>{years} {years > 1 ? "years" : "year"}</td><td>{rupees(value)}</td><td>{rupees(rent)}</td><td>{total > 0 ? "+" : ""}{total.toFixed(1)}%</td></tr>;
                  })}
                </tbody>
              </table>
            </div>
            <p className="fine">Leaves out vacancy, taxes, fees, loan interest, maintenance and sale costs.</p>
          </>
        )}
      </section>}
    </div>
  );
}
