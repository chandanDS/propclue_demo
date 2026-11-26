// "Score these against my family's needs": the Streamlit rules model (comparison_logic.py) run
// on the API, with the buyer's profile as the starting point. PDF download and save included.
import { useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { http } from "../../../lib/http";
import { useBuyerProfile, type BuyerProfile } from "../../../lib/profile";
import { Button, Card, Checkbox, ErrorNote, Field, Input, Spinner, useToast } from "../../../ui/kit";
import { useBuyerAction } from "./data";

export interface Criteria {
  budget_cr: number; commute_km: number; children: boolean; reputed_builder: boolean;
  school_km: number; hospital_km: number; transit_km: number; mall_km: number;
}
interface Factor { factor: string; value: string; weight: number; points: number | null; quality: number; source: string }
export interface NeedsResult {
  id: number; name: string; fit: number | null; confidence: number; final: number; missing: string[]; strengths: string[];
  tradeoffs: string[]; over_budget: boolean; verdict: string; factors: Factor[];
}
interface Snapshot { results: NeedsResult[]; facts: Record<string, Record<string, string>> }

export function defaultCriteria(profile: BuyerProfile | null): Criteria {
  const max = profile?.budget?.max, min = profile?.budget?.min;
  const budget = max ? max / 1e7 : min ? (min * 1.5) / 1e7 : 1.5;
  const household = profile?.household ?? [];
  // Commute minutes back to kilometres with the same 22 km/h and 1.35 road factor the app uses.
  const commute = profile?.commute_minutes ? Math.max(1, Math.round((profile.commute_minutes / 60) * 22 / 1.35)) : 10;
  return {
    budget_cr: Math.round(budget * 10) / 10, commute_km: commute,
    children: household.length ? household.includes("children") || household.includes("young_children") : true,
    reputed_builder: true, school_km: 3, hospital_km: 5, transit_km: 2, mall_km: 5,
  };
}

export function rank(results: NeedsResult[]): NeedsResult[] {
  return [...results].sort((a, b) => Number(!b.over_budget) - Number(!a.over_budget) || b.final - a.final || b.confidence - a.confidence);
}

export function NeedsPanel({ ids }: { ids: number[] }) {
  const { profile } = useBuyerProfile();
  const initial = useMemo(() => defaultCriteria(profile), [profile]);
  const [criteria, setCriteria] = useState<Criteria>(initial);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<"score" | "pdf" | "save" | null>(null);
  const guard = useBuyerAction();
  const toast = useToast();
  const client = useQueryClient();
  const workplace = profile?.workplace ?? null;
  const body = { ids, criteria, workplace };
  useEffect(() => setCriteria(initial), [initial]);

  const run = async () => {
    setBusy("score"); setError(null);
    try { setSnapshot(await http.post<Snapshot>("/api/compare/needs", body)); } catch (e) { setError(e); } finally { setBusy(null); }
  };
  useEffect(() => { if (ids.length >= 2) run(); else setSnapshot(null); }, [ids.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps

  const pdf = async () => {
    setBusy("pdf");
    try {
      const blob = await http.post<Blob>("/api/compare/needs/pdf", body);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = `propclue-comparison-${new Date().toISOString().slice(0, 10)}.pdf`; a.click();
      URL.revokeObjectURL(url);
    } catch (e) { toast((e as Error).message, "bad"); } finally { setBusy(null); }
  };
  const save = () => guard(async () => {
    setBusy("save");
    try {
      await http.post("/api/me/comparisons", body);
      toast("Comparison saved. Find it under Saved, in Comparisons.");
      client.invalidateQueries({ queryKey: ["saved"] });
    } catch (e) { toast((e as Error).message, "bad"); } finally { setBusy(null); }
  });
  const num = (key: keyof Criteria) => (e: React.ChangeEvent<HTMLInputElement>) => setCriteria((c) => ({ ...c, [key]: Number(e.target.value) || 0.1 }));

  const ranked = snapshot ? rank(snapshot.results) : [];
  const best = ranked[0];
  const tied = best ? ranked.filter((r) => r.final === best.final && r.over_budget === best.over_budget) : [];

  return (
    <Card className="stack">
      <div className="b-section-head">
        <h2 className="card-title">Score these against your family's needs</h2>
        <span className="b-label info">Rules model, explained below</span>
      </div>
      <p className="muted" style={{ fontSize: 13.5 }}>
        We start from your preferences. Change anything and score again. These scores are research aids, not a recommendation to buy.
      </p>
      <div className="b-quick" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))" }}>
        <Field label="Budget (₹ Cr)"><Input type="number" min={0.1} step={0.1} value={criteria.budget_cr} onChange={num("budget_cr")} /></Field>
        <Field label="Commute up to (km)"><Input type="number" min={0.5} step={0.5} value={criteria.commute_km} onChange={num("commute_km")} /></Field>
        <Field label="School within (km)"><Input type="number" min={0.5} step={0.5} value={criteria.school_km} disabled={!criteria.children} onChange={num("school_km")} /></Field>
        <Field label="Hospital within (km)"><Input type="number" min={0.5} step={0.5} value={criteria.hospital_km} onChange={num("hospital_km")} /></Field>
        <Field label="Metro within (km)"><Input type="number" min={0.5} step={0.5} value={criteria.transit_km} onChange={num("transit_km")} /></Field>
        <Field label="Mall within (km)"><Input type="number" min={0.5} step={0.5} value={criteria.mall_km} onChange={num("mall_km")} /></Field>
      </div>
      <div className="b-actions" style={{ gap: 18 }}>
        <Checkbox label="Schools matter for my children" checked={criteria.children} onChange={(e) => setCriteria((c) => ({ ...c, children: e.target.checked }))} />
        <Checkbox label="Prefer a directory-listed builder" checked={criteria.reputed_builder} onChange={(e) => setCriteria((c) => ({ ...c, reputed_builder: e.target.checked }))} />
      </div>
      <p className="fine">
        {workplace ? `Commute is measured to ${workplace.name || "your workplace"}, straight line from the project's area centre.` : "Add your workplace in your preferences to score the commute."}{" "}
        School, hospital and mall distances come from OpenStreetMap where they've been worked out. Missing ones lower the confidence.
      </p>
      <div className="b-actions">
        <Button tone="primary" busy={busy === "score"} onClick={run}>Score again</Button>
        <Button busy={busy === "pdf"} onClick={pdf} disabled={!snapshot}>Download as PDF</Button>
        <Button busy={busy === "save"} onClick={save} disabled={!snapshot}>Save comparison</Button>
      </div>
      {error !== null && <ErrorNote error={error} />}
      {busy === "score" && !snapshot && <Spinner label="Scoring" />}
      {snapshot && best && (
        <>
          {ranked.every((r) => r.over_budget) ? (
            <div className="b-callout warn"><p>Every project here starts above your budget. Check unit prices before you arrange visits.</p></div>
          ) : tied.length > 1 ? (
            <div className="b-callout"><p>No clear leader. {tied.map((r) => r.name).join(", ")} have the same score. Fill the gaps to separate them.</p></div>
          ) : (
            <div className="b-callout">
              <p><b>{best.name}</b> leads for now, with {best.final} out of 100 and {best.confidence}% confidence. {best.verdict}</p>
              {best.strengths.length > 0 && <p>It fits on {best.strengths.join(", ").toLowerCase()}.</p>}
              {best.tradeoffs.length > 0 && <p>Trade-offs to check: {best.tradeoffs.join(", ").toLowerCase()}.</p>}
              {best.missing.length > 0 && <p>Before a visit, confirm {best.missing.join(", ").toLowerCase()}, the actual unit price and the peak-hour commute.</p>}
            </div>
          )}
          <div className="b-results">
            {ranked.map((r) => (
              <div key={r.id} className={`b-result ${r === best && tied.length < 2 && !r.over_budget ? "lead" : ""}`}>
                <h3>{r.name}</h3>
                <span className="big">{r.final}<small style={{ fontSize: 14, fontWeight: 500 }}> / 100</small></span>
                <p>Fit {r.fit ?? "not scored"}{r.fit !== null ? " / 100" : ""} · confidence {r.confidence}%</p>
                <div className="b-bar"><i style={{ width: `${r.confidence}%` }} /></div>
                <p>{r.verdict}</p>
                <p><b>Fits:</b> {r.strengths.join(", ") || "Nothing confirmed yet"}</p>
                <p><b>Trade-offs:</b> {r.tradeoffs.join(", ") || "None in the fields we have"}</p>
                <p><b>Missing:</b> {r.missing.join(", ") || "Nothing"}</p>
              </div>
            ))}
          </div>
          <details className="b-details">
            <summary>How the scores work</summary>
            <div className="stack" style={{ paddingTop: 8 }}>
              <p className="muted" style={{ fontSize: 13.5 }}>
                Fit averages the factors that have evidence. Confidence weighs the quality of the evidence across every factor you asked for, and a missing factor counts as zero.
                The final score is fit times confidence, divided by 100, so it stays low until the gaps are filled. Evidence weights: published price 80%, OpenStreetMap distance 70%,
                builder directory flag 60%, the area's stored metro distance 50%, area-centre commute 35%. These are stated rules, not measured probabilities.
              </p>
              {ranked.map((r) => (
                <div key={r.id} className="table-wrap">
                  <table className="table">
                    <thead><tr><th>{r.name}</th><th>Value</th><th>Weight</th><th>Fit</th><th>Evidence</th><th>Source</th></tr></thead>
                    <tbody>
                      {r.factors.map((f) => (
                        <tr key={f.factor}><td>{f.factor}</td><td>{f.value}</td><td>{f.weight}</td><td>{f.points === null ? "Not scored" : Math.round(f.points)}</td>
                          <td>{Math.round(f.quality * 100)}%</td><td>{f.source}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ))}
              <p className="fine">Confirm unit prices, school admission, hospital facilities, peak-hour routes, approvals and legal documents before you decide.</p>
            </div>
          </details>
        </>
      )}
    </Card>
  );
}
