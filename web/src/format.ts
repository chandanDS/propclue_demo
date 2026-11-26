// Formatting for figures shown on the map and in panels. Indian grouping for rupees.

const inr = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });

export function rupees(value: number): string {
  if (value >= 1e7) return `₹${(value / 1e7).toFixed(value >= 1e8 ? 0 : 2).replace(/\.?0+$/, "")} Cr`;
  if (value >= 1e5) return `₹${(value / 1e5).toFixed(1).replace(/\.0$/, "")} L`;
  return `₹${inr.format(value)}`;
}

export function priceRange(min: number | null | undefined, max: number | null | undefined): string | null {
  if (min && max && min !== max) return `${rupees(min)} to ${rupees(max)}`;
  if (min || max) return rupees((min || max) as number);
  return null;
}

export function count(value: number): string {
  return inr.format(value);
}

export function km(value: number): string {
  return value < 1 ? `${Math.round(value * 1000)} m` : `${value.toFixed(1)} km`;
}

const STATUS: Record<string, string> = {
  under_construction: "Under construction",
  ready_to_move: "Ready to move",
  new_launch: "New launch",
  completed: "Completed",
  open: "Open",
  planned: "Planned",
};

export function words(value: string): string {
  return STATUS[value] ?? value.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

/** Turn any field value into display text. Returns null when there is nothing to show. */
const PERCENT = new Set(["rental_yield", "price_trend_6m"]);

export function fieldText(type: string, value: unknown, key = ""): string | null {
  if (value === null || value === undefined || value === "") return null;
  if (PERCENT.has(key) && typeof value === "number") return `${value > 0 && key === "price_trend_6m" ? "+" : ""}${value}%`;
  if (Array.isArray(value)) return value.length ? value.map(String).join(", ") : null;
  if (typeof value === "object") {
    const v = value as Record<string, unknown>;
    if (typeof v.lat === "number" && typeof v.lon === "number") return `${v.lat.toFixed(4)}, ${v.lon.toFixed(4)}`;
    return null;
  }
  if (type === "money" && typeof value === "number") return rupees(value);
  if (type === "number" && typeof value === "number") return Number.isInteger(value) ? count(value) : String(Math.round(value * 100) / 100);
  if (type === "point" || type === "geometry") return "On the map";
  if (typeof value === "string" && /^https?:\/\//.test(value)) return "Link";
  return typeof value === "string" ? words(value) : String(value);
}

export const LEVEL_NAME: Record<string, string> = {
  country: "Country", state: "State", district: "District", corporation: "City corporation", ward: "Ward",
  locality: "Locality", project: "Project",
};
