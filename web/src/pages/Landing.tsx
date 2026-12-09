// The front door: what PropClue is for, shown in pictures, then straight into the map.
import { useEffect } from "react";
import { Link, useNavigate } from "react-router";
import { useQuery } from "@tanstack/react-query";
import type { SearchHit } from "../api";
import { useAuth, homeFor } from "../lib/auth";
import { useBuyerProfile } from "../lib/profile";
import { http } from "../lib/http";
import { AccountMenu, Brand } from "../shell/AppShell";
import { SearchBox } from "../ui/SearchBox";
import { Button } from "../ui/kit";
import { CITIES } from "./Onboarding";
import {
  CareScene, CommuteScene, InvestScene, NeighbourhoodScene, SchoolScene, TrustScene,
} from "./landing/Illustrations";
import "./landing/landing.css";

interface Coverage { states: number; districts: number; wards: number; localities: number; projects: number; places_nearby: number; metro_stations: number }
interface CitySummary { name: string; localities: number; projects: number; wards: number }

const ask = (question: string, city = "Bengaluru") => `/map?city=${encodeURIComponent(city)}&ask=${encodeURIComponent(question)}`;

const PURPOSES = [
  {
    scene: <SchoolScene />, title: "Schools close to home",
    text: "See the schools near any home, how far each one is and how long the walk takes.",
    links: [["Good areas for families", ask("Good areas for families")], ["Schools around Whitefield", "/map?at=locality:bangalore-whitefield"]],
  },
  {
    scene: <CommuteScene />, title: "A shorter commute",
    text: "Tell us where you work. Every home shows the nearest open metro station and a travel time.",
    links: [["Best connected areas", ask("Best connected areas")], ["Metro lines in Bengaluru", "/map?city=Bengaluru"]],
  },
  {
    scene: <CareScene />, title: "Care close by",
    text: "Moving in with parents or a new baby? Hospitals and clinics near each home, with the distance to each.",
    links: [["Around Koramangala", "/map?at=locality:bangalore-koramangala"], ["Around Hebbal", "/map?at=locality:bangalore-hebbal"]],
  },
  {
    scene: <InvestScene />, title: "Buying to invest",
    text: "Compare price per sq ft, rent and yield across areas. Estimates carry an estimate label.",
    links: [["Most affordable areas", ask("Cheapest areas here")], ["Under ₹8,000 per sq ft", ask("Under ₹8,000 per sq ft")]],
  },
  {
    scene: <NeighbourhoodScene />, title: "Know the neighbourhood",
    text: "Bengaluru's 369 official wards, with population, metro lines and what sits inside each one.",
    links: [["Explore Bengaluru's wards", "/map?city=Bengaluru"], ["Tell me about Whitefield", ask("Tell me about Whitefield")]],
  },
  {
    scene: <TrustScene />, title: "Figures you can check",
    text: "Every number says where it came from: measured, from the builder, or an estimate.",
    links: [["Browse homes", "/search"], ["Compare two projects", "/compare"]],
  },
] as const;

// Each step is a capture of the real screen it describes.
const STEPS = [
  { img: "/landing/step-questions.jpg", tag: "About a minute", title: "Tell us what you need",
    text: "Nine quick questions about budget, size, family and work. Skip any of them.",
    alt: "The first question: what brings you to PropClue, with a home to live in, an investment, both, or just exploring" },
  { img: "/landing/step-map.jpg", tag: "Live map", title: "Explore the map",
    text: "Areas light up as you point. Every project shows how well it fits you, and why.",
    alt: "Hebbal on the map, with its rate per sq ft, rental yield, and the schools and hospitals nearby" },
  { img: "/landing/step-compare.jpg", tag: "Up to four homes", title: "Compare and visit",
    text: "Shortlist homes, compare them side by side and ask for a site visit when you're ready.",
    alt: "Three Bengaluru projects side by side, with the lowest price and lowest rate per sq ft marked" },
];

const DIFFERENT = [
  ["Real boundaries", "States and districts from DataMeet, and Bengaluru's wards from the Greater Bengaluru Authority."],
  ["Measured distances", "Schools, hospitals, malls, offices and metro from OpenStreetMap, with distances worked out for each home."],
  ["Honest labels", "Generated estimates and sample figures are marked wherever they appear, so you know what to check."],
  ["You choose who calls", "Builders hear from you only when you send a request, and you can hide your contact details any time."],
];

export default function Landing() {
  const navigate = useNavigate();
  useEffect(() => { document.title = "PropClue: know the neighbourhood before you buy"; return () => { document.title = "PropClue"; }; }, []);
  const { user } = useAuth();
  const { answered } = useBuyerProfile();
  const coverage = useQuery({ queryKey: ["coverage"], queryFn: () => http.get<Coverage>("/api/coverage"), staleTime: 10 * 60_000 });
  const cities = useQuery({ queryKey: ["cities"], queryFn: () => http.get<CitySummary[]>("/api/cities"), staleTime: 10 * 60_000 });
  const start = () => navigate(user && user.role !== "buyer" ? homeFor(user.role) : answered ? "/map" : "/start");
  const open = (hit: SearchHit) => navigate(`/map?at=${encodeURIComponent(`${hit.kind}:${hit.id}`)}`);
  const c = coverage.data;

  return (
    <div className="landing">
      <header className="landing-head">
        <Brand />
        <nav className="landing-nav" aria-label="Main">
          <Link to="/map">Map</Link>
          <Link to="/search">Search homes</Link>
          <Link to="/compare">Compare</Link>
          <Link to="/builders" className="nav-builders">For builders</Link>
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
          <Link to="/builders" className="builder-note">
            <span className="builder-note-tag">Builder or developer?</span>
            <span>See what PropClue does for your sales team</span>
            <span aria-hidden="true">→</span>
          </Link>
          <div className="city-chips" aria-label="Cities">
            {CITIES.slice(0, 6).map(([name]) => (
              <button key={name} type="button" className="chip" onClick={() => navigate(`/map?city=${encodeURIComponent(name)}`)}>{name}</button>
            ))}
          </div>
        </section>

        <section className="l-section">
          <div className="l-head">
            <p className="eyebrow">Why people come to PropClue</p>
            <h2>Start from what matters to you</h2>
            <p>Pick a reason. Each link opens the map with the answer already on it.</p>
          </div>
          <div className="purposes">
            {PURPOSES.map((p) => (
              <article key={p.title} className="purpose">
                <div className="purpose-art">{p.scene}</div>
                <h3>{p.title}</h3>
                <p>{p.text}</p>
                <div className="purpose-links">
                  {p.links.map(([label, href]) => <Link key={label} to={href} className="purpose-link">{label} <span aria-hidden="true">→</span></Link>)}
                </div>
              </article>
            ))}
          </div>
        </section>

        <section className="l-band">
          <div className="l-split">
            <div className="l-copy">
              <p className="eyebrow light">One map for the whole decision</p>
              <h2>Everything you'd ask a local, on one screen</h2>
              <ul className="ticks">
                <li>Wards and localities light up as you point at them</li>
                <li>Metro lines in their own colours, with the nearest open station</li>
                <li>Every project scored for your priorities, with the working shown</li>
                <li>Photos first when you pick a home, then the facts that decide a shortlist</li>
              </ul>
              <div className="l-actions">
                <Button tone="primary" size="lg" onClick={() => navigate("/map?city=Bengaluru")}>Open the map</Button>
                <Button tone="ghost" size="lg" className="on-dark" onClick={() => navigate("/search")}>Browse homes</Button>
              </div>
            </div>
            {/* Real captures of the map, not drawings: Bengaluru coloured by price, and a project picked on it. */}
            <figure className="shot">
              <div className="shot-window">
                <div className="shot-bar"><i /><i /><i /><span>demo.propclue.com/map</span></div>
                <img src="/landing/map-bengaluru.jpg" width="1600" height="1000" loading="lazy" decoding="async"
                  alt="The PropClue map of Bengaluru, with wards shaded by price per sq ft, metro lines in their colours and projects labelled with how well they fit" />
              </div>
              <img className="shot-panel" src="/landing/project-panel.jpg" width="560" height="977" loading="lazy" decoding="async"
                alt="A project picked on the map: photos first, then price, fit score, sizes and a button to request a site visit" />
            </figure>
          </div>
        </section>

        <section className="l-section">
          <div className="l-head">
            <p className="eyebrow">How it works</p>
            <h2>Three steps to a shortlist</h2>
          </div>
          <ol className="steps">
            {STEPS.map((s, i) => (
              <li key={s.title} className="step">
                <div className="step-shot">
                  <img src={s.img} alt={s.alt} width="800" height="500" loading="lazy" decoding="async" />
                </div>
                <div className="step-meta"><span className="step-n">{i + 1}</span><span className="step-tag">{s.tag}</span></div>
                <h3>{s.title}</h3>
                <p>{s.text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="l-section l-different">
          <div className="l-head">
            <p className="eyebrow">What you can rely on</p>
            <h2>Where every figure comes from, in plain sight</h2>
          </div>
          <div className="different">
            {DIFFERENT.map(([title, text]) => (
              <div key={title} className="diff">
                <span className="diff-tick" aria-hidden="true">✓</span>
                <div><b>{title}</b><p>{text}</p></div>
              </div>
            ))}
          </div>
        </section>

        <section className="l-section">
          <div className="l-head">
            <p className="eyebrow">Cities</p>
            <h2>Where PropClue maps homes today</h2>
          </div>
          <div className="cities">
            {(cities.data ?? []).slice(0, 8).map((city) => (
              <button key={city.name} type="button" className="city" onClick={() => navigate(`/map?city=${encodeURIComponent(city.name)}`)}>
                <b>{city.name}</b>
                <span>{city.localities.toLocaleString("en-IN")} localities{city.wards ? ` · ${city.wards} official wards` : ""}</span>
                <span>{city.projects ? `${city.projects} projects on the map` : "Areas only for now"}</span>
                <i aria-hidden="true">→</i>
              </button>
            ))}
          </div>
          {c && (
            <div className="coverage" aria-label="What PropClue holds today">
              {[[c.wards, "official wards"], [c.localities, "localities"], [c.metro_stations, "metro stations"],
                [c.places_nearby, "schools, hospitals and other places"]].map(([n, label]) => (
                <div key={label as string}><b>{Number(n).toLocaleString("en-IN")}</b><span>{label}</span></div>
              ))}
            </div>
          )}
        </section>

        <section className="l-builders">
          <div>
            <p className="eyebrow light">For builders and developers</p>
            <h2>Selling homes? Meet buyers who've done their homework.</h2>
            <p>One workspace for requests, site visits, listings, campaigns and buyer demand.</p>
          </div>
          <Button tone="primary" size="lg" onClick={() => navigate("/builders")}>See the builder workspace</Button>
        </section>

        <section className="l-cta">
          <h2>Find the area that fits your life</h2>
          <p>Answer a few questions and the map does the rest. Free, and no calls unless you ask for one.</p>
          <Button tone="primary" size="lg" onClick={start}>{answered ? "Open the map" : "Get started"}</Button>
        </section>
      </main>

      <footer className="landing-foot">
        <div className="foot-cols">
          <div className="foot-brand"><Brand /><p>Locality intelligence for home buyers in India and the UAE.</p></div>
          <div><b>Explore</b><Link to="/map">Map</Link><Link to="/search">Search homes</Link><Link to="/compare">Compare</Link></div>
          <div><b>Your account</b>{user ? <><Link to={homeFor(user.role)}>Home</Link><Link to="/privacy">Privacy</Link></> : <><Link to="/signin">Sign in</Link><Link to="/signup">Create account</Link></>}</div>
          <div><b>For builders</b><Link to="/signup">List your projects</Link><Link to="/signin?next=/builder">Builder sign in</Link></div>
        </div>
        <p className="foot-legal"><Link to="/legal/privacy">Privacy policy</Link> · <Link to="/legal/terms">Terms of use</Link></p>
        <p className="foot-credits">Boundaries: DataMeet (CC BY 4.0) and the GBA ward map via OpenCity. Places and metro: © OpenStreetMap contributors. Basemap: OpenFreeMap. Some figures are generated estimates and are labelled as such.</p>
      </footer>
    </div>
  );
}
