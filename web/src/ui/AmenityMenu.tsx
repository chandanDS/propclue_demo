// Pick which amenities the map shows at street level and which ones count in "Your fit".
// The order you pick them in is their weight: first counts most.
import { useEffect, useRef, useState } from "react";
import { AMENITIES, type Amenity } from "../lib/profile";
import { COLOURS } from "../map/layers";

export const POI_AMENITIES: Amenity[] = ["school", "hospital", "park", "mall", "office", "dining"];
const DOT: Partial<Record<Amenity, string>> = { ...COLOURS.poi, metro: COLOURS.metro, major_road: "#64748b" } as Partial<Record<Amenity, string>>;

interface Props {
  value: Amenity[];
  priorities: Amenity[];
  onChange: (next: Amenity[]) => void;
}

export function AmenityMenu({ value, priorities, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  const toggle = (key: Amenity) => onChange(value.includes(key) ? value.filter((k) => k !== key) : [...value, key]);
  const same = priorities.length > 0 && priorities.join() === value.join();
  return (
    <div className="layers" ref={box}>
      <button type="button" className="float-button" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21Z" /><circle cx="12" cy="9.5" r="2.5" /></svg>
        <span>Amenities{value.length ? ` · ${value.length}` : ""}</span>
      </button>
      {open && (
        <div className="layer-menu amenity-menu" role="dialog" aria-label="Amenities">
          <h3>Show and score</h3>
          <p className="menu-note">Picked amenities show on the map from street level, and score every home you select. The first you pick counts most.</p>
          {AMENITIES.map((m) => {
            const rank = value.indexOf(m.key);
            return (
              <button key={m.key} type="button" className={`amenity-row ${rank >= 0 ? "is-on" : ""}`} aria-pressed={rank >= 0} onClick={() => toggle(m.key)}>
                <span className="amenity-rank" style={{ ["--c" as string]: DOT[m.key] }}>{rank >= 0 ? rank + 1 : ""}</span>
                <span><b>{m.label}</b><small>{POI_AMENITIES.includes(m.key) ? m.hint : `${m.hint}. Scored, drawn by the metro and road layers`}</small></span>
              </button>
            );
          })}
          <div className="menu-actions">
            <a className="link-button" href={`/start?edit=1&next=${encodeURIComponent(window.location.pathname + window.location.search)}`}>Edit your preferences</a>
            {priorities.length > 0 && !same && <button type="button" className="link-button" onClick={() => onChange(priorities)}>Use my priorities</button>}
            {value.length > 0 && <button type="button" className="link-button" onClick={() => onChange([])}>Clear</button>}
          </div>
        </div>
      )}
    </div>
  );
}
