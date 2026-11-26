// The buyer's own score for a home: how close the things they care about are.
// Plain and explainable on purpose. Each chosen amenity scores 100 at or under its "close"
// distance, 0 at or beyond its "far" distance, and falls in a straight line between. Weights
// follow the buyer's order: the first choice counts 5, the next 4, and so on. The result is
// derived from OpenStreetMap distances, never a measured fact, and the UI says so.
import type { Amenity } from "./profile";

export const DISTANCE_RULES: Record<Amenity, { close: number; far: number; label: string }> = {
  school: { close: 0.5, far: 3, label: "School" },
  hospital: { close: 1, far: 5, label: "Hospital" },
  metro: { close: 0.5, far: 3, label: "Metro station" },
  office: { close: 1, far: 10, label: "Office or tech park" },
  mall: { close: 1, far: 6, label: "Mall" },
  dining: { close: 0.3, far: 2, label: "Places to eat" },
  park: { close: 0.5, far: 2.5, label: "Park" },
  major_road: { close: 0.3, far: 3, label: "Main road" },
};

export interface Nearest { km: number; minutes?: number; name?: string }

export interface ScorePart { amenity: Amenity; label: string; weight: number; points: number | null; km: number | null; name?: string }

export interface HomeScore { score: number | null; parts: ScorePart[]; missing: Amenity[] }

export function pointsFor(amenity: Amenity, km: number): number {
  const { close, far } = DISTANCE_RULES[amenity];
  if (km <= close) return 100;
  if (km >= far) return 0;
  return Math.round(100 * (far - km) / (far - close));
}

/** Score a home from its nearest places. `nearest` keys match Amenity. */
export function scoreHome(nearest: Partial<Record<Amenity, Nearest | null>>, priorities: Amenity[]): HomeScore {
  const chosen = priorities.length ? priorities : (["school", "hospital", "metro"] as Amenity[]);
  const parts: ScorePart[] = chosen.map((amenity, i) => {
    const near = nearest[amenity];
    const weight = Math.max(1, 5 - i);
    return { amenity, label: DISTANCE_RULES[amenity].label, weight, km: near ? near.km : null, name: near?.name,
      points: near ? pointsFor(amenity, near.km) : null };
  });
  const known = parts.filter((p) => p.points !== null);
  const total = known.reduce((s, p) => s + p.weight, 0);
  const score = total ? Math.round(known.reduce((s, p) => s + (p.points as number) * p.weight, 0) / total) : null;
  return { score, parts, missing: parts.filter((p) => p.points === null).map((p) => p.amenity) };
}

export function scoreWord(score: number | null): string {
  if (score === null) return "Not enough data";
  if (score >= 80) return "Great fit";
  if (score >= 60) return "Good fit";
  if (score >= 40) return "Fair fit";
  return "Weak fit";
}
