// Markets: listing prices and supply by area from the PropClue catalogue, and one area's stored
// signals. Ported from app.py show_market. Catalogue values are listing data, not transactions.
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { http, qs } from "../../lib/http";
import { AppShell, PageTitle } from "../../shell/AppShell";
import { Badge, Card, Empty, ErrorNote, Select, Spinner, rupees } from "../../ui/kit";
import { Kpi, KpiRow, SourceNote } from "../builder/components/bits";
import "../builder/builder.css";

interface Supply { slug: string; name: string; active_listings: number; score: number | null; connectivity: number | null; lifestyle: number | null; realestate: number | null; tier: string }
interface Focus {
  slug: string; name: string; has_document: boolean; quality: string; updated: string | null; price_psf: number | null;
  trend_6m: number | null; rental_yield: number | null; metro: string | null; metro_km: number | null;
  builder_note: string | null; buyer_note: string | null;
  listings: { id: number; project: string; builder: string; type: string; low: number | null; high: number | null; status: string; updated: string }[];
}
interface MarketData {
  markets: { slug: string; label: string }[]; market: string;
  counts: { areas: number; listings: number; matched: number; builders: number };
  supply: Supply[]; prices: { slug: string; name: string; projects: number; low: number; high: number }[]; focus: Focus | null;
}
const NA = <span className="bw-na">Not available</span>;
const score = (v: number | null) => (v === null ? NA : `${v.toFixed(1)} / 10`);
const words = (v: string) => v.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

export default function Markets() {
  const [market, setMarket] = useState("");
  const [area, setArea] = useState("");
  const q = useQuery({ queryKey: ["admin", "markets", market, area], queryFn: () => http.get<MarketData>(`/api/admin/markets${qs({ market, area })}`),
    placeholderData: keepPreviousData });
  const d = q.data;
  const top = d ? Math.max(1, ...d.prices.map((p) => p.high)) : 1;
  return (
    <AppShell>
      <PageTitle title="Markets" actions={d && <Select aria-label="Market" value={d.market} options={d.markets.map((m) => [m.slug, m.label] as [string, string])}
        onChange={(e) => { setMarket(e.target.value); setArea(""); }} />}>
        Listing prices and supply by area, from the PropClue catalogue.
      </PageTitle>
      {q.isPending ? <Spinner /> : q.isError ? <ErrorNote error={q.error} /> : (
        <>
          <KpiRow>
            <Kpi label="Published areas" value={d!.counts.areas.toLocaleString("en-IN")} />
            <Kpi label="Active listings" value={d!.counts.listings} />
            <Kpi label="Listings matched to an area" value={d!.counts.matched} />
            <Kpi label="Builders" value={d!.counts.builders} />
          </KpiRow>
          <SourceNote kind="Live">Prices are listing ranges from the catalogue, not verified transactions. Area scores and signals are stored values that haven't been independently checked. Some catalogue listing details were generated for the demo.</SourceNote>
          <div className="two-col">
            <Card className="stack">
              <h2 className="card-title">Listed prices by area</h2>
              {d!.prices.length ? d!.prices.map((p) => (
                <button key={p.slug} type="button" className={`bw-range ${d!.focus?.slug === p.slug ? "is-on" : ""}`} onClick={() => setArea(p.slug)}>
                  <span>{p.name}<small>{p.projects} {p.projects === 1 ? "project" : "projects"}</small></span>
                  <div><i style={{ left: `${(p.low / top) * 100}%`, width: `${Math.max(1.5, ((p.high - p.low) / top) * 100)}%` }} /></div>
                  <b>{rupees(p.low)} to {rupees(p.high)}</b>
                </button>
              )) : <p className="muted">No listing prices in this market yet.</p>}
            </Card>
            <Card className="stack">
              <h2 className="card-title">Supply by area</h2>
              <div className="table-wrap bw-scroll">
                <table className="table">
                  <thead><tr><th>Area</th><th>Active listings</th><th>Score</th><th>Connectivity</th><th>Lifestyle</th></tr></thead>
                  <tbody>{d!.supply.slice(0, 60).map((s) => (
                    <tr key={s.slug} className={d!.focus?.slug === s.slug ? "is-selected" : ""}>
                      <td><button type="button" className="link-button" onClick={() => setArea(s.slug)}>{s.name}</button></td>
                      <td>{s.active_listings}</td><td>{score(s.score)}</td><td>{score(s.connectivity)}</td><td>{score(s.lifestyle)}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
              {d!.supply.length > 60 && <p className="muted small">Showing 60 of {d!.supply.length} areas, busiest first.</p>}
            </Card>
          </div>
          {d!.focus ? <FocusCard focus={d!.focus} supply={d!.supply.find((s) => s.slug === d!.focus!.slug)} /> : <Empty title="No areas in this market">Pick another market at the top.</Empty>}
        </>
      )}
    </AppShell>
  );
}

function FocusCard({ focus, supply }: { focus: Focus; supply?: Supply }) {
  return (
    <Card className="stack">
      <div className="bw-tile-head">
        <h2 className="card-title">{focus.name}</h2>
        <Badge tone={focus.has_document ? "info" : "neutral"}>{focus.has_document ? `Area document · quality ${focus.quality.toLowerCase()}` : "No area document"}</Badge>
      </div>
      <div className="stats bw-stats4">
        <div className="stat"><span>Locality score</span><b>{supply ? score(supply.score) : NA}</b></div>
        <div className="stat"><span>Apartment asking price</span><b>{focus.price_psf ? `₹${Math.round(focus.price_psf).toLocaleString("en-IN")} / sq ft` : NA}</b>{focus.price_psf && <small>Stored value</small>}</div>
        <div className="stat"><span>Stored 6 month trend</span><b>{focus.trend_6m === null ? NA : `${focus.trend_6m > 0 ? "+" : ""}${focus.trend_6m.toFixed(1)}%`}</b></div>
        <div className="stat"><span>Rental yield</span><b>{focus.rental_yield === null ? NA : `${focus.rental_yield}%`}</b></div>
        <div className="stat"><span>Nearest metro</span><b>{focus.metro ?? NA}</b>{focus.metro_km !== null && <small>{focus.metro_km} km, stored distance</small>}</div>
      </div>
      {(focus.builder_note || focus.buyer_note) && (
        <div className="two-col">
          {focus.builder_note && <div className="bw-insight"><b>For builders</b><p>{focus.builder_note}</p><small>From the area document. Generated text, not advice.</small></div>}
          {focus.buyer_note && <div className="bw-insight"><b>For buyers</b><p>{focus.buyer_note}</p><small>From the area document. Generated text, not advice.</small></div>}
        </div>
      )}
      <h3 className="bw-sub">Active listings in {focus.name}</h3>
      {focus.listings.length ? (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Project</th><th>Builder</th><th>Type</th><th>Price</th><th>Status</th><th>Updated</th></tr></thead>
            <tbody>{focus.listings.map((l) => (
              <tr key={l.id}><td>{l.project}</td><td>{l.builder}</td><td>{words(l.type)}</td>
                <td>{l.low || l.high ? `${l.low ? rupees(l.low) : ""}${l.low && l.high && l.low !== l.high ? " to " : ""}${l.high && l.high !== l.low ? rupees(l.high) : ""}` : NA}</td>
                <td>{words(l.status)}</td><td>{l.updated}</td></tr>
            ))}</tbody>
          </table>
        </div>
      ) : <p className="muted">No active listings are matched to this area.</p>}
    </Card>
  );
}
