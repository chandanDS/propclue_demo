// The front door: one search, then the questions, then the map.
import { useNavigate } from "react-router";
import { useQuery } from "@tanstack/react-query";
import type { SearchHit } from "../api";
import { useAuth, homeFor } from "../lib/auth";
import { useBuyerProfile } from "../lib/profile";
import { http } from "../lib/http";
import { AccountMenu, Brand } from "../shell/AppShell";
import { SearchBox } from "../ui/SearchBox";
import { Button } from "../ui/kit";
import { CITIES } from "./Onboarding";

interface Coverage { states: number; districts: number; wards: number; localities: number; projects: number; places_nearby: number; metro_stations: number }

export default function Landing() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { answered } = useBuyerProfile();
  const coverage = useQuery({ queryKey: ["coverage"], queryFn: () => http.get<Coverage>("/api/coverage"), staleTime: 10 * 60_000 });
  const start = () => navigate(user && user.role !== "buyer" ? homeFor(user.role) : answered ? "/map" : "/start");
  const open = (hit: SearchHit) => navigate(`/map?at=${encodeURIComponent(`${hit.kind}:${hit.id}`)}`);
  const c = coverage.data;
  return (
    <div className="landing">
      <header className="landing-head">
        <Brand />
        <nav className="landing-nav" aria-label="Main">
          <a href="/map">Map</a>
          <a href="/search">Search homes</a>
          <a href="/compare">Compare</a>
        </nav>
        <div className="head-actions"><AccountMenu /></div>
      </header>
      <main>
        <section className="hero">
          <p className="eyebrow">Locality intelligence for home buyers</p>
          <h1>Know the neighbourhood before you buy the home.</h1>
          <p className="hero-lede">Point at any ward, locality or project in India's big cities. See what's nearby, how prices compare, and how well it fits the way you live.</p>
          <div className="hero-search"><SearchBox onPick={open} /></div>
          <div className="hero-actions">
            <Button tone="primary" size="lg" onClick={start}>{answered ? "Open the map" : "Find homes that fit you"}</Button>
            {!answered && <span className="fine">Nine quick questions, then your map. You can skip any of them.</span>}
          </div>
          <div className="city-chips" aria-label="Cities">
            {CITIES.slice(0, 6).map(([name]) => (
              <button key={name} type="button" className="chip" onClick={() => navigate(`/map?city=${encodeURIComponent(name)}`)}>{name}</button>
            ))}
          </div>
        </section>
        <section className="how">
          <div className="how-item">
            <b>Real boundaries</b>
            <p>Bengaluru's 369 official GBA wards and every district in India, from government sources.</p>
          </div>
          <div className="how-item">
            <b>What's nearby, measured</b>
            <p>Schools, hospitals, metro, malls and offices from OpenStreetMap, with distance and travel time from each home.</p>
          </div>
          <div className="how-item">
            <b>Your own score</b>
            <p>Tell us what matters to you and every home gets a score for it. You see how it's worked out.</p>
          </div>
          <div className="how-item">
            <b>Every figure labelled</b>
            <p>Measured, from the builder, or a generated estimate. You always know which.</p>
          </div>
        </section>
        {c && (
          <section className="coverage" aria-label="What PropClue holds today">
            {[[c.wards, "official wards"], [c.localities, "localities"], [c.projects, "projects"], [c.metro_stations, "metro stations"],
              [c.places_nearby, "schools, hospitals and other places"]].map(([n, label]) => (
              <div key={label as string}><b>{Number(n).toLocaleString("en-IN")}</b><span>{label}</span></div>
            ))}
          </section>
        )}
      </main>
      <footer className="landing-foot">
        <span>Boundaries: DataMeet (CC BY 4.0), GBA ward map via OpenCity. Places: © OpenStreetMap contributors. Basemap: OpenFreeMap.</span>
      </footer>
    </div>
  );
}
