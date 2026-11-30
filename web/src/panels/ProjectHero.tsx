// The top of a selected project's panel: photos first, because they're what people look at,
// then the few facts that decide a shortlist, then what to do next.
import { useState } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { http } from "../lib/http";
import { LIVE_LISTINGS } from "../lib/listingFreshness";
import { ListingSource, ListingUnits } from "../pages/buyer/components/ListingFacts";
import { priceRange } from "../format";
import { useFavourite, useTray, type ListingDetail } from "../pages/buyer/components/data";

export function listingNumber(pipelineId: string): number | null {
  const n = Number(pipelineId.replace(/^listing-/, ""));
  return /^listing--?\d+$/.test(pipelineId) && Number.isInteger(n) && n !== 0 ? n : null;
}

export function useListing(pipelineId: string) {
  const id = listingNumber(pipelineId);
  return useQuery({
    ...LIVE_LISTINGS,
    queryKey: ["listing", id],
    queryFn: () => http.get<ListingDetail>(`/api/listings/${id}`),
    enabled: id !== null,
  });
}

interface Props { pipelineId: string; score: number | null }

export function ProjectHero({ pipelineId, score }: Props) {
  const q = useListing(pipelineId);
  const [i, setI] = useState(0);
  const favourite = useFavourite();
  const { tray, toggle } = useTray();
  if (q.isPending) return <div className="hero-skel" aria-label="Loading photos" />;
  if (q.isError || !q.data) return null;
  const l = q.data;
  const photos = l.photos ?? [];
  const id = l.id;
  const inTray = tray.includes(id);
  const price = priceRange(l.price_min, l.price_max) ?? "Price on request";
  const tone = score == null ? "" : score >= 70 ? "good" : score >= 45 ? "mid" : "low";

  return (
    <div className="phero">
      {photos.length > 0 && (
        <div className="phero-gallery">
          <img src={photos[i].url} srcSet={`${photos[i].thumb} 640w, ${photos[i].url} 1600w`} sizes="400px"
            alt={`${l.name}: ${photos[i].label}`} loading="eager" />
          {l.photo_note && <span className="phero-note">{l.photo_note.startsWith("Representative") ? "Representative photo" : l.photo_note}</span>}
          <span className="phero-status">{l.status_label}</span>
          {photos.length > 1 && (
            <>
              <button type="button" className="phero-nav prev" aria-label="Previous photo" onClick={() => setI((i - 1 + photos.length) % photos.length)}>‹</button>
              <button type="button" className="phero-nav next" aria-label="Next photo" onClick={() => setI((i + 1) % photos.length)}>›</button>
              <span className="phero-count">{i + 1} / {photos.length}</span>
            </>
          )}
          <div className="phero-strip" role="tablist" aria-label="Photos">
            {photos.slice(0, 8).map((p, n) => (
              <button key={p.thumb} type="button" role="tab" aria-selected={n === i} onClick={() => setI(n)}>
                <img src={p.thumb} alt="" loading="lazy" />
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="phero-facts">
        <ListingSource listing={l} />
        <div className="phero-price">
          {l.show_price && <b>{price}</b>}
          {l.has_sample && <span className="badge badge-gen">Some values are sample</span>}
          {score != null && <span className={`pill-score ${tone}`} title="Your fit, out of 100">{score}% fit</span>}
        </div>
        <ListingUnits units={l.unit_types} showPrice={l.show_price} compact />
        {!l.take_visits && !l.take_enquiries && <p className="muted small">New visit requests and enquiries are currently paused.</p>}
        <div className="phero-chips">
          {l.configurations?.length > 0 && <span>{l.configurations.join(", ")}</span>}
          {l.area_sqft && <span>{l.area_sqft}</span>}
          <span>{l.ready ? "Ready to move" : l.possession ? `Possession ${l.possession}` : l.status_label}</span>
          {l.rera_registered && <span className="ok">RERA registered</span>}
        </div>
        <div className="phero-actions">
          {l.take_visits && <Link className="btn btn-primary btn-md" to={`/projects/${id}?request=visit`}>Request a site visit</Link>}
          {l.take_enquiries && <Link className="btn btn-secondary btn-md" to={`/projects/${id}?request=enquiry`}>Ask a question</Link>}
          <Link className="btn btn-secondary btn-md" to={`/projects/${id}`}>Full details</Link>
          <button type="button" className={`btn btn-secondary btn-md icon-btn ${l.favourite ? "is-on" : ""}`} aria-pressed={l.favourite}
            aria-label={l.favourite ? "Remove from favourites" : "Save to favourites"} onClick={() => favourite(id, l.name, !l.favourite)}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10Z" /></svg>
          </button>
          <button type="button" className={`btn btn-secondary btn-md ${inTray ? "is-on" : ""}`} aria-pressed={inTray} onClick={() => toggle(id)}>
            {inTray ? "In compare" : "Compare"}
          </button>
        </div>
      </div>
    </div>
  );
}

/** A small card shown while the pointer rests on a project marker. It stays while the pointer
 * moves onto it, and opens the project's full page in a new tab. */
export function HoverCard({ pipelineId, x, y, score, onEnter, onLeave }: {
  pipelineId: string; x: number; y: number; score: number | null; onEnter: () => void; onLeave: () => void;
}) {
  const q = useListing(pipelineId);
  const style = { left: Math.min(Math.max(x, 140), window.innerWidth - 140), top: y };
  const cls = `hover-card ${y < 290 ? "below" : ""}`;
  if (q.isError) return null;
  if (!q.data) {
    // Drawn at once, so the pointer has somewhere to go while the details load.
    return <div className={cls} style={style} onMouseEnter={onEnter} onMouseLeave={onLeave} aria-busy="true"><div className="hover-skel" /></div>;
  }
  const l = q.data;
  const photo = l.photos?.[0];
  const tone = score == null ? "" : score >= 70 ? "good" : score >= 45 ? "mid" : "low";
  return (
    <a className={cls} style={style}
      href={`/projects/${l.id}`} target="_blank" rel="noopener" onMouseEnter={onEnter} onMouseLeave={onLeave}
      aria-label={`Open ${l.name} in a new tab`}>
      {photo && <img src={photo.thumb} alt="" />}
      <div>
        <b>{l.name}</b>
        <span>{[l.show_price ? priceRange(l.price_min, l.price_max) ?? "Price on request" : "", l.configurations?.join(", ")].filter(Boolean).join(" · ")}</span>
        <span className="muted">{l.builder} · {l.locality}</span>
        {score != null && <span className={`pill-score ${tone}`}>{score}% fit</span>}
        <span className="hover-open">Open full details in a new tab ↗</span>
      </div>
    </a>
  );
}
