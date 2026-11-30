import BuilderModel from "./components/BuilderModel";
import { FloorPlans } from "./components/FloorPlans";
// One project: overview, photos, details, nearby, area, legal and the builder's 3D model, with
// the buyer's fit, favourite, compare and requests. Ported from app.property_details_dialog.
import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { priceRange } from "../../format";
import { http } from "../../lib/http";
import { Disclaimer } from "../Legal";
import { LIVE_LISTINGS } from "../../lib/listingFreshness";
import { ListingSource, ListingUnits } from "./components/ListingFacts";
import { AppShell } from "../../shell/AppShell";
import { Badge, Button, Card, Empty, ErrorNote, Spinner, Tabs } from "../../ui/kit";
import { CompareTray } from "./components/CompareTray";
import { mapLink, useBuyerAction, useFavourite, useTray, when, type ListingDetail } from "./components/data";
import { Heart, PhotoStrip } from "./components/ProjectCard";
import { AreaPanel, FitPanel, Gallery, LegalPanel, Nearby, useProjectContext } from "./components/ProjectPanels";
import { RequestCard, RequestModal } from "./components/Requests";
import "./buyer.css";

type Tab = "overview" | "photos" | "details" | "nearby" | "area" | "legal" | "plan";
const TABS: [Tab, string][] = [["overview", "Overview"], ["photos", "Photos"], ["details", "Details"], ["nearby", "Nearby"],
  ["area", "Area"], ["legal", "Legal"], ["plan", "3D view"]];

export default function ProjectPage() {
  const { id } = useParams();
  // The map links with pipeline ids (listing-55); search links with the bare number.
  const listingId = Number((id ?? "").replace(/^listing-/, ""));
  const q = useQuery({
    ...LIVE_LISTINGS,
    queryKey: ["listing", listingId],
    queryFn: () => http.get<ListingDetail>(`/api/listings/${listingId}`),
    enabled: Number.isInteger(listingId),
  });
  return (
    <AppShell>
      <Link className="b-back" to="/search">← Back to search</Link>
      {!Number.isInteger(listingId) ? <Empty title="We couldn't find that project">Check the link, or search for it.</Empty>
        : q.isPending ? <Spinner label="Loading the project" />
        : q.isError ? <ErrorNote error={q.error} />
        : <Project listing={q.data} />}
      <CompareTray />
      <Disclaimer />
    </AppShell>
  );
}

function Project({ listing }: { listing: ListingDetail }) {
  const [tab, setTab] = useState<Tab>("overview");
  const [params] = useSearchParams();
  // The map's card links here with ?request=visit to open the form straight away.
  const [request, setRequest] = useState<"visit" | "enquiry" | null>(() => {
    const asked = params.get("request");
    return asked === "visit" && listing.take_visits ? "visit" : asked === "enquiry" && listing.take_enquiries ? "enquiry" : null;
  });
  useEffect(() => {
    if (request === "visit" && !listing.take_visits || request === "enquiry" && !listing.take_enquiries) setRequest(null);
  }, [request, listing.take_visits, listing.take_enquiries]);
  const favourite = useFavourite();
  const guard = useBuyerAction();
  const { tray, toggle } = useTray();
  const context = useProjectContext(listing);
  const price = priceRange(listing.price_min, listing.price_max);
  const priceSample = listing.facts.find((f) => f.key === "price")?.sample;
  const added = tray.includes(listing.id);
  const active = listing.requests.filter((r) => r.open || r.status === "Booked");

  return (
    <>
      <section className="b-hero">
        <div className="b-hero-photo">
          <PhotoStrip photos={listing.photos} status={listing.status_label} statusKey={listing.status} representative={listing.representative_photos} />
        </div>
        <div className="b-hero-info">
          <div className="b-pills">
            {listing.type_label && <Badge>{listing.type_label}</Badge>}
            {listing.rera_registered && <Badge tone="good">✓ RERA registered</Badge>}
            {listing.approved_at && <Badge tone="good">Reviewed by PropClue</Badge>}
            {listing.has_sample && <Badge tone="gen">Some values are sample data</Badge>}
          </div>
          <h1>{listing.name}</h1>
          <ListingSource listing={listing} />
          {listing.approved_at && <p className="muted small">Listing details and supporting documents reviewed {when(listing.approved_at)}.</p>}
          {listing.description && <p>{listing.description}</p>}
          <p className="b-hero-sub">{listing.builder ?? "Builder not provided"} · {listing.locality ?? "Area not provided"}, {listing.city}</p>
          {listing.show_price && <div className={`b-hero-price ${price ? "" : "muted"}`}>
            {price ?? "Price on request"}{price && priceSample && <span className="b-sample">Sample</span>}
          </div>}
          <div className="b-chips" style={{ borderTop: 0, paddingTop: 0, marginTop: 0 }}>
            {listing.configurations.length > 0 && <span className="b-chip b-chip-config">{listing.configurations.join(", ")}</span>}
            {listing.area_sqft && <span className="b-chip b-chip-area">{listing.area_sqft} sq ft</span>}
            {listing.possession && <span className="b-chip b-chip-date">{listing.possession === "Delivered" ? "Ready to move" : `Possession ${listing.possession}`}</span>}
          </div>
          <div className="b-actions">
            {listing.take_visits && <Button tone="primary" onClick={() => guard(() => setRequest("visit"))}>Request a site visit</Button>}
            {listing.take_enquiries && <Button onClick={() => guard(() => setRequest("enquiry"))}>Ask a question</Button>}
          </div>
          {!listing.take_visits && !listing.take_enquiries && <p className="muted small">The builder is not accepting new visit requests or enquiries for this project.</p>}
          <div className="b-actions">
            <Heart inline on={listing.favourite ?? false} label={listing.name} onClick={() => favourite(listing.id, listing.name, !listing.favourite)} />
            <Button size="sm" tone={added ? "primary" : "secondary"} aria-pressed={added} onClick={() => toggle(listing.id)}>{added ? "✓ In compare" : "Add to compare"}</Button>
            {listing.pipeline_id && listing.on_map && <Link className="btn btn-secondary btn-sm" to={mapLink(listing.pipeline_id)}>View on map</Link>}
          </div>
          {active.length > 0 && (
            <div className="b-pills">
              {active.slice(0, 2).map((r) => <Badge key={r.id} tone={r.status === "Booked" ? "good" : "warn"}>{r.kind_label}: {r.status}</Badge>)}
            </div>
          )}
        </div>
      </section>

      <div className="b-layout">
        <div>
          <Tabs tabs={TABS} value={tab} onChange={setTab} />
          <div className="b-tabpanel" role="tabpanel">
            {tab === "overview" && <Overview listing={listing} />}
            {tab === "photos" && <Gallery photos={listing.photos} note={listing.photo_note} />}
            {tab === "details" && <Details listing={listing} />}
            {tab === "nearby" && <Nearby listing={listing} project={context.data} />}
            {tab === "area" && <AreaPanel listing={listing} />}
            {tab === "legal" && <LegalPanel listing={listing} />}
            {tab === "plan" && <BuilderModel key={`${listing.id}-${listing.approved_at}`} listing={listing} />}
          </div>
        </div>
        <aside className="b-side">
          <FitPanel listing={listing} project={context.data} />
          {listing.requests.length > 0 && (
            <Card className="stack">
              <h2 className="card-title">Your requests</h2>
              <div className="b-requests">{listing.requests.map((r) => <RequestCard key={r.id} r={r} />)}</div>
            </Card>
          )}
        </aside>
      </div>
      {request && (request === "visit" ? listing.take_visits : listing.take_enquiries) && <RequestModal listing={listing} kind={request} onClose={() => setRequest(null)} />}
    </>
  );
}

function Overview({ listing }: { listing: ListingDetail }) {
  const price = priceRange(listing.price_min, listing.price_max);
  const links: [string, string | undefined][] = [["Project page", listing.links.project], ["Brochure", listing.links.brochure], ["Floor plan", listing.links.floor_plan]];
  return (
    <div className="stack">
      <ListingUnits units={listing.unit_types} showPrice={listing.show_price} />
      <div className="b-facts">
        {listing.facts.map((f) => {
          const value = f.key === "price" ? price : f.value;
          return (
            <div key={f.label} className={`b-fact ${value ? "" : "na"}`}>
              <span>{f.label}</span>
              <b>{value ?? (f.key === "price" ? "Price on request" : "Not provided")}{value && f.sample && <span className="b-sample">Sample</span>}</b>
            </div>
          );
        })}
      </div>
      {links.some(([, url]) => url) && (
        <div className="b-links">
          {links.filter(([, url]) => url).map(([label, url]) => (
            <a key={label} className="btn btn-secondary btn-sm" href={url} target="_blank" rel="noreferrer noopener">{label} ↗</a>
          ))}
        </div>
      )}
      {Object.entries(listing.media ?? {}).filter(([kind]) => kind !== "photos").map(([kind, urls]) =>
        urls.length > 0 && <div className="b-links" key={kind}>{urls.map((url, i) =>
          <a key={url} className="btn btn-secondary btn-sm" href={url} target="_blank" rel="noreferrer">
            {{ floor_plans: "Floor plan", brochure: "Brochure", model_3d: "3D model" }[kind] ?? kind} {i + 1} &#8599;
          </a>)}</div>)}
      <p className="fine">
        Last updated {listing.updated_at ? when(listing.updated_at) : "on a date not recorded"}. Bank approval isn't verified yet. Confirm prices and documents with the builder.
      </p>
    </div>
  );
}

function Details({ listing }: { listing: ListingDetail }) {

  return (
    <div className="stack">
      <p className="b-label">{listing.listing_source === "builder" ? "Details supplied by the builder, reviewed before publication." : "Catalogue details. Sample and generated values still need confirmation."}</p>
      <FloorPlans listing={listing} />
      <dl className="b-rows">
        {listing.detail_rows.map((r) => (
          <div key={r.key} className="row">
            <dt>{r.label}</dt>
            <dd>{r.list && r.list.length > 2 ? <span className="b-taglist">{r.list.map((v) => <span key={v}>{v}</span>)}</span> : r.value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
