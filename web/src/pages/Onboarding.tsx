// First-visit questions. A buyer answers before the map opens, so the map, search and scores
// start from what they need. Every question can be skipped; answers can be changed later.
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { api, type SearchHit } from "../api";
import { rupees } from "../format";
import { AMENITIES, markOnboarding, useBuyerProfile, type Amenity, type BuyerProfile } from "../lib/profile";
import { Brand } from "../shell/AppShell";
import { Button, Checkbox, Chip } from "../ui/kit";

export const CITIES: [string, [number, number], number][] = [
  ["Bengaluru", [77.59, 12.97], 10.6], ["Mumbai", [72.88, 19.08], 10.4], ["Pune", [73.86, 18.52], 10.6],
  ["Hyderabad", [78.47, 17.4], 10.4], ["Ahmedabad", [72.57, 23.03], 10.6], ["Delhi NCR", [77.17, 28.6], 9.8],
  ["Dubai", [55.27, 25.2], 10.2], ["Abu Dhabi", [54.38, 24.45], 10.2], ["Sharjah", [55.42, 25.34], 10.6],
];

const BUDGETS: [string, number | undefined, number | undefined][] = [
  ["Under ₹50 L", undefined, 5e6], ["₹50 L to ₹1 Cr", 5e6, 1e7], ["₹1 Cr to ₹2 Cr", 1e7, 2e7],
  ["₹2 Cr to ₹4 Cr", 2e7, 4e7], ["Above ₹4 Cr", 4e7, undefined], ["Not sure yet", undefined, undefined],
];
const SIZES = ["1 BHK", "2 BHK", "3 BHK", "4 BHK or more", "Villa", "Plot"];
const TIMELINES = ["Ready to move in now", "Within 6 months", "In 1 to 2 years", "Flexible, under construction is fine"];
const HOUSEHOLD: [string, string][] = [["solo", "Just me"], ["couple", "A couple"], ["children", "Family with school-going children"],
  ["young_children", "Family with young children"], ["elders", "With elderly parents"], ["pets", "With pets"]];
const COMMUTES = [15, 30, 45, 60];

interface Step { key: string; title: string; lede: string }
const STEPS: Step[] = [
  { key: "purpose", title: "What brings you to PropClue?", lede: "We'll show investors different figures from people buying a home to live in." },
  { key: "city", title: "Which city are you looking in?", lede: "The map opens there." },
  { key: "budget", title: "What's your budget?", lede: "Projects outside it fade on the map." },
  { key: "configuration", title: "What size of home?", lede: "Pick the one you'd buy today." },
  { key: "timeline", title: "When do you want to move in?", lede: "This decides whether under-construction projects show first." },
  { key: "household", title: "Who's moving in?", lede: "Pick all that apply. It shapes what we weigh near a home." },
  { key: "workplace", title: "Where do you travel to most days?", lede: "Your office or your children's school. We'll show travel times from homes you look at." },
  { key: "priorities", title: "What should be close to home?", lede: "Pick up to five, most important first. Your score for each home uses them." },
  { key: "loan", title: "Will you need a home loan?", lede: "We'll show approved banks first when you do." },
];

function defaults(household: string[]): Amenity[] {
  const picks: Amenity[] = [];
  if (household.includes("children") || household.includes("young_children")) picks.push("school");
  if (household.includes("elders") || household.includes("young_children")) picks.push("hospital");
  picks.push("metro", "office");
  return [...new Set(picks)].slice(0, 5);
}

export default function Onboarding() {
  const { profile, save } = useBuyerProfile();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [i, setI] = useState(0);
  const [a, setA] = useState<BuyerProfile>(() => profile ?? { household: [], priorities: [], analytics: false });
  const [busy, setBusy] = useState(false);
  const step = STEPS[i];
  const last = i === STEPS.length - 1;
  const set = (patch: Partial<BuyerProfile>) => setA((x) => ({ ...x, ...patch }));

  useEffect(() => { if (profile && params.get("edit")) setA(profile); }, [profile, params]);
  // Suggest priorities from the household when the buyer reaches that step with none chosen.
  useEffect(() => {
    if (step.key === "priorities" && !(a.priorities?.length)) set({ priorities: defaults(a.household ?? []) });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step.key]);

  const finish = async () => {
    setBusy(true);
    try { await save({ ...a, completed_at: new Date().toISOString() }); } catch { /* kept in this browser */ }
    navigate(destination());
  };
  // Back to where the buyer came from (editing), or to the map on their city (first time).
  const destination = () => {
    const next = params.get("next");
    if (next && next.startsWith("/") && !next.startsWith("//")) return next;
    const city = CITIES.find(([name]) => name === a.city);
    return city ? `/map?city=${encodeURIComponent(city[0])}` : "/map";
  };
  const skipAll = () => {
    markOnboarding("skipped");
    navigate(params.get("edit") ? destination() : "/map");
  };
  const next = () => (last ? finish() : setI(i + 1));

  return (
    <div className="onboard">
      <header className="onboard-head">
        <Brand />
        <button type="button" className="link-button" onClick={skipAll}>{params.get("edit") ? "Cancel" : "Skip and open the map"}</button>
      </header>
      <div className="onboard-progress" aria-hidden="true"><i style={{ width: `${((i + 1) / STEPS.length) * 100}%` }} /></div>
      <main className="onboard-main">
        <p className="onboard-count">{params.get("edit") ? "Your preferences · " : ""}Question {i + 1} of {STEPS.length}</p>
        <h1>{step.title}</h1>
        <p className="onboard-lede">{step.lede}</p>
        <div className="onboard-body">
          {step.key === "purpose" && (
            <div className="options">
              {([["live", "A home to live in"], ["invest", "An investment"], ["both", "Both"], ["exploring", "Just exploring"]] as const).map(([k, label]) => (
                <Option key={k} on={a.purpose === k} onClick={() => { set({ purpose: k }); }}>{label}</Option>
              ))}
            </div>
          )}
          {step.key === "city" && (
            <div className="options">
              {CITIES.map(([name]) => <Option key={name} on={a.city === name} onClick={() => set({ city: name })}>{name}</Option>)}
            </div>
          )}
          {step.key === "budget" && (
            <div className="options">
              {BUDGETS.map(([label, min, max]) => (
                <Option key={label} on={a.budget?.min === min && a.budget?.max === max && !!a.budget}
                  onClick={() => set({ budget: { min, max } })}>{label}</Option>
              ))}
            </div>
          )}
          {step.key === "configuration" && (
            <div className="options">{SIZES.map((s) => <Option key={s} on={a.configuration === s} onClick={() => set({ configuration: s })}>{s}</Option>)}</div>
          )}
          {step.key === "timeline" && (
            <div className="options">{TIMELINES.map((s) => <Option key={s} on={a.timeline === s} onClick={() => set({ timeline: s })}>{s}</Option>)}</div>
          )}
          {step.key === "household" && (
            <div className="chips-row">
              {HOUSEHOLD.map(([k, label]) => {
                const on = a.household?.includes(k) ?? false;
                return <Chip key={k} on={on} onClick={() => set({ household: on ? a.household!.filter((x) => x !== k) : [...(a.household ?? []), k] })}>{label}</Chip>;
              })}
            </div>
          )}
          {step.key === "workplace" && <Workplace value={a} onChange={set} />}
          {step.key === "priorities" && (
            <div className="priority-list">
              {AMENITIES.map((m) => {
                const rank = a.priorities?.indexOf(m.key) ?? -1;
                const on = rank >= 0;
                return (
                  <button key={m.key} type="button" className={`priority ${on ? "is-on" : ""}`} aria-pressed={on}
                    disabled={!on && (a.priorities?.length ?? 0) >= 5}
                    onClick={() => set({ priorities: on ? a.priorities!.filter((x) => x !== m.key) : [...(a.priorities ?? []), m.key] })}>
                    <span className="rank">{on ? rank + 1 : ""}</span>
                    <span><b>{m.label}</b><small>{m.hint}</small></span>
                  </button>
                );
              })}
            </div>
          )}
          {step.key === "loan" && (
            <>
              <div className="options">
                {([["yes", "Yes"], ["no", "No"], ["unsure", "Not sure yet"]] as const).map(([k, label]) => (
                  <Option key={k} on={a.loan === k} onClick={() => set({ loan: k })}>{label}</Option>
                ))}
              </div>
              <Checkbox label="Help improve PropClue" hint="Lets us count which areas and projects people look at. You can change this in Privacy."
                checked={!!a.analytics} onChange={(e) => set({ analytics: e.target.checked })} />
            </>
          )}
        </div>
        <div className="onboard-actions">
          {i > 0 ? <Button tone="ghost" onClick={() => setI(i - 1)}>Back</Button> : <span />}
          <div className="head-actions">
            {!last && <Button tone="ghost" onClick={() => setI(i + 1)}>Skip</Button>}
            <Button tone="primary" size="lg" busy={busy} onClick={next}>{last ? (params.get("edit") ? "Save my answers" : "Show my map") : "Next"}</Button>
          </div>
        </div>
      </main>
    </div>
  );
}

function Option({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return <button type="button" className={`option ${on ? "is-on" : ""}`} aria-pressed={on} onClick={onClick}>{children}</button>;
}

function Workplace({ value, onChange }: { value: BuyerProfile; onChange: (p: Partial<BuyerProfile>) => void }) {
  const [text, setText] = useState(value.workplace?.name ?? "");
  const [q, setQ] = useState("");
  useEffect(() => { const t = setTimeout(() => setQ(text.trim()), 200); return () => clearTimeout(t); }, [text]);
  const results = useQuery({ queryKey: ["search", q], queryFn: () => api.search(q), enabled: q.length >= 2 && q !== value.workplace?.name });
  const hits = useMemo(() => (results.data ?? []).filter((h: SearchHit) => h.lat != null && h.lon != null).slice(0, 6), [results.data]);
  return (
    <div className="workplace">
      <input className="input" placeholder="A locality, ward or project, for example Whitefield" value={text}
        onChange={(e) => { setText(e.target.value); if (value.workplace) onChange({ workplace: null }); }} aria-label="Where you travel to" />
      {!value.workplace && hits.length > 0 && (
        <ul className="results static">
          {hits.map((h) => (
            <li key={h.id} onClick={() => { onChange({ workplace: { name: h.name, lat: h.lat!, lon: h.lon! } }); setText(h.name); }}>
              <span className="r-name">{h.name}</span><span className="r-hint">{h.hint}</span>
            </li>
          ))}
        </ul>
      )}
      {value.workplace && (
        <>
          <p className="fine">Longest daily travel you'd accept:</p>
          <div className="chips-row">
            {COMMUTES.map((m) => <Chip key={m} on={value.commute_minutes === m} onClick={() => onChange({ commute_minutes: m })}>{m} min</Chip>)}
          </div>
        </>
      )}
    </div>
  );
}

export function budgetText(p: BuyerProfile | null | undefined): string | null {
  const b = p?.budget;
  if (!b || (b.min == null && b.max == null)) return null;
  if (b.min != null && b.max != null) return `${rupees(b.min)} to ${rupees(b.max)}`;
  return b.max != null ? `Under ${rupees(b.max)}` : `Above ${rupees(b.min!)}`;
}
