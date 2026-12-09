import { useEffect, useRef, useState } from "react";
import { BASEMAPS, COLOURS, PRICE_COLOURS, type Basemap, type CityPrices, type LayerGroup } from "../map/layers";
import { rupees } from "../format";

interface Props {
  basemap: Basemap;
  visible: Record<LayerGroup, boolean>;
  buildings3d: boolean;
  onBasemap: (b: Basemap) => void;
  onToggle: (g: LayerGroup) => void;
  onBuildings: (on: boolean) => void;
}

const LAYERS: [LayerGroup, string, string][] = [
  ["boundaries", "Boundaries", "States, districts, and Bengaluru's corporations and wards"],
  ["localities", "Localities", "Coloured by price per sq ft"],
  ["projects", "Projects", "Name labels from zoom 8"],
  ["metro", "Metro", "Lines in their colours. Pick a station to light up its line"],
];

export function LayerMenu({ basemap, visible, buildings3d, onBasemap, onToggle, onBuildings }: Props) {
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

  return (
    <div className="layers" ref={box}>
      <button type="button" className="float-button" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 3 9 5-9 5-9-5 9-5Z" /><path d="m3 13 9 5 9-5" /></svg>
        <span>Layers</span>
      </button>
      {open && (
        <div className="layer-menu" role="dialog" aria-label="Map layers">
          <h3>Map</h3>
          <div className="segmented" role="radiogroup" aria-label="Basemap">
            {(Object.keys(BASEMAPS) as Basemap[]).map((b) => (
              <button key={b} type="button" role="radio" aria-checked={basemap === b} onClick={() => onBasemap(b)}>{BASEMAPS[b].label}</button>
            ))}
          </div>
          <h3>Show</h3>
          {LAYERS.map(([key, label, hint]) => (
            <label key={key} className="toggle">
              <input type="checkbox" checked={visible[key]} onChange={() => onToggle(key)} />
              <span><b>{label}</b><small>{hint}</small></span>
            </label>
          ))}
          <label className="toggle">
            <input type="checkbox" checked={buildings3d} onChange={(e) => onBuildings(e.target.checked)} />
            <span><b>3D at street level</b><small>Buildings rise and the map tilts when you zoom in close. Right-drag to turn</small></span>
          </label>
        </div>
      )}
    </div>
  );
}

const AMENITY_LABEL: Record<string, string> = { school: "Schools", hospital: "Hospitals", mall: "Malls", office: "Offices", dining: "Places to eat", park: "Parks" };

/** prices: the city in view and its range of rates, when the map is over a city with prices. */
export function Legend({ visible, amenities, prices }: { visible: Record<LayerGroup, boolean>; amenities: string[];
  prices?: { city: string; range: CityPrices } | null }) {
  if (!visible.localities && !amenities.length) return null;
  return (
    <div className="legend" aria-label="Legend">
      {visible.localities && (
        <>
          <span className="legend-title">Price per sq ft{prices ? `, ${prices.city}` : ""}</span>
          <div className="ramp">{PRICE_COLOURS.map((c) => <i key={c} style={{ background: c }} />)}</div>
          <div className="ramp-ends">{prices
            ? <><span>{rupees(prices.range.min)}</span><span>{rupees(prices.range.max)}</span></>
            : <><span>Lower for its city</span><span>Higher</span></>}</div>
          <span className="legend-note"><i style={{ background: COLOURS.missing }} /> Not available · prices are generated estimates</span>
        </>
      )}
      {amenities.length > 0 && (
        <div className="legend-amenities">
          {amenities.map((a) => <span key={a}><i style={{ background: COLOURS.poi[a] }} />{AMENITY_LABEL[a]}</span>)}
          <small>Shown from street level</small>
        </div>
      )}
    </div>
  );
}
