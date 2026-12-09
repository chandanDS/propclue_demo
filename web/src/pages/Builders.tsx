// The builders' and developers' front door: what the builder workspace does, in pictures.
// Every offering here is a feature in the workspace today.
import { useEffect } from "react";
import { Link, useNavigate } from "react-router";
import { useAuth } from "../lib/auth";
import { AccountMenu, Brand } from "../shell/AppShell";
import { Button } from "../ui/kit";
import { InvestScene, NeighbourhoodScene } from "./landing/Illustrations";
import {
  BuilderHero, CampaignScene, ConsentScene,
  DemandScene, EnquiriesScene, ListingScene, PartnerScene,
} from "./landing/BuilderIllustrations";
import "./landing/landing.css";

const OFFERINGS = [
  { scene: <EnquiriesScene />, title: "Every request on one board",
    text: "Site visits and questions arrive with the buyer's budget, size and timing. Move each one from new to booked to visited, and send the docket, a reminder or the site location in one tap." },
  { scene: <DemandScene />, title: "See where buyers are looking",
    text: "A map of the areas and budgets buyers ask about, so you can see where interest is building around your projects." },
  { scene: <ListingScene />, title: "Listings you control",
    text: "Units and prices, amenities, approved banks and documents in one editor. Switch a listing live for buyers when it's ready." },
  { scene: <CampaignScene />, title: "Campaigns from your listings",
    text: "Draft social posts from ready templates, then launch, pause and end each campaign from the same workspace." },
  { scene: <PartnerScene />, title: "Channel partners on board",
    text: "Partners refer buyers straight into your pipeline. Each referral arrives with the buyer's consent on record." },
  { scene: <ConsentScene />, title: "Leads you may contact",
    text: "Every lead carries its consent history. Export only the buyers who agreed to hear from you." },
];

// Each step is a capture of the real screen, filled with a made-up builder, Lakeview Developers.
const STEPS = [
  { img: "/landing/builder-step-signup.jpg", tag: "One workspace per company", title: "Create your builder account",
    text: "Sign up and pick the company you work for. Your team joins the same workspace.",
    alt: "The sign-up form with Builder chosen and the company set to Lakeview Developers, Bengaluru" },
  { img: "/landing/builder-step-listings.jpg", tag: "You choose what's live", title: "Add your projects",
    text: "Photos, units, prices and documents. Switch each listing live when it's ready for buyers.",
    alt: "Three project listings with cover photos, how complete each one is, what's left to add and a switch to make it live" },
  { img: "/landing/builder-step-board.jpg", tag: "One board", title: "Reply to buyers",
    text: "Book visits, send the docket and follow every request until the buyer decides.",
    alt: "The enquiries board with requests in New, Working, Visit booked and Won, each with its next step" },
];

const WHY = [
  ["Buyers who've done their homework", "They've seen the ward, the schools, the metro and the price range before they ask you about a visit."],
  ["One map for planning and selling", "The data that tells buyers about an area tells you where interest is and what's already there."],
  ["RERA up front", "Registration numbers sit on every card and project page, so serious buyers find them straight away."],
  ["Consent built in", "Buyers choose whether builders may contact them, and can change it any time. You see what they chose."],
];

export default function Builders() {
  const navigate = useNavigate();
  useEffect(() => { document.title = "PropClue for builders and developers"; return () => { document.title = "PropClue"; }; }, []);
  const { user } = useAuth();
  const signedInBuilder = user?.role === "builder" || user?.role === "admin";
  const primary = () => navigate(signedInBuilder ? "/builder" : "/signup?role=builder");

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
        <section className="b-hero">
          <div className="b-hero-inner">
            <div className="b-hero-copy">
              <p className="eyebrow light">PropClue for builders and developers</p>
              <h1>Know where to build next, and sell to buyers who know the area.</h1>
              <p className="b-lede">The same map buyers use shows you where demand is, what's already built, who lives there and what's coming in metro and roads. Your listings, buyers' requests and where they're looking sit in one workspace.</p>
              <div className="l-actions">
                <Button tone="primary" size="lg" onClick={primary}>{signedInBuilder ? "Open your workspace" : "Create a builder account"}</Button>
                {!user && <Button tone="ghost" size="lg" className="on-dark" onClick={() => navigate("/signin?next=/builder")}>Sign in</Button>}
              </div>
            </div>
            <div className="b-hero-art"><BuilderHero /></div>
          </div>
        </section>

        <section className="l-section">
          <div className="l-head">
            <p className="eyebrow">What you get</p>
            <h2>Everything after "I'm interested", in one place</h2>
            <p>From a buyer's first question to the site visit, with the tools a sales team uses every day.</p>
          </div>
          <div className="purposes">
            {OFFERINGS.map((o) => (
              <article key={o.title} className="purpose">
                <div className="purpose-art">{o.scene}</div>
                <h3>{o.title}</h3>
                <p>{o.text}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="l-section">
          <div className="l-head">
            <p className="eyebrow">Plan your next project</p>
            <h2>Where to build, and what to build there</h2>
            <p>Pick a home size and budget. Site insights sets buyer demand against what's already offered, and compares candidate areas side by side.</p>
          </div>
          <div className="purposes">
            <article className="purpose">
              <div className="purpose-art"><DemandScene /></div>
              <h3>Demand by area and budget</h3>
              <p>See which areas buyers ask about, at what budgets and sizes, so you can match a project to people who are already looking.</p>
            </article>
            <article className="purpose">
              <div className="purpose-art"><NeighbourhoodScene /></div>
              <h3>What's already there</h3>
              <p>Projects and localities in each ward, official ward population, and the schools, hospitals, offices and metro lines around any site, open and planned.</p>
            </article>
            <article className="purpose">
              <div className="purpose-art"><InvestScene /></div>
              <h3>Prices and rents by area</h3>
              <p>Price per sq ft, rent and yield across areas, to test a project's pricing. Most of these are estimates today, and they're labelled as estimates.</p>
            </article>
          </div>
          <div className="l-actions centre">
            <Button tone="primary" size="lg" onClick={() => navigate(signedInBuilder ? "/builder/sites" : "/signup?role=builder")}>
              {signedInBuilder ? "Open site insights" : "Try site insights"}
            </Button>
          </div>
          <p className="not-yet"><b>Not available yet:</b> land parcels and survey records, guidance values and registered sale prices. Each needs official or licensed data, and we'll add them as access is agreed.</p>
        </section>

        <section className="l-band">
          <div className="l-split">
            <div className="l-copy">
              <p className="eyebrow light">Your workspace</p>
              <h2>A sales desk that keeps up with every buyer</h2>
              <ul className="ticks">
                <li>Requests grouped by stage, with the full history of each one</li>
                <li>Book a visit date and send the buyer the details in one step</li>
                <li>Buyer demand on a map, with real requests shown apart from samples</li>
                <li>Portfolio, listings, campaigns and leads in the same place</li>
              </ul>
              <div className="l-actions">
                <Button tone="primary" size="lg" onClick={primary}>{signedInBuilder ? "Open your workspace" : "Get started"}</Button>
              </div>
            </div>
            {/* A real capture of the enquiries board, filled with a made-up builder and buyers. */}
            <figure className="shot shot-solo">
              <div className="shot-window">
                <div className="shot-bar"><i /><i /><i /><span>demo.propclue.com/builder</span></div>
                <img src="/landing/builder-workspace.jpg" width="1600" height="1000" loading="lazy" decoding="async"
                  alt="The enquiries board: counts of requests waiting, visits coming up and won, then each buyer's request in New, Working, Visit booked or Won with its next step" />
              </div>
            </figure>
          </div>
        </section>

        <section className="l-section">
          <div className="l-head">
            <p className="eyebrow">How it works</p>
            <h2>From sign-up to your first visit</h2>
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
            <p className="eyebrow">Why PropClue</p>
            <h2>Better conversations with better-informed buyers</h2>
          </div>
          <div className="different">
            {WHY.map(([title, text]) => (
              <div key={title} className="diff">
                <span className="diff-tick" aria-hidden="true">✓</span>
                <div><b>{title}</b><p>{text}</p></div>
              </div>
            ))}
          </div>
        </section>

        <section className="l-cta">
          <h2>Plan it, list it, sell it on PropClue</h2>
          <p>Create a builder account to see demand around your sites, add your projects and answer buyers who already know the area.</p>
          <div className="l-actions centre">
            <Button tone="primary" size="lg" onClick={primary}>{signedInBuilder ? "Open your workspace" : "Create a builder account"}</Button>
            <Button tone="secondary" size="lg" onClick={() => navigate("/")}>See what buyers see</Button>
          </div>
        </section>
      </main>

      <footer className="landing-foot">
        <div className="foot-cols">
          <div className="foot-brand"><Brand /><p>Locality intelligence for home buyers, and a workspace for the builders who serve them.</p></div>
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
