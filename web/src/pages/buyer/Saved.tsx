// Saved: the buyer's favourites, areas, comparisons, requests and preferences in one place.
// Ported from buyer_workspace.render_dashboard and app.render_my_requests.
import { Link, useSearchParams } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { rupees } from "../../format";
import { useAuth } from "../../lib/auth";
import { http } from "../../lib/http";
import { AMENITIES, useBuyerProfile } from "../../lib/profile";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Button, Card, Empty, ErrorNote, Spinner, Tabs, useToast } from "../../ui/kit";
import { CompareTray } from "./components/CompareTray";
import { when, type BuyerRequest, type ListingCard } from "./components/data";
import { ProjectCard } from "./components/ProjectCard";
import { RequestCard } from "./components/Requests";
import "./buyer.css";

type Section = "overview" | "favourites" | "areas" | "comparisons" | "requests" | "preferences";
const SECTIONS: [Section, string][] = [["overview", "Overview"], ["favourites", "Favourites"], ["areas", "Saved areas"],
  ["comparisons", "Comparisons"], ["requests", "My requests"], ["preferences", "Preferences"]];

interface SavedData {
  favourites: { listing_id: number; name: string; city_slug: string; saved_at: string; card: ListingCard | null }[];
  saved_areas: { slug: string; name: string; city_slug: string; saved_at: string }[];
  area_comparisons: { id: number; slugs: string[]; names: string[]; city_slug: string; created_at: string }[];
  project_comparisons: { id: number; ids: number[]; city_slug: string; created_at: string; criteria: Record<string, unknown>;
    results: { id: number; name: string; final: number; fit: number | null; confidence: number; verdict: string; over_budget: boolean }[] }[];
  requests: BuyerRequest[];
  catalogue_available: boolean;
}

export default function Saved() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const section = (SECTIONS.find(([k]) => k === params.get("tab"))?.[0] ?? "overview") as Section;
  const go = (s: Section) => setParams(s === "overview" ? {} : { tab: s }, { replace: true });
  const q = useQuery({ queryKey: ["saved"], queryFn: () => http.get<SavedData>("/api/me/saved") });
  const first = user?.name.split(/\s+/)[0] ?? "";
  return (
    <AppShell>
      <PageTitle title={`Welcome back${first ? `, ${first}` : ""}`}>Your saved homes, areas, comparisons and requests.</PageTitle>
      <Tabs tabs={SECTIONS} value={section} onChange={go} />
      {q.isPending ? <Spinner /> : q.isError ? <ErrorNote error={q.error} /> : (
        <>
          {!q.data.catalogue_available && <p className="b-note" style={{ margin: 0 }}>Project details aren't available right now, so favourites show by name only.</p>}
          {section === "overview" && <Overview data={q.data} go={go} />}
          {section === "favourites" && <Favourites data={q.data} />}
          {section === "areas" && <Areas data={q.data} />}
          {section === "comparisons" && <Comparisons data={q.data} />}
          {section === "requests" && <Requests data={q.data} />}
          {section === "preferences" && <Preferences />}
        </>
      )}
      <CompareTray />
    </AppShell>
  );
}

function Overview({ data, go }: { data: SavedData; go: (s: Section) => void }) {
  const open = data.requests.filter((r) => r.open).length;
  const stats: [Section, number, string][] = [
    ["favourites", data.favourites.length, "Favourite homes"], ["areas", data.saved_areas.length, "Saved areas"],
    ["comparisons", data.area_comparisons.length + data.project_comparisons.length, "Saved comparisons"],
    ["requests", open, open === 1 ? "Open request" : "Open requests"],
  ];
  return (
    <div className="stack">
      <div className="b-stats">
        {stats.map(([s, n, label]) => <button key={s} type="button" className="b-stat" onClick={() => go(s)}><b>{n}</b><span>{label}</span></button>)}
      </div>
      <div className="two-col">
        <Card className="stack">
          <div className="b-section-head"><h2 className="card-title">Latest favourites</h2><button type="button" className="link-button" onClick={() => go("favourites")}>See all</button></div>
          {data.favourites.length ? (
            <ul className="b-list">
              {data.favourites.slice(0, 4).map((f) => (
                <li key={f.listing_id}>
                  <div><b><Link className="link" to={`/projects/${f.listing_id}`}>{f.name}</Link></b>
                    <small>{f.card ? `${f.card.locality ?? ""}, ${f.card.city}` : f.city_slug} · saved {when(f.saved_at)}</small></div>
                </li>
              ))}
            </ul>
          ) : <p className="muted">Keep the homes you like close. Tap the heart on any project in <Link className="link" to="/search">Search</Link>.</p>}
        </Card>
        <Card className="stack">
          <div className="b-section-head"><h2 className="card-title">Latest requests</h2><button type="button" className="link-button" onClick={() => go("requests")}>See all</button></div>
          {data.requests.length ? <div className="b-requests">{data.requests.slice(0, 2).map((r) => <RequestCard key={r.id} r={r} showProject />)}</div>
            : <p className="muted">Site visits and questions you send to builders show here, with every update.</p>}
        </Card>
      </div>
    </div>
  );
}

function Favourites({ data }: { data: SavedData }) {
  const client = useQueryClient();
  const toast = useToast();
  if (!data.favourites.length) {
    return <Empty title="No favourites yet" action={<Link className="btn btn-primary btn-md" to="/search">Search homes</Link>}>Tap the heart on any project to keep it here.</Empty>;
  }
  const remove = async (id: number) => {
    try { await http.del(`/api/me/favourites/${id}`); toast("Removed from favourites."); client.invalidateQueries({ queryKey: ["saved"] }); client.invalidateQueries({ queryKey: ["catalogue"] }); }
    catch (e) { toast((e as Error).message, "bad"); }
  };
  const missing = data.favourites.filter((f) => !f.card);
  return (
    <div className="stack">
      <div className="b-grid" style={{ paddingBottom: 0 }}>
        {data.favourites.filter((f) => f.card).map((f) => <ProjectCard key={f.listing_id} item={{ ...f.card!, favourite: true }} />)}
      </div>
      {missing.length > 0 && (
        <ul className="b-list">
          {missing.map((f) => (
            <li key={f.listing_id}><div><b>{f.name}</b><small>No longer in the catalogue · saved {when(f.saved_at)}</small></div>
              <Button size="sm" tone="danger" onClick={() => remove(f.listing_id)}>Remove</Button></li>
          ))}
        </ul>
      )}
      <p className="fine">A saved home doesn't confirm its current price or availability. Tap the heart again to remove one.</p>
    </div>
  );
}

function Areas({ data }: { data: SavedData }) {
  const client = useQueryClient();
  const toast = useToast();
  if (!data.saved_areas.length) {
    return <Empty title="No saved areas yet" action={<Link className="btn btn-primary btn-md" to="/compare?areas=">Compare areas</Link>}>Save an area from a project's Area tab or from Compare.</Empty>;
  }
  const remove = async (slug: string) => {
    try { await http.del(`/api/me/saved-areas/${encodeURIComponent(slug)}`); toast("Area removed."); client.invalidateQueries({ queryKey: ["saved"] }); }
    catch (e) { toast((e as Error).message, "bad"); }
  };
  const all = data.saved_areas.map((a) => a.slug);
  return (
    <div className="stack">
      <ul className="b-list">
        {data.saved_areas.map((a) => (
          <li key={a.slug}>
            <div><b>{a.name}</b><small>{a.city_slug.replace(/-/g, " ")} · saved {when(a.saved_at)}</small></div>
            <div className="b-actions">
              <Link className="btn btn-secondary btn-sm" to={`/search?area=${encodeURIComponent(a.slug)}`}>Homes here</Link>
              <Button size="sm" tone="ghost" onClick={() => remove(a.slug)}>Remove</Button>
            </div>
          </li>
        ))}
      </ul>
      {all.length >= 2 && <div><Link className="btn btn-primary btn-md" to={`/compare?areas=${all.slice(0, 3).join(",")}`}>Compare {Math.min(3, all.length)} of these</Link></div>}
    </div>
  );
}

function Comparisons({ data }: { data: SavedData }) {
  const client = useQueryClient();
  const toast = useToast();
  const del = async (path: string) => {
    try { await http.del(path); toast("Comparison deleted."); client.invalidateQueries({ queryKey: ["saved"] }); }
    catch (e) { toast((e as Error).message, "bad"); }
  };
  if (!data.project_comparisons.length && !data.area_comparisons.length) {
    return <Empty title="No saved comparisons yet" action={<Link className="btn btn-primary btn-md" to="/compare">Start comparing</Link>}>Compare projects or areas, then save the comparison to find it here.</Empty>;
  }
  return (
    <div className="two-col">
      <Card className="stack">
        <h2 className="card-title">Projects</h2>
        {data.project_comparisons.length ? data.project_comparisons.map((c) => (
          <div key={c.id} className="b-request">
            <div className="b-request-head">
              <div><b>{c.results.length} projects</b><small>Saved {when(c.created_at)}{typeof c.criteria.budget_cr === "number" ? ` · budget ${rupees(c.criteria.budget_cr * 1e7)}` : ""}</small></div>
            </div>
            <ul className="b-parts">
              {c.results.map((r) => <li key={r.id}><div className="top"><span>{r.name}</span><b>{r.final} / 100</b></div></li>)}
            </ul>
            <p className="fine" style={{ margin: 0 }}>Scores as they were when you saved. Open it again to refresh them with today's details.</p>
            <div className="b-actions">
              <Link className="btn btn-secondary btn-sm" to={`/compare?projects=${c.ids.join(",")}`}>Open again</Link>
              <Button size="sm" tone="ghost" onClick={() => del(`/api/me/comparisons/${c.id}`)}>Delete</Button>
            </div>
          </div>
        )) : <p className="muted">None yet.</p>}
      </Card>
      <Card className="stack">
        <h2 className="card-title">Areas</h2>
        {data.area_comparisons.length ? (
          <ul className="b-list">
            {data.area_comparisons.map((c) => (
              <li key={c.id}>
                <div><b>{c.names.join(", ")}</b><small>Saved {when(c.created_at)}</small></div>
                <div className="b-actions">
                  <Link className="btn btn-secondary btn-sm" to={`/compare?areas=${c.slugs.join(",")}`}>Open again</Link>
                  <Button size="sm" tone="ghost" onClick={() => del(`/api/me/area-comparisons/${c.id}`)}>Delete</Button>
                </div>
              </li>
            ))}
          </ul>
        ) : <p className="muted">None yet.</p>}
      </Card>
    </div>
  );
}

function Requests({ data }: { data: SavedData }) {
  if (!data.requests.length) {
    return <Empty title="No requests yet" action={<Link className="btn btn-primary btn-md" to="/search">Find a home</Link>}>Book a site visit or ask a builder a question from any project page. Every update shows here.</Empty>;
  }
  return <div className="b-requests">{data.requests.map((r) => <RequestCard key={r.id} r={r} showProject />)}</div>;
}

const PURPOSE: Record<string, string> = { live: "A home to live in", invest: "An investment", both: "Both", exploring: "Just exploring" };
const LOAN: Record<string, string> = { yes: "Yes", no: "No", unsure: "Not sure yet" };
const HOUSEHOLD: Record<string, string> = { solo: "Just me", couple: "A couple", children: "School-going children",
  young_children: "Young children", elders: "Elderly parents", pets: "Pets" };

function Preferences() {
  const { profile } = useBuyerProfile();
  if (!profile?.completed_at) {
    return <Empty title="Tell us what matters to you" action={<Link className="btn btn-primary btn-md" to="/start">Answer a few questions</Link>}>
      Your budget, home size and priorities shape search, your fit score and comparisons.</Empty>;
  }
  const budget = profile.budget?.min || profile.budget?.max
    ? [profile.budget?.min ? rupees(profile.budget.min) : null, profile.budget?.max ? rupees(profile.budget.max) : null].filter(Boolean).join(" to ")
    : "Not sure yet";
  const rows: [string, string][] = [
    ["Looking for", PURPOSE[profile.purpose ?? ""] ?? "Not answered"], ["City", profile.city ?? "Not answered"], ["Budget", budget],
    ["Home size", profile.configuration ?? "Not answered"], ["Moving in", profile.timeline ?? "Not answered"],
    ["Who's moving in", profile.household?.length ? profile.household.map((h) => HOUSEHOLD[h] ?? h).join(", ") : "Not answered"],
    ["Daily travel to", profile.workplace?.name ?? "Not set"],
    ["Close to home, in order", profile.priorities?.length ? profile.priorities.map((p) => AMENITIES.find((a) => a.key === p)?.label ?? p).join(", ") : "Not chosen"],
    ["Home loan", LOAN[profile.loan ?? ""] ?? "Not answered"],
  ];
  return (
    <Card className="stack">
      <div className="b-section-head"><h2 className="card-title">Your preferences</h2><Link className="btn btn-secondary btn-sm" to="/start?edit=1">Change them</Link></div>
      <div className="b-prefs">{rows.map(([label, value]) => <div key={label} className="b-fact"><span>{label}</span><b>{value}</b></div>)}</div>
      <p className="fine">Search starts from your budget, size and city. Your fit score uses the places you put first.</p>
    </Card>
  );
}
