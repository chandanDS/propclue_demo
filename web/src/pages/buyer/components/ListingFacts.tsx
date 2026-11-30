import { priceRange } from "../../../format";
import { when, type ListingCard } from "./data";
import "./ListingFacts.css";

type Source = Pick<ListingCard, "listing_source" | "builder_claimed" | "approved_at">;

export function ListingSource({ listing }: { listing: Source }) {
  const builder = listing.listing_source === "builder";
  return <p className="listing-source" title={builder ? "Details supplied by the builder and reviewed by PropClue before publication."
    : listing.builder_claimed ? "A builder has claimed this project. Catalogue details remain visible until an approved update is published."
      : "Catalogue information. No builder account has confirmed responsibility for maintaining these details."}>
    <span className={`badge badge-${builder ? "good" : "neutral"}`}>{builder ? "Builder details" : "Catalogue details"}</span>
    <small>{builder && listing.approved_at ? `Reviewed ${when(listing.approved_at)}` : listing.builder_claimed ? "Awaiting an approved builder update" : "Not maintained by a confirmed builder"}</small>
  </p>;
}

export function ListingUnits({ units, compact = false, showPrice = true }: { units: ListingCard["unit_types"]; compact?: boolean; showPrice?: boolean }) {
  if (!units?.length) return null;
  if (compact) return <ul className="listing-unit-summary">{units.map((unit, i) => <li key={i}>
    <b>{unit.Configuration || "Unit"}</b>{unit["Carpet area (sq ft)"] != null && <> · {unit["Carpet area (sq ft)"]} sq ft</>}
    {showPrice && unit["Price from (₹ L)"] != null && <> · {priceRange(Number(unit["Price from (₹ L)"]) * 100000, null)}</>}
    {unit["Units available"] != null && <> · {unit["Units available"]} available</>}
  </li>)}</ul>;
  return <section className="stack tight"><h3>{showPrice ? "Units and prices" : "Unit options"}</h3><div className="table-wrap"><table className="table">
    <thead><tr><th>Configuration</th><th>Carpet area</th>{showPrice && <th>Price from</th>}<th>Available units</th></tr></thead>
    <tbody>{units.map((unit, i) => <tr key={i}><td>{unit.Configuration || "Not provided"}</td>
      <td>{unit["Carpet area (sq ft)"] != null ? `${unit["Carpet area (sq ft)"]} sq ft` : "Not provided"}</td>
      {showPrice && <td>{unit["Price from (₹ L)"] != null ? priceRange(Number(unit["Price from (₹ L)"]) * 100000, null) : "Price on request"}</td>}
      <td>{unit["Units available"] ?? "Not provided"}</td></tr>)}</tbody>
  </table></div></section>;
}
