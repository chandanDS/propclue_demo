// "Your fit" for whatever is selected: how close the amenities you picked are, as a score with
// its working shown. Also hands the map dashed lines to each nearest place.
import { useEffect, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { km } from "../format";
import type { Amenity } from "../lib/profile";
import { DISTANCE_RULES, scoreHome, scoreWord } from "../lib/score";
import { COLOURS } from "../map/layers";

const COLOUR: Record<Amenity, string> = { ...COLOURS.poi, metro: COLOURS.metro, major_road: "#64748b" } as Record<Amenity, string>;

interface Props {
  lat: number;
  lon: number;
  amenities: Amenity[];
  onLinks: (fc: GeoJSON.FeatureCollection | null) => void;
  workplace?: { name: string; lat: number; lon: number } | null;
}

function straightKm(a: [number, number], b: [number, number]): number {
  const r = Math.PI / 180;
  const x = (b[0] - a[0]) * r * Math.cos(((a[1] + b[1]) / 2) * r);
  const y = (b[1] - a[1]) * r;
  return Math.sqrt(x * x + y * y) * 6371;
}

export function Fit({ lat, lon, amenities, onLinks, workplace }: Props) {
  const q = useQuery({ queryKey: ["nearest", lat.toFixed(4), lon.toFixed(4)], queryFn: () => api.nearest(lat, lon), staleTime: 10 * 60_000 });
  const result = useMemo(() => (q.data ? scoreHome(q.data.nearest as never, amenities) : null), [q.data, amenities]);

  useEffect(() => {
    if (!q.data) { onLinks(null); return; }
    const features: GeoJSON.Feature[] = [];
    for (const a of amenities) {
      const near = q.data.nearest[a];
      if (!near || near.lat == null || near.lon == null) continue;
      const colour = COLOUR[a];
      features.push({ type: "Feature", properties: { colour }, geometry: { type: "LineString", coordinates: [[lon, lat], [near.lon, near.lat]] } });
      features.push({ type: "Feature", properties: { colour, label: `${near.name} · ${km(near.km)}` }, geometry: { type: "Point", coordinates: [near.lon, near.lat] } });
    }
    onLinks({ type: "FeatureCollection", features });
  }, [q.data, amenities, lat, lon, onLinks]);
  useEffect(() => () => onLinks(null), [onLinks]);

  if (!amenities.length) {
    return (
      <section className="fit">
        <h3>Your fit</h3>
        <p className="fine">Pick amenities in the Amenities menu to score this place for what matters to you.</p>
      </section>
    );
  }
  if (q.isPending) return <section className="fit"><h3>Your fit</h3><div className="skeleton small" /></section>;
  if (q.isError || !result) return <section className="fit"><h3>Your fit</h3><p className="fine">We couldn't work out what's nearby just now.</p></section>;

  const commute = workplace ? straightKm([lon, lat], [workplace.lon, workplace.lat]) : null;
  const tone = result.score == null ? "na" : result.score >= 70 ? "good" : result.score >= 45 ? "mid" : "low";
  return (
    <section className="fit">
      <h3>Your fit</h3>
      <div className="fit-head">
        <div className={`fit-score fit-${tone}`} aria-label={`Score ${result.score ?? "not available"} out of 100`}>
          <b>{result.score ?? "n/a"}</b><small>/100</small>
        </div>
        <div>
          <b>{scoreWord(result.score)}</b>
          <p className="fine">From straight-line distance to the nearest of each amenity you picked, weighted by your order.</p>
        </div>
      </div>
      <ul className="fit-parts">
        {result.parts.map((part) => (
          <li key={part.amenity}>
            <span className="fit-dot" style={{ background: COLOUR[part.amenity] }} aria-hidden="true" />
            <span className="fit-label">{part.label}<small>{part.name ? `${part.name} · ${km(part.km!)}` : "None loaded nearby"}</small></span>
            <span className="fit-bar" aria-hidden="true"><i style={{ width: `${part.points ?? 0}%`, background: COLOUR[part.amenity] }} /></span>
            <span className="fit-points">{part.points ?? "n/a"}</span>
          </li>
        ))}
      </ul>
      <p className="fine">Full points within {result.parts.map((p) => `${km(DISTANCE_RULES[p.amenity].close)} for ${p.label.toLowerCase()}`).slice(0, 2).join(", ")}; none beyond {km(DISTANCE_RULES[result.parts[0].amenity].far)} for the first. Derived from OpenStreetMap, not measured travel.</p>
      {q.data && Object.keys(q.data.within_1km).length > 0 && (
        <p className="within">Within 1 km: {Object.entries(q.data.within_1km).map(([k, n]) => `${n} ${k === "dining" ? "places to eat" : k === "office" ? "offices" : `${k}s`}`).join(", ")}</p>
      )}
      {workplace && commute != null && (
        <p className="within">To {workplace.name}: {km(commute)} in a straight line, about {Math.max(1, Math.round(commute * 1.35 / 22 * 60))} min by road at city speeds.</p>
      )}
    </section>
  );
}
