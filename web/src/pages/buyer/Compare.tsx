// Compare up to four projects or four areas side by side. The link carries the selection
// (?projects=1,2 or ?areas=a,b), so a comparison can be shared and opened signed out.
// Ported from app.show_compare, compare_ui.render_project_compare and render_compare.
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { http, qs } from "../../lib/http";
import { LIVE_LISTINGS } from "../../lib/listingFreshness";
import { ListingSource } from "./components/ListingFacts";
import { useBuyerProfile } from "../../lib/profile";
import { Disclaimer } from "../Legal";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Button, Empty, ErrorNote, Field, Select, Spinner, Tabs, useToast } from "../../ui/kit";
import { cityFor, TRAY_MAX, useBuyerAction, useTray, writeAreaTray, type City, type ListingCard, type MatrixSection } from "./components/data";
import { Matrix } from "./components/Matrix";
import { NeedsPanel } from "./components/Needs";
import "./buyer.css";

type Mode = "projects" | "areas";
interface ProjectHead { id: number; name: string; area: string; city: string; builder: string | null; photo: string | null; representative_photo: boolean; has_sample: boolean;
  listing_source: "builder" | "catalogue"; builder_claimed: boolean; approved_at: string | null }
interface AreaHead { slug: string; name: string; city: string; source: string; generated: boolean }
const AREA_MAX = 4;

function ids(value: string | null): number[] {
  return (value ?? "").split(",").map(Number).filter((n) => Number.isInteger(n) && n !== 0);
}

export default function Compare() {
  const [params, setParams] = useSearchParams();
  const { tray } = useTray();
  const mode: Mode = params.get("areas") !== null ? "areas" : params.get("projects") !== null || tray.length ? "projects" : (params.get("mode") as Mode) || "projects";
  const setMode = (m: Mode) => setParams(m === "areas" ? { areas: "" } : { projects: tray.join(",") }, { replace: true });
  const toast = useToast();
  const share = async () => {
    try { await navigator.clipboard.writeText(window.location.href); toast("Link copied. Anyone with it can see this comparison."); }
    catch { toast("Copy the link from the address bar to share this comparison.", "bad"); }
  };
  return (
    <AppShell>
      <PageTitle title="Compare" actions={<Button onClick={share}>Copy link</Button>}>
        {mode === "projects" ? "Up to four projects side by side. The highlight in each row shows a fact, like the lowest price. Which one suits you depends on what you need."
          : "Up to four areas side by side, with the stronger figure in green and the weaker in red."}
      </PageTitle>
      <Tabs tabs={[["projects", "Projects"], ["areas", "Areas"]]} value={mode} onChange={setMode} />
      {mode === "projects" ? <Projects /> : <Areas />}
      <Disclaimer />
    </AppShell>
  );
}

function Projects() {
  const [params, setParams] = useSearchParams();
  const { tray, set } = useTray();
  const fromLink = params.get("projects");
  const selected = (fromLink ? ids(fromLink) : tray).slice(0, TRAY_MAX);
  const choose = (next: number[]) => { set(next); setParams({ projects: next.join(",") }, { replace: true }); };
  useEffect(() => { if (!fromLink && tray.length) setParams({ projects: tray.join(",") }, { replace: true }); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const all = useQuery({ ...LIVE_LISTINGS, queryKey: ["catalogue", "all"], queryFn: () => http.get<{ items: ListingCard[] }>("/api/catalogue?sort=name") });
  const q = useQuery({
    ...LIVE_LISTINGS,
    queryKey: ["compare", "projects", selected.join(",")],
    queryFn: () => http.get<{ projects: ProjectHead[]; sections: MatrixSection[]; has_sample: boolean }>(`/api/compare/projects${qs({ ids: selected })}`),
    enabled: selected.length > 0, placeholderData: keepPreviousData,
  });
  const options = (all.data?.items ?? []).filter((i) => !selected.includes(i.id)).map((i) => [String(i.id), `${i.name}, ${i.city}`] as [string, string]);

  return (
    <div className="stack">
      <div className="b-compare-bar">
        <Field label={selected.length >= TRAY_MAX ? "Four projects is the most you can compare" : "Add a project"}>
          <Select value="" disabled={selected.length >= TRAY_MAX} onChange={(e) => e.target.value && choose([...selected, Number(e.target.value)])}
            options={[["", all.isPending ? "Loading projects" : "Pick a project"], ...options]} />
        </Field>
        <Link className="btn btn-ghost btn-md" to="/search">Find more in Search</Link>
      </div>
      {!selected.length ? (
        <Empty title="No projects to compare yet" action={<Link className="btn btn-primary btn-md" to="/search">Go to Search</Link>}>
          Pick up to four projects above, or tap Compare on any project card in Search. They'll show up here side by side.
        </Empty>
      ) : q.isPending ? <Spinner label="Loading the comparison" /> : q.isError ? <ErrorNote error={q.error} /> : (
        <>
          {!q.data.projects.length && <Empty title="These projects are no longer available">Hidden listings are removed from buyer comparisons. Pick another project above.</Empty>}
          <Matrix
            heads={q.data.projects.map((p) => (
              <div className="b-col-head" key={p.id}>
                <button type="button" className="b-col-remove" aria-label={`Remove ${p.name}`} onClick={() => choose(selected.filter((x) => x !== p.id))}>×</button>
                {p.photo ? <img src={p.photo} alt="" referrerPolicy="no-referrer" /> : <span className="b-col-pin">🏢</span>}
                <Link to={`/projects/${p.id}`}>{p.name}</Link>
                <small>{p.area}, {p.city}</small>
                <ListingSource listing={p} />
              </div>
            ))}
            sections={q.data.sections}
            legend={<span><i style={{ background: "var(--ok-soft)", border: "1px solid var(--ok)" }} />Lowest price or upkeep, soonest possession, most open space or highest area score in that row</span>}
          />
          {q.data.has_sample && <p className="b-note" style={{ margin: 0 }}>Some values are sample data for this demo, marked on each project's page. The area rows are AI-generated estimates. Check figures with the builder and RERA.</p>}
          {selected.length === 1 && <p className="muted">Add one more project to compare.</p>}
          {selected.length >= 2 && <NeedsPanel ids={selected} />}
        </>
      )}
    </div>
  );
}

function Areas() {
  const [params, setParams] = useSearchParams();
  const { profile } = useBuyerProfile();
  const guard = useBuyerAction();
  const toast = useToast();
  const client = useQueryClient();
  const selected = (params.get("areas") ?? "").split(",").filter(Boolean).slice(0, AREA_MAX);
  const choose = (next: string[]) => { writeAreaTray(next); setParams({ areas: next.join(",") }, { replace: true }); };
  const [city, setCity] = useState("");
  const list = useQuery({ queryKey: ["areas", city], queryFn: () => http.get<{ items: { slug: string; name: string; city: string; projects: number }[]; cities: City[] }>(`/api/areas${qs({ city })}`), placeholderData: keepPreviousData });
  useEffect(() => {
    if (!city && list.data?.cities.length) { const c = cityFor(profile?.city, list.data.cities); if (c) setCity(c); }
  }, [list.data, profile]); // eslint-disable-line react-hooks/exhaustive-deps
  const q = useQuery({
    queryKey: ["compare", "areas", selected.join(",")],
    queryFn: () => http.get<{ areas: AreaHead[]; sections: MatrixSection[] }>(`/api/compare/areas${qs({ slugs: selected })}`),
    enabled: selected.length > 0, placeholderData: keepPreviousData,
  });
  const options = (list.data?.items ?? []).filter((a) => !selected.includes(a.slug))
    .map((a) => [a.slug, `${a.name}${city ? "" : `, ${a.city}`}${a.projects ? ` (${a.projects} on PropClue)` : ""}`] as [string, string]);
  const saveComparison = () => guard(async () => {
    try { await http.post("/api/me/area-comparisons", { slugs: selected }); toast("Saved. Find it under Saved, in Comparisons."); client.invalidateQueries({ queryKey: ["saved"] }); }
    catch (e) { toast((e as Error).message, "bad"); }
  });
  const saveArea = (a: AreaHead) => guard(async () => {
    try { await http.put(`/api/me/saved-areas/${encodeURIComponent(a.slug)}`); toast(`Saved ${a.name} to your areas.`); client.invalidateQueries({ queryKey: ["saved"] }); }
    catch (e) { toast((e as Error).message, "bad"); }
  });

  return (
    <div className="stack">
      <div className="b-compare-bar">
        <div className="b-actions" style={{ alignItems: "end" }}>
          <Field label="City">
            <Select value={city} onChange={(e) => setCity(e.target.value)} options={[["", "All cities"], ...(list.data?.cities ?? []).map((c) => [c.slug, c.name] as [string, string])]} />
          </Field>
          <Field label={selected.length >= AREA_MAX ? "Four areas is the most you can compare" : "Add an area"}>
            <Select value="" disabled={selected.length >= AREA_MAX} onChange={(e) => e.target.value && choose([...selected, e.target.value])}
              options={[["", list.isPending ? "Loading areas" : "Pick an area"], ...options]} />
          </Field>
        </div>
        {selected.length >= 2 && <Button tone="primary" onClick={saveComparison}>Save this comparison</Button>}
      </div>
      {!selected.length ? (
        <Empty title="No areas to compare yet">Add up to four areas above to see them side by side.</Empty>
      ) : q.isPending ? <Spinner label="Loading the comparison" /> : q.isError ? <ErrorNote error={q.error} /> : (
        <>
          <Matrix
            generatedAll={q.data.areas.some((a) => a.generated)}
            heads={q.data.areas.map((a) => (
              <div className="b-col-head" key={a.slug}>
                <button type="button" className="b-col-remove" aria-label={`Remove ${a.name}`} onClick={() => choose(selected.filter((x) => x !== a.slug))}>×</button>
                <span>{a.name}</span>
                <small>{a.city} · {a.source}</small>
                <button type="button" className="link-button" style={{ padding: 2, fontSize: 12.5 }} onClick={() => saveArea(a)}>Save area</button>
              </div>
            ))}
            sections={q.data.sections}
            legend={<>
              <span><i style={{ background: "var(--ok-soft)", border: "1px solid var(--ok)" }} />Stronger figure in the row, such as a higher score or a lower price</span>
              <span><i style={{ background: "#fef3f2", border: "1px solid #f3c7c2" }} />Weaker figure in the row</span>
            </>}
          />
          <p className="b-note" style={{ margin: 0 }}>
            Most area figures are AI-generated estimates from PropClue's research data. Check prices, approvals and risks with official sources before you decide.
          </p>
          {selected.length === 1 && <p className="muted">Add one more area to compare.</p>}
        </>
      )}
    </div>
  );
}
