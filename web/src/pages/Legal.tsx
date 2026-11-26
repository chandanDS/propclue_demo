// Privacy policy, terms of use and the disclaimer shown beside area figures (T23).
// Written to match what the app actually stores and does. The owner's legal review is pending,
// and the pages say so until it is done: set REVIEWED once it is.
import { useEffect, type ReactNode } from "react";
import { Link } from "react-router";
import { AppShell, PageTitle } from "../shell/AppShell";
import "./legal.css";

const UPDATED = "26 November 2026";
const REVIEWED = false;

function Page({ title, lede, children }: { title: string; lede: string; children: ReactNode }) {
  useEffect(() => { document.title = `${title} · PropClue`; return () => { document.title = "PropClue"; }; }, [title]);
  return (
    <AppShell>
      <PageTitle title={title}>{lede}</PageTitle>
      <article className="legal">
        <p className="legal-meta">Last updated {UPDATED}.{REVIEWED ? "" : " This text is awaiting PropClue's legal review and may change before launch."}</p>
        {children}
        <p className="legal-links"><Link to="/legal/privacy">Privacy policy</Link> · <Link to="/legal/terms">Terms of use</Link></p>
      </article>
    </AppShell>
  );
}

export function PrivacyPolicy() {
  return (
    <Page title="Privacy policy" lede="What PropClue keeps about you, why, who sees it, and how to change or remove it.">
      <h2>What we keep</h2>
      <ul>
        <li>Your account: name, email, the role you chose (buyer, builder or channel partner) and your city. Your password is stored only as a bcrypt hash, so nobody at PropClue can read it.</li>
        <li>Your answers to the first-visit questions, such as budget, home size and the places that matter to you. If you answer before creating an account, they stay in your browser until you sign up.</li>
        <li>What you save and ask for: favourite homes, saved areas, comparisons, recent searches, map pins, and enquiries or site visit requests, including the phone number and message you give with them.</li>
        <li>Your privacy choices, each with the date you made it.</li>
        <li>A sign-in record for each device you use, so you can sign out everywhere.</li>
      </ul>

      <h2>Why we keep it</h2>
      <ul>
        <li>To run your account and keep you signed in.</li>
        <li>To show homes and areas that fit what you told us.</li>
        <li>To send your enquiry to the builder you chose and show you its progress.</li>
        <li>For product analytics and builder marketing, only if you allowed them on your <Link to="/privacy">privacy page</Link>.</li>
      </ul>

      <h2>Who sees it</h2>
      <ul>
        <li>The builder you send an enquiry or visit request to sees that request. They see your name, phone and email only while "Share contact details on builder enquiries" is on.</li>
        <li>A channel partner who refers you sees the referral and its status.</li>
        <li>PropClue's own team, to run the service and answer support questions.</li>
        <li>We don't sell your data.</li>
      </ul>

      <h2>Services we use</h2>
      <ul>
        <li>Google Cloud hosts the app and its database in India (Mumbai region).</li>
        <li>Cloudflare carries traffic to the site and protects it from attacks.</li>
        <li>OpenFreeMap serves the map background. Your browser asks it for map tiles directly, so it sees your IP address.</li>
        <li>"See on Google Maps" links open Google Maps only when you click them.</li>
      </ul>

      <h2>Cookies and browser storage</h2>
      <p>PropClue sets one cookie, <code>pc_session</code>, to keep you signed in. It can't be read by scripts on the page. Your browser also keeps your answers, compare lists and view choices on this device. Signing out clears them.</p>

      <h2>Your choices and rights</h2>
      <ul>
        <li>Change what you allow at any time on your <Link to="/privacy">privacy page</Link>. Every change is kept with its date.</li>
        <li>Download a copy of everything we hold about you from the same page.</li>
        <li>Delete your account from the same page. Your sign-in, answers, saved items, searches and notifications are removed. Builders you contacted keep the request, without your name, phone or email.</li>
      </ul>

      <h2>How long we keep it</h2>
      <p>For as long as your account is open. When you delete it, your records go straight away. A sign-in stops working 14 days after you sign in.</p>
    </Page>
  );
}

export function Terms() {
  return (
    <Page title="Terms of use" lede="The rules for using PropClue, and what you can and can't rely on.">
      <h2>What PropClue is</h2>
      <p>PropClue shows information about places in India's cities: boundaries, nearby schools, hospitals, metro and roads, area prices, and homes listed by builders. It helps you research. It doesn't sell homes, act as a broker, or give financial, legal or tax advice.</p>

      <h2>How far you can rely on the figures</h2>
      <ul>
        <li>Every figure carries a label. <b>Measured</b> comes from an official record or an open dataset such as OpenStreetMap. <b>Derived</b> is worked out from measured values. <b>Estimated</b> follows a stated rule. <b>Generated</b> was produced by an AI model and hasn't been checked. <b>Sample</b> is demonstration data.</li>
        <li>Many area figures today are generated estimates. Check them before you rely on them.</li>
        <li>Before you buy, check the project's RERA registration, the title documents and the approvals yourself, or with a lawyer.</li>
      </ul>

      <h2>Listings and builders</h2>
      <p>Builders write their own listings and are responsible for them. PropClue doesn't guarantee prices, availability, possession dates or anything a builder says. When you send an enquiry, you deal with the builder directly.</p>

      <h2>Your account</h2>
      <ul>
        <li>Give your real name and an email you can open. Keep your password to yourself.</li>
        <li>If you sign up as a builder or channel partner, name the company you really work for.</li>
        <li>Don't use PropClue to send spam, copy its data in bulk, or get around its security. We may close accounts that do.</li>
      </ul>

      <h2>Map data and credits</h2>
      <p>Places, roads and metro come from OpenStreetMap, © OpenStreetMap contributors, under the Open Database Licence. Boundaries come from DataMeet (CC BY 4.0) and the GBA ward map via OpenCity. The map background is from OpenFreeMap.</p>

      <h2>Changes</h2>
      <p>We'll update these terms as PropClue changes, and show the date at the top. Using PropClue after a change means you accept the new terms.</p>
    </Page>
  );
}

/** One line under area and project figures: what the numbers are and aren't. */
export function Disclaimer() {
  return (
    <p className="disclaimer">
      Information for research, not financial or legal advice. Check RERA registration and title documents before you buy. <Link to="/legal/terms">How far to rely on these figures</Link>
    </p>
  );
}
