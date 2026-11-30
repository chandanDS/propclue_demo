// One project in the search grid: photos, price, name, key facts, favourite, compare and the
// buyer's own fit score. Ported from property_card.card_html and the Streamlit card actions.
import { useRef, useState } from "react";
import { Link } from "react-router";
import { ListingSource, ListingUnits } from "./ListingFacts";
import { priceRange } from "../../../format";
import { useBuyerProfile } from "../../../lib/profile";
import { scoreWord } from "../../../lib/score";
import { fitFor, mapLink, useFavourite, useTray, type ListingCard, type Photo } from "./data";

const STATUS_TONE: Record<string, string> = {
  new_launch: "new", under_construction: "building", ready_to_move: "ready", completed: "done",
};

export function PhotoStrip({ photos, status, statusKey, representative, to }: {
  photos: Photo[]; status?: string | null; statusKey?: string | null; representative: boolean; to?: string;
}) {
  const track = useRef<HTMLDivElement>(null);
  const [index, setIndex] = useState(0);
  const go = (step: number) => {
    const el = track.current;
    if (!el) return;
    el.scrollTo({ left: (index + step) * el.clientWidth, behavior: "smooth" });
  };
  const onScroll = () => {
    const el = track.current;
    if (el) setIndex(Math.round(el.scrollLeft / Math.max(1, el.clientWidth)));
  };
  return (
    <div className="b-strip">
      <div className="b-strip-track" ref={track} onScroll={onScroll}>
        {photos.length ? photos.map((p, i) => (
          to ? (
            <Link key={i} to={to} tabIndex={i ? -1 : 0} aria-label={i ? undefined : "View details"}>
              <img src={p.thumb} alt={p.label} loading={i ? "lazy" : "eager"} referrerPolicy="no-referrer" onError={hideBroken} />
            </Link>
          ) : <img key={i} src={p.thumb} alt={p.label} loading={i ? "lazy" : "eager"} referrerPolicy="no-referrer" onError={hideBroken} />
        )) : <div className="b-strip-none">No photos yet</div>}
      </div>
      {photos.length > 1 && (
        <>
          <button type="button" className="b-strip-nav prev" aria-label="Previous photo" onClick={() => go(-1)} disabled={index === 0}>‹</button>
          <button type="button" className="b-strip-nav next" aria-label="Next photo" onClick={() => go(1)} disabled={index >= photos.length - 1}>›</button>
          <span className="b-strip-count">{index + 1} / {photos.length}</span>
        </>
      )}
      {status && <span className={`b-status b-status-${STATUS_TONE[statusKey ?? ""] ?? "other"}`}><i />{status}</span>}
      {representative && photos.length > 0 && <span className="b-strip-note">Representative photo</span>}
    </div>
  );
}

function hideBroken(e: React.SyntheticEvent<HTMLImageElement>) {
  e.currentTarget.classList.add("is-broken");
}

export function Heart({ on, onClick, label, inline }: { on: boolean; onClick: () => void; label: string; inline?: boolean }) {
  return (
    <button type="button" className={`b-heart ${inline ? "b-heart-inline" : ""} ${on ? "is-on" : ""}`} onClick={onClick} aria-pressed={on}
      aria-label={on ? `Remove ${label} from favourites` : `Save ${label} to favourites`}>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20.5s-7.5-4.6-9.3-9.2C1.5 8 3.6 4.5 7.2 4.5c2 0 3.3 1.1 4.8 2.9 1.5-1.8 2.8-2.9 4.8-2.9 3.6 0 5.7 3.5 4.5 6.8-1.8 4.6-9.3 9.2-9.3 9.2z" /></svg>
    </button>
  );
}

export function FitBadge({ score, compact }: { score: number | null; compact?: boolean }) {
  if (score === null) return null;
  const tone = score >= 80 ? "great" : score >= 60 ? "good" : score >= 40 ? "fair" : "weak";
  return (
    <span className={`b-fit b-fit-${tone}`} title="Your fit: how close the places you said matter are, from OpenStreetMap distances. Derived, not measured.">
      <b>{score}</b>{compact ? "Your fit" : `Your fit · ${scoreWord(score)}`}
    </span>
  );
}

export function ProjectCard({ item }: { item: ListingCard }) {
  const { profile } = useBuyerProfile();
  const favourite = useFavourite();
  const { tray, toggle } = useTray();
  const added = tray.includes(item.id);
  const price = priceRange(item.price_min, item.price_max);
  const priceSample = item.sample_fields.some((f) => f === "price_min" || f === "price_max");
  const fit = fitFor(item.nearby, profile?.priorities);
  const to = `/projects/${item.id}`;
  const chips: [string, string][] = [];
  if (item.configurations.length) chips.push(["config", `${item.configurations.map((c) => c.split(" ")[0]).join(", ")} BHK`]);
  else if (item.type_label) chips.push(["type", item.type_label]);
  if (item.area_sqft) chips.push(["area", `${item.area_sqft} sq ft`]);
  if (item.possession) chips.push(["date", item.possession === "Delivered" ? "Ready to move" : `Possession ${item.possession}`]);

  return (
    <article className="b-card">
      <div className="b-card-media">
        <PhotoStrip photos={item.photos} status={item.status_label} statusKey={item.status} representative={item.representative_photos} to={to} />
        <Heart on={!!item.favourite} label={item.name} onClick={() => favourite(item.id, item.name, !item.favourite)} />
      </div>
      <div className="b-card-body">
        <div className="b-card-top">
          {item.show_price && <div className={`b-price ${price ? "" : "muted"}`}>
            {price ?? "Price on request"}
            {price && priceSample && <span className="b-sample">Sample</span>}
          </div>}
          {fit && <FitBadge score={fit.score} compact />}
        </div>
        <h3 className="b-card-name"><Link to={to}>{item.name}</Link></h3>
        <p className="b-card-meta">{item.builder ?? "Builder not provided"} · {item.locality ?? "Area not provided"}, {item.city}</p>
        <ListingSource listing={item} />
        <div className="b-chips">
          {chips.map(([kind, text]) => <span key={kind} className={`b-chip b-chip-${kind}`}>{text}</span>)}
          {item.rera_registered && <span className="b-chip b-chip-rera">✓ RERA registered</span>}
        </div>
        {(item.unit_types?.length > 0 || item.amenities?.length > 0 || item.banks?.length > 0) && <details className="listing-card-facts">
          <summary>Units, amenities and banks</summary><ListingUnits units={item.unit_types} showPrice={item.show_price} compact />
          {!!item.amenities?.length && <p><b>Amenities: </b>{item.amenities.join(", ")}</p>}
          {!!item.banks?.length && <p><b>Banks listed: </b>{item.banks.join(", ")}</p>}
        </details>}
        <div className="b-card-actions">
          <Link className="btn btn-secondary btn-sm b-grow" to={to}>View details</Link>
          <button type="button" className={`btn btn-sm ${added ? "btn-primary" : "btn-ghost"}`} aria-pressed={added}
            onClick={() => toggle(item.id)}>{added ? "✓ In compare" : "Compare"}</button>
          {item.pipeline_id && item.on_map && (
            <Link className="btn btn-ghost btn-sm" to={mapLink(item.pipeline_id)} aria-label={`View ${item.name} on the map`}>Map</Link>
          )}
        </div>
      </div>
    </article>
  );
}
