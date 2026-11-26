// Search filters: one model, kept in the URL, drawn as a sidebar on a wide screen and as a
// bottom sheet on a phone. The filters are the Streamlit catalogue's, plus possession.
import { useId, type ReactNode } from "react";
import { rupees } from "../../../format";
import { Checkbox, Chip, Select } from "../../../ui/kit";
import type { City } from "./data";

export interface Filters {
  city: string; areas: string[]; budget: string; size: string; statuses: string[]; types: string[];
  possession: string; builders: string[]; docs: string[]; unpriced: boolean; fav: boolean;
}
export interface Facets {
  areas: [string, string][]; types: [string, string][]; statuses: [string, string][]; builders: [string, string][];
  sizes: string[]; possession: string[];
}

export const EMPTY: Filters = { city: "", areas: [], budget: "", size: "", statuses: [], types: [], possession: "", builders: [], docs: [], unpriced: true, fav: false };
export const BUDGETS: [string, string][] = [["", "Any budget"], ["-10000000", "Under ₹1 Cr"], ["10000000-20000000", "₹1 Cr to ₹2 Cr"],
  ["20000000-30000000", "₹2 Cr to ₹3 Cr"], ["30000000-50000000", "₹3 Cr to ₹5 Cr"], ["50000000-", "Above ₹5 Cr"]];
export const DOCS: [string, string][] = [["rera", "RERA reference"], ["brochure", "Brochure"], ["floor_plan", "Floor plan"]];
const URL_KEYS = ["city", "area", "budget", "size", "statuses", "types", "poss", "builders", "docs", "unpriced", "fav"];

const list = (v: string | null) => (v ? v.split(",").filter(Boolean) : []);

export function readFilters(p: URLSearchParams): Filters {
  return {
    city: p.get("city") ?? "", areas: list(p.get("area")), budget: p.get("budget") ?? "", size: p.get("size") ?? "",
    statuses: list(p.get("statuses")), types: list(p.get("types")), possession: p.get("poss") ?? "", builders: list(p.get("builders")),
    docs: list(p.get("docs")), unpriced: p.get("unpriced") !== "0", fav: p.get("fav") === "1",
  };
}

export function writeFilters(p: URLSearchParams, f: Filters): URLSearchParams {
  URL_KEYS.forEach((k) => p.delete(k));
  const set = (k: string, v: string | string[]) => { const s = Array.isArray(v) ? v.join(",") : v; if (s) p.set(k, s); };
  set("city", f.city); set("area", f.areas); set("budget", f.budget); set("size", f.size); set("statuses", f.statuses);
  set("types", f.types); set("poss", f.possession); set("builders", f.builders); set("docs", f.docs);
  if (!f.unpriced) p.set("unpriced", "0");
  if (f.fav) p.set("fav", "1");
  return p;
}

export function hasFilters(p: URLSearchParams): boolean {
  return URL_KEYS.some((k) => p.has(k));
}

export function budgetLabel(value: string, own?: string): string {
  const known = BUDGETS.find(([v]) => v === value);
  if (known) return known[1];
  const [lo, hi] = value.split("-").map(Number);
  const label = lo && hi ? `${rupees(lo)} to ${rupees(hi)}` : hi ? `Under ${rupees(hi)}` : `Above ${rupees(lo)}`;
  return value === own ? `Your budget: ${label}` : label;
}

export function possessionLabel(value: string): string {
  return value === "ready" ? "Ready to move" : `Ready by ${value}`;
}

/** Each active filter as a removable chip: [key, label, the filters without it]. */
export function activeChips(f: Filters, facets: Facets | undefined, cities: City[]): [string, string, Filters][] {
  const name = (pairs: [string, string][] | undefined, v: string) => pairs?.find(([k]) => k === v)?.[1] ?? v;
  const out: [string, string, Filters][] = [];
  if (f.city) out.push(["city", cities.find((c) => c.slug === f.city)?.name ?? f.city, { ...f, city: "", areas: [] }]);
  f.areas.forEach((a) => out.push([`area-${a}`, name(facets?.areas, a), { ...f, areas: f.areas.filter((x) => x !== a) }]));
  if (f.budget) out.push(["budget", budgetLabel(f.budget), { ...f, budget: "" }]);
  if (f.size) out.push(["size", f.size, { ...f, size: "" }]);
  f.statuses.forEach((s) => out.push([`status-${s}`, name(facets?.statuses, s), { ...f, statuses: f.statuses.filter((x) => x !== s) }]));
  f.types.forEach((s) => out.push([`type-${s}`, name(facets?.types, s), { ...f, types: f.types.filter((x) => x !== s) }]));
  if (f.possession) out.push(["poss", possessionLabel(f.possession), { ...f, possession: "" }]);
  f.builders.forEach((b) => out.push([`builder-${b}`, b, { ...f, builders: f.builders.filter((x) => x !== b) }]));
  f.docs.forEach((d) => out.push([`doc-${d}`, `Has ${name(DOCS, d).toLowerCase()}`, { ...f, docs: f.docs.filter((x) => x !== d) }]));
  if (!f.unpriced) out.push(["unpriced", "Priced only", { ...f, unpriced: true }]);
  if (f.fav) out.push(["fav", "Favourites only", { ...f, fav: false }]);
  return out;
}

/** Filters other than the city, which is a scope more than a filter. */
export function activeCount(f: Filters): number {
  return f.areas.length + Number(!!f.budget) + Number(!!f.size) + f.statuses.length + f.types.length + Number(!!f.possession)
    + f.builders.length + f.docs.length + Number(!f.unpriced) + Number(f.fav);
}

function Group({ title, active, onClear, children, open = true }: { title: string; active: number; onClear: () => void; children: ReactNode; open?: boolean }) {
  return (
    <details className="b-fgroup" open={open || active > 0}>
      <summary>
        <span>{title}{active > 0 && <em>{active}</em>}</span>
        {active > 0 && <button type="button" className="b-fclear" onClick={(e) => { e.preventDefault(); onClear(); }}>Clear</button>}
      </summary>
      <div className="b-fgroup-body">{children}</div>
    </details>
  );
}

function toggle(values: string[], v: string): string[] {
  return values.includes(v) ? values.filter((x) => x !== v) : [...values, v];
}

function CheckList({ options, on, change }: { options: [string, string][]; on: string[]; change: (next: string[]) => void }) {
  return (
    <div className="b-checklist">
      {options.map(([value, label]) => (
        <label key={value} className="b-checkrow">
          <input type="checkbox" checked={on.includes(value)} onChange={() => change(toggle(on, value))} />
          <span>{label}</span>
        </label>
      ))}
    </div>
  );
}

export function FilterPanel({ value, onChange, facets, cities, budgets, isBuyer, favourites }: {
  value: Filters; onChange: (f: Filters) => void; facets: Facets | undefined; cities: City[]; budgets: [string, string][];
  isBuyer: boolean; favourites: number;
}) {
  const set = (patch: Partial<Filters>) => onChange({ ...value, ...patch });
  const radio = useId();
  const sizes = [...new Set([...(facets?.sizes ?? []), "4 BHK or more", "Plot"])];
  return (
    <div className="b-fpanel">
      <Group title="City" active={value.city ? 1 : 0} onClear={() => set({ city: "", areas: [] })}>
        <Select aria-label="City" value={value.city} onChange={(e) => set({ city: e.target.value, areas: [] })}
          options={[["", "All cities"], ...cities.map((c) => [c.slug, `${c.name} (${c.projects})`] as [string, string])]} />
      </Group>
      <Group title="Budget" active={(value.budget ? 1 : 0) + (value.unpriced ? 0 : 1)} onClear={() => set({ budget: "", unpriced: true })}>
        <div className="b-radios">
          {budgets.map(([v, label]) => (
            <label key={v || "any"} className="b-checkrow">
              <input type="radio" name={radio} checked={value.budget === v} onChange={() => set({ budget: v })} /><span>{label}</span>
            </label>
          ))}
        </div>
        <Checkbox label="Include projects without a listed price" checked={value.unpriced} onChange={(e) => set({ unpriced: e.target.checked })} />
      </Group>
      <Group title="Size" active={value.size ? 1 : 0} onClear={() => set({ size: "" })}>
        <div className="chips-row">{sizes.map((s) => <Chip key={s} on={value.size === s} onClick={() => set({ size: value.size === s ? "" : s })}>{s}</Chip>)}</div>
      </Group>
      <Group title="Status" active={value.statuses.length + value.types.length} onClear={() => set({ statuses: [], types: [] })}>
        <div className="chips-row">{(facets?.statuses ?? []).map(([v, l]) => <Chip key={v} on={value.statuses.includes(v)} onClick={() => set({ statuses: toggle(value.statuses, v) })}>{l}</Chip>)}</div>
        {(facets?.types.length ?? 0) > 1 && (
          <div className="chips-row">{facets!.types.map(([v, l]) => <Chip key={v} on={value.types.includes(v)} onClick={() => set({ types: toggle(value.types, v) })}>{l}</Chip>)}</div>
        )}
      </Group>
      <Group title="Possession" active={value.possession ? 1 : 0} onClear={() => set({ possession: "" })}>
        <div className="chips-row">
          {["ready", ...(facets?.possession ?? [])].map((p) => (
            <Chip key={p} on={value.possession === p} onClick={() => set({ possession: value.possession === p ? "" : p })}>{possessionLabel(p)}</Chip>
          ))}
        </div>
      </Group>
      <Group title="Builder" active={value.builders.length} onClear={() => set({ builders: [] })} open={false}>
        <CheckList options={facets?.builders ?? []} on={value.builders} change={(builders) => set({ builders })} />
      </Group>
      <Group title="Locality" active={value.areas.length} onClear={() => set({ areas: [] })} open={false}>
        <CheckList options={facets?.areas ?? []} on={value.areas} change={(areas) => set({ areas })} />
      </Group>
      <Group title="Documents" active={value.docs.length} onClear={() => set({ docs: [] })}>
        <div className="chips-row">{DOCS.map(([v, l]) => <Chip key={v} on={value.docs.includes(v)} onClick={() => set({ docs: toggle(value.docs, v) })}>{l}</Chip>)}</div>
      </Group>
      {isBuyer && (
        <Group title="Favourites" active={value.fav ? 1 : 0} onClear={() => set({ fav: false })}>
          <Checkbox label={`Favourites only (${favourites})`} checked={value.fav} onChange={(e) => set({ fav: e.target.checked })} />
        </Group>
      )}
    </div>
  );
}
