// Small pieces shared by the builder, partner and admin pages.
import type { ReactNode } from "react";
import { Badge } from "../../../ui/kit";

export function Kpi({ label, value, note, tag, tone }: {
  label: string; value: ReactNode; note?: ReactNode; tag?: string; tone?: "good" | "warn" | "bad" | "accent";
}) {
  return (
    <div className={`bw-kpi ${tone ? `is-${tone}` : ""}`}>
      <div className="bw-kpi-label"><span>{label}</span>{tag && <Badge tone={tag === "Simulated" || tag === "Sample" || tag === "Generated" ? "gen" : "neutral"}>{tag}</Badge>}</div>
      <b>{value}</b>
      {note && <small>{note}</small>}
    </div>
  );
}

export function KpiRow({ children }: { children: ReactNode }) {
  return <div className="bw-kpis">{children}</div>;
}

/** A plain line that says where figures come from. Use for every sample, simulated or generated figure. */
export function SourceNote({ kind, children }: { kind: "Sample" | "Simulated" | "Generated" | "Live"; children: ReactNode }) {
  return (
    <p className="bw-note">
      <Badge tone={kind === "Live" ? "info" : "gen"}>{kind}</Badge>
      <span>{children}</span>
    </p>
  );
}

export function Segmented<T extends string>({ options, value, onChange, label }: {
  options: [T, string][]; value: T; onChange: (v: T) => void; label: string;
}) {
  return (
    <div className="bw-seg" role="radiogroup" aria-label={label}>
      {options.map(([key, text]) => (
        <button key={key} type="button" role="radio" aria-checked={value === key} className={value === key ? "is-on" : ""}
          onClick={() => onChange(key)}>{text}</button>
      ))}
    </div>
  );
}

/** Horizontal share bars for a mix of counts, in a fixed order. */
/** `of` is the base for the shares when it isn't the sum, for example when a buyer wants several things. */
export function MixBars({ counts, order, top, of }: { counts: Record<string, number>; order: string[]; top?: number; of?: number }) {
  const total = of ?? Object.values(counts).reduce((a, b) => a + b, 0);
  let rows = order.filter((k) => counts[k]).map((k) => [k, counts[k]] as [string, number]);
  if (top) rows = rows.sort((a, b) => b[1] - a[1]).slice(0, top);
  if (!total || !rows.length) return <p className="muted small">Nothing to show for these filters.</p>;
  return (
    <div className="bw-mix">
      {rows.map(([k, v]) => (
        <div key={k} className="bw-mix-row">
          <span>{k}</span>
          <div className="bw-mix-bar"><i style={{ width: `${Math.min(100, (v / total) * 100)}%` }} /></div>
          <b>{Math.round((v / total) * 100)}%</b>
        </div>
      ))}
    </div>
  );
}

export function Bars({ values, label }: { values: number[]; label: string }) {
  const peak = Math.max(0, ...values) || 1;
  return (
    <div className="bw-bars" role="img" aria-label={label}>
      {values.map((v, i) => <i key={i} style={{ height: `${Math.max(6, (v / peak) * 100)}%` }} title={String(v)} />)}
    </div>
  );
}

export function Meter({ pct }: { pct: number }) {
  const tone = pct >= 80 ? "good" : pct >= 50 ? "warn" : "bad";
  return (
    <div className={`bw-meter is-${tone}`} role="meter" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
      <div><i style={{ width: `${pct}%` }} /></div><span>{pct}%</span>
    </div>
  );
}

export function when(value: string | null | undefined, withTime = true): string {
  if (!value) return "Not set";
  const d = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(value) || value.length <= 10 ? value : value + "Z");
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString("en-IN", withTime && value.length > 10 ? { dateStyle: "medium", timeStyle: "short" } : { dateStyle: "medium" });
}

export function initials(name: string): string {
  return name.replace("(sample)", "").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString("en-IN")} ${n === 1 ? one : many}`;
}

/** Turn a local date and time input pair into an ISO string, or null. */
export function localIso(dateValue: string, timeValue: string): string | null {
  if (!dateValue) return null;
  return `${dateValue}T${timeValue || "10:00"}:00`;
}
