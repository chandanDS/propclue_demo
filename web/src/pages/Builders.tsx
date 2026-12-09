// The builders' and developers' front door. It leads with builder intelligence: where demand
// outruns supply, who the buyers are and what sits around a site. The sales tools follow as add-ons.
import { useEffect } from "react";
import { Link, useNavigate } from "react-router";
import { useAuth } from "../lib/auth";
import { AccountMenu, Brand } from "../shell/AppShell";
import { Button } from "../ui/kit";
import {
  CampaignScene, ConsentScene, DemandScene, EnquiriesScene, ListingScene, PartnerScene,
} from "./landing/BuilderIllustrations";
import "./landing/landing.css";

// The questions a land or business development team asks before committing to a site.
const QUESTIONS = [
  { n: "01", q: "Where does demand outrun supply?",
    a: "Buyers wanting a home size and budget, divided by the projects already offering it. Areas rank by that gap, with the working shown." },
  { n: "02", q: "Who are the buyers?",
    a: "Budgets, home sizes, ages, households, buying timelines and what they want most, as totals for each area." },
  { n: "03", q: "What's around the site?",
    a: "Ward population, schools, hospitals, offices and parks, the nearest main road, and metro stations open and planned." },
  { n: "04", q: "What will it sell for?",
    a: "Price per sq ft, rent, yield and the last six months' price change by locality. Estimates are marked as estimates." },
];

// Each row is a capture of the real screen. Demand in the demo is mostly sample interest, and the
// screens say so; ward, amenity, metro and price figures are the catalogue's own.
const FEATURES = [
  { img: "/landing/intel-sites-crop.jpg", url: "demo.propclue.com/builder/sites", eyebrow: "Demand against supply",
    title: "Find the areas buyers want and nobody is building for",
    points: ["Pick a home size and budget, and every area ranks by buyers per matching project",
      "Real requests are counted apart from sample interest, so you know what the number rests on",
      "Shortlist up to three areas and compare them in one step"],
    alt: "Site insights for 3 BHK homes at ₹1.5 to 3 Cr in Bengaluru: buyers wanting this, areas with this demand, and a table of areas ranked by the gap between demand and supply" },
  { img: "/landing/intel-demand.jpg", url: "demo.propclue.com/builder/demand", eyebrow: "Buyer demand",
    title: "See who is looking, and where",
    points: ["Colour the map by buyer interest, enquiries, site visits or average budget",
      "Filter by budget, size, buyer type, age, household and when they plan to buy",
      "Buyer details only ever appear as totals"],
    alt: "Buyer demand across Bengaluru on a map, with what buyers want, home sizes and budgets as bars beside it" },
  { img: "/landing/intel-compare.jpg", url: "demo.propclue.com/builder/sites", eyebrow: "Site comparison",
    title: "Put candidate sites side by side",
    points: ["Demand, existing supply, surroundings and prices in one table",
      "Ward population and amenity counts come from the official ward map and OpenStreetMap",
      "The comparison lives in its link, so your land team sees exactly what you saw"],
    alt: "Hebbal, Whitefield and Sarjapur Road compared: demand for 3 BHK homes, projects already listed, ward population and schools nearby" },
  { img: "/landing/intel-ward.jpg", url: "demo.propclue.com/map", eyebrow: "Ward intelligence",
    title: "Read any ward before you visit it",
    points: ["All 369 of Bengaluru's official wards, with population, zone and assembly constituency",
      "What sits inside each one: schools, hospitals, parks, places to eat and main roads",
      "Locality prices on the map, with how each one was worked out"],
    alt: "Hebbal ward on the map: population 27,422, one project, a median locality price of ₹10,257 per sq ft and counts of places nearby" },
];

const DATA: [string, string, "live" | "next"][] = [
  ["Official ward boundaries and population", "GBA ward map, via OpenCity", "live"],
  ["State and district boundaries", "DataMeet", "live"],
  ["Metro stations and lines, open and planned", "OpenStreetMap", "live"],
  ["Schools, hospitals, offices, parks and main roads", "OpenStreetMap", "live"],
  ["Price per sq ft, rent and yield by locality", "Generated estimates, labelled on every screen", "live"],
  ["Buyer demand by area, size and budget", "PropClue searches and requests, plus a labelled sample in the demo", "live"],
  ["Land parcels and survey numbers", "Needs the KSRSAC parcel licence", "next"],
  ["Guidance values", "Needs Kaveri access or a licensed provider", "next"],
  ["Registered sale prices", "Needs a licensed transaction source", "next"],
];

const ADDONS = [
  { scene: <EnquiriesScene />, title: "Buyer requests on one board",
    text: "Site visits and questions arrive with the buyer's budget, size and timing. Move each one along and send the docket in one tap." },
  { scene: <ListingScene />, title: "Listings you control",
    text: "Units, prices, amenities, approved banks and documents in one editor. Switch a listing live when it's ready." },
  { scene: <CampaignScene />, title: "Campaigns",
    text: "Draft social posts from templates, then launch, pause and end each campaign from the workspace." },
  { scene: <DemandScene />, title: "Leads from demand",
    text: "Turn interest in an area into a list of buyers to call, filtered by budget and size." },
  { scene: <PartnerScene />, title: "Channel partners",
    text: "Partners refer buyers into your pipeline, each with the buyer's consent on record." },
  { scene: <ConsentScene />, title: "Consent built in",
    text: "Every lead carries its consent history. Export only the buyers who agreed to hear from you." },
];

export default function Builders() {
  const navigate = useNavigate();
  useEffect(() => { document.title = "PropClue builder intelligence"; return () => { document.title = "PropClue"; }; }, []);
  const { user } = useAuth();
  const signedInBuilder = user?.role === "builder" || user?.role === "admin";
  const insights = () => navigate(signedInBuilder ? "/builder/sites" : `/signup?role=builder&next=${encodeURIComponent("/builder/sites")}`);

  return (
    <div className="landing builders">
      <header className="landing-head">
        <Brand />
        <nav className="landing-nav" aria-label="Main">
          <Link to="/">For buyers</Link>
          <Link to="/builders" className="active">For builders</Link>
          <Link to="/map">Map</Link>
        </nav>
        <div className="head-actions"><AccountMenu /></div>
      </header>

      <main>
        <section className="bi-hero">
          <div className="bi-hero-inner">
            <div className="bi-hero-copy">
              <p className="bi-kicker"><span>Builder intelligence</span> for land, business development and sales teams</p>
              <h1>Know where to build next, and who will buy it.</h1>
              <p className="bi-lede">PropClue sets buyer demand against what's already built, area by area. Add ward population, metro open and planned, schools, offices and prices, and you can judge a site before you commit to the land.</p>
              <div className="l-actions">
                <Button tone="primary" size="lg" onClick={insights}>{signedInBuilder ? "Open site insights" : "Try site insights"}</Button>
                {!user && <Button tone="ghost" size="lg" className="on-dark" onClick={() => navigate("/signin?next=/builder/sites")}>Sign in</Button>}
              </div>
            </div>
            {/* A real capture of Site insights. Its demand figures are the demo's labelled sample. */}
            <figure className="bi-hero-shot">
              <div className="shot-window">
                <div className="shot-bar"><i /><i /><i /><span>demo.propclue.com/builder/sites</span></div>
                <img src="/landing/intel-sites.jpg" width="1600" height="1000" decoding="async"
                  alt="Site insights: buyers wanting 3 BHK homes at ₹1.5 to 3 Cr in Bengaluru, and areas ranked by how far demand runs ahead of supply" />
              </div>
              <div className="bi-float" aria-hidden="true">
                <span className="bi-float-k">Hebbal · 3 BHK · ₹1.5 to 3 Cr</span>
                <b>206</b>
                <span>buyers per matching project</span>
                <em>Sample demand</em>
              </div>
            </figure>
          </div>
          <ul className="bi-strip">
            <li><b>369</b><span>official Bengaluru wards, with population</span></li>
            <li><b>962</b><span>localities across six Indian cities</span></li>
            <li><b>Open and planned</b><span>metro stations on every comparison</span></li>
            <li><b>Every figure</b><span>labelled measured, estimate or sample</span></li>
          </ul>
        </section>

        <section className="l-section">
          <div className="l-head">
            <p className="eyebrow">Before you buy land</p>
            <h2>Four questions behind every site decision</h2>
            <p>Site insights answers each one for the home size and budget you have in mind.</p>
          </div>
          <ol className="bi-questions">
            {QUESTIONS.map((x) => (
              <li key={x.n}><span className="bi-n">{x.n}</span><h3>{x.q}</h3><p>{x.a}</p></li>
            ))}
          </ol>
        </section>

        <section className="bi-features">
          {FEATURES.map((f, i) => (
            <div key={f.title} className={`bi-feature${i % 2 ? " flip" : ""}`}>
              <div className="bi-feature-copy">
                <p className="eyebrow">{f.eyebrow}</p>
                <h2>{f.title}</h2>
                <ul className="bi-points">{f.points.map((p) => <li key={p}>{p}</li>)}</ul>
              </div>
              <figure className="bi-feature-shot">
                <div className="shot-window">
                  <div className="shot-bar"><i /><i /><i /><span>{f.url}</span></div>
                  <img src={f.img} width="1600" height="1000" loading="lazy" decoding="async" alt={f.alt} />
                </div>
              </figure>
            </div>
          ))}
          <div className="l-actions centre">
            <Button tone="primary" size="lg" onClick={insights}>{signedInBuilder ? "Open site insights" : "Try site insights"}</Button>
          </div>
        </section>

        <section className="bi-data">
          <div className="bi-data-inner">
            <div className="bi-data-head">
              <p className="eyebrow light">The data</p>
              <h2>What the answers rest on</h2>
              <p>Every figure on screen says where it came from. Land records come next, once the licences are in place.</p>
            </div>
            <ul className="bi-layers">
              {DATA.map(([what, source, state]) => (
                <li key={what} className={state}>
                  <span className="bi-state">{state === "live" ? "In the product" : "Next"}</span>
                  <b>{what}</b>
                  <small>{source}</small>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section className="l-section">
          <div className="l-head">
            <p className="eyebrow">Also in the workspace</p>
            <h2>Then sell what you build</h2>
            <p>Once a project is planned, the same workspace runs listings, buyer requests, campaigns and leads.</p>
          </div>
          <div className="purposes bi-addons">
            {ADDONS.map((o) => (
              <article key={o.title} className="purpose">
                <div className="purpose-art">{o.scene}</div>
                <h3>{o.title}</h3>
                <p>{o.text}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="l-cta">
          <h2>Make your next land decision on evidence</h2>
          <p>Create a builder account and run site insights for your market, home size and budget.</p>
          <div className="l-actions centre">
            <Button tone="primary" size="lg" onClick={insights}>{signedInBuilder ? "Open site insights" : "Create a builder account"}</Button>
            <Button tone="secondary" size="lg" onClick={() => navigate("/map")}>Explore the map</Button>
          </div>
        </section>
      </main>

      <footer className="landing-foot">
        <div className="foot-cols">
          <div className="foot-brand"><Brand /><p>Builder intelligence on where to build and who will buy, and locality facts for home buyers.</p></div>
          <div><b>For builders</b><Link to="/signup?role=builder">Create an account</Link><Link to="/signin?next=/builder">Sign in</Link></div>
          <div><b>For buyers</b><Link to="/">Home</Link><Link to="/map">Map</Link><Link to="/search">Search homes</Link></div>
          <div><b>Partners</b><Link to="/signup?role=partner">Channel partner sign-up</Link></div>
        </div>
        <p className="foot-legal"><Link to="/legal/privacy">Privacy policy</Link> · <Link to="/legal/terms">Terms of use</Link></p>
        <p className="foot-credits">Boundaries: DataMeet (CC BY 4.0) and the GBA ward map via OpenCity. Places and metro: © OpenStreetMap contributors. Basemap: OpenFreeMap.</p>
      </footer>
    </div>
  );
}
