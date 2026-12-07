const LABELS: Record<string, string> = {
  name: "Project name", type: "Project type", rera: "RERA number", land_acres: "Land area (acres)",
  units_total: "Total units", units: "Units and prices", banks: "Approved banks", featured: "Featured project",
  maintenance: "Maintenance charges", video_url: "Video URL", tour_url: "Virtual tour URL",
};

export const reviewLabel = (key: string) => LABELS[key] ?? key.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());

/** Render stored project details as fields and lists, including unknown future fields. */
export function ReviewValue({ value }: { value: unknown }) {
  if (value == null || value === "" || Array.isArray(value) && !value.length ||
    typeof value === "object" && !Object.keys(value).length) return <span className="muted">Not provided</span>;
  if (Array.isArray(value)) return <ul className="review-value-list">{value.map((item, i) =>
    <li key={i}><ReviewValue value={item} /></li>)}</ul>;
  if (typeof value === "object") return <dl className="review-value-fields">{Object.entries(value).map(([key, item]) =>
    <div key={key}><dt>{reviewLabel(key)}</dt><dd><ReviewValue value={item} /></dd></div>)}</dl>;
  if (typeof value === "boolean") return <span>{value ? "Yes" : "No"}</span>;
  return <span className="review-value-text">{typeof value === "number" ? value.toLocaleString("en-IN") : String(value)}</span>;
}
