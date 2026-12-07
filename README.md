# PropClue demo

PropClue is a Streamlit product demo for Indian real-estate discovery and buyer engagement. The buyer's **Live database** views read the actual local PropClue PostgreSQL catalogue and MongoDB area records. The buyer-builder workflow, activity, and campaign walkthrough remains synthetic demo data.

> **Source records are not verification.** The connected databases may include estimated or AI-generated locality fields and unverified catalogue records. The app does not confirm listing freshness, transaction prices, ownership, approvals, legal status, or investment forecasts. Do not use it for legal, financial, lending, or investment decisions.

## Buyer shortlist and property comparisons

In **Search**, each project card has a heart to save it as a favourite and a **Compare** toggle. Once you add projects, **Compare N projects** above the results opens the comparison. **View details** opens the project, including a sample 3D floor plan you can walk through. The comparison tray survives changes to search filters.

Set budget, workplace locality, commute limit, family needs, and school/hospital/transit/mall distance limits. Available source distances feed the comparison automatically; absent distances remain unknown. Commute can use locality-centroid straight-line distance, explicitly labelled as an approximation. Stored locality metro distance is used only when present. Manual distance-entry dropdowns have been removed; buyer-supplied measurements in older saved comparisons retain their provenance. Synthetic map POIs never feed the comparison score.

The generated decision brief is an explainable rules model, not a hosted LLM or a calibrated purchase probability. It displays preference fit, weighted evidence confidence, the evidence-adjusted final shortlist score, trade-offs and missing information. **Save property comparison & insight** persists a buyer-owned snapshot in the workflow database. Reopen it from **Dashboard → Comparisons** to restore the criteria and inputs and refresh source facts. Favourites and comparisons use `DATABASE_URL`; the default local SQLite storage on Streamlit Cloud is ephemeral across server rebuilds. Configure a durable writable workflow database for persistence across deployments.

## Run locally

You need Python 3.11 or newer and PostgreSQL 17. MongoDB is not needed: the area profiles are
in PostgreSQL too.

### 1. Load the catalogue database

`seed/propclue_catalogue.sql.gz` holds the PropClue catalogue: 13 cities, 1,782 areas,
56 projects, 59 top builders and 1,077 area profiles. It has no user accounts or other
personal data. Empty project fields are filled with sample values for demos, and the app
marks them as sample data (see "Sample project data" below).

On macOS:

```sh
brew install postgresql@17
# Run it on port 5433, the app's default, so it doesn't clash with another PostgreSQL.
sed -i '' 's/^#\{0,1\}port = .*/port = 5433/' /opt/homebrew/var/postgresql@17/postgresql.conf
brew services start postgresql@17
export PATH="/opt/homebrew/opt/postgresql@17/bin:$PATH"
psql -p 5433 -d postgres -c "CREATE ROLE postgres LOGIN SUPERUSER PASSWORD 'postgres'"
deploy/scripts/load_local_seed.sh
```

On Windows, install PostgreSQL 17 from postgresql.org and choose port 5433 during setup (or
set `PROPCLUE_SOURCE_DATABASE_URL` to your port). Then, in PowerShell:

```powershell
createdb -U postgres -p 5433 propcluev1
# Use 7-Zip or Git Bash to unzip the seed, then load it:
psql -U postgres -p 5433 -d propcluev1 -f seed\propclue_catalogue.sql
```

### 2. Run the app

```sh
python3 -m venv .venv
source .venv/bin/activate            # Windows: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
streamlit run app.py
```

Open <http://localhost:8501>. On first run, the app creates `data/propclue_demo.db` and seeds
the synthetic buyer, builder and campaign records; this can take a minute. The app reads the
catalogue from `postgresql+psycopg://postgres:postgres@localhost:5433/propcluev1`. Set
`PROPCLUE_SOURCE_DATABASE_URL` to use another address.

To sign in with the seeded demo accounts (`demo.buyer@propclue.test`,
`demo.builder@propclue.test`, `demo.admin@propclue.test`), set a password for them in
`.streamlit/secrets.toml`, which Git ignores:

```toml
PROPCLUE_DEMO_PASSWORD = "choose-a-local-password"
PROPCLUE_SHOW_RESET_LINKS = "1"   # show password reset links on screen, since email isn't connected
```

Or create your own account from the sign-up screen.

For a local demo without a reachable catalogue database, add these settings to the ignored
`.env.local` file in the project root and restart the API:

```dotenv
PROPCLUE_DEMO_MODE=1
PROPCLUE_SOURCE_SNAPSHOT=seed/propclue_catalogue.sql.gz
PROPCLUE_LOCAL_ASSETS_DIR=data/test-uploads
```

This reads the bundled public catalogue snapshot and enables labelled sample builder
requests and campaigns. It does not copy accounts or activity from the hosted demo.
Builder-created projects still require admin review before publication. Explicit process
environment settings take priority; `PROPCLUE_DEMO_MODE=0` disables snapshot/demo access.
`PROPCLUE_LOCAL_ASSETS_DIR` enables local test uploads when no GCS bucket is configured.
Files retain the same owner, admin and approved-publication access checks. Keep the upload
directory when restarting the API; these files are local and are not synced to the hosted demo.

### Sample project data

`deploy/scripts/fill_demo_listings.py` fills empty project fields with plausible sample
values: prices from the area's price per sq ft, units, construction status, possession,
address and a `DEMO-` RERA number. It also adds sample details the catalogue has no columns
for (configurations, carpet area, towers, floors, amenities, approved banks and more). Real
values are never changed, and the fields it filled are listed in `listings.demo_fields`.
It leaves project, brochure and floor plan links empty, because invented links would lead
nowhere. The seed already includes this; run the script only against a fresh catalogue.

### Project photos

Project cards show each project's cover photo from `listing_images`. Those files are in
PropClue's Supabase storage, which some Indian internet providers block, and the app
falls back to a generated skyline illustration when a photo can't load. To serve the photos
from somewhere else, copy the `listing-assets` files to your own storage and set
`PROPCLUE_MEDIA_BASE_URL` to its base address; the app swaps the Supabase host for it.

### Rebuilding the seed

The seed is a copy of the local catalogue with personal data removed: user accounts,
profiles, events, chat sessions, match runs, saved areas, waitlist sign-ups and LLM logs are
emptied, and `listings.builder_id` is cleared. The empty embeddings table and the pgvector
extension are dropped, so plain PostgreSQL can load it. Repeat those steps before
committing a new seed.

For Streamlit Cloud, add reachable database endpoints as app secrets. A database on your laptop is not reachable from Streamlit Cloud, so use a secured hosted endpoint or keep the live data view local.

```toml
PROPCLUE_SOURCE_DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@HOST:5432/propcluev1"
PROPCLUE_SOURCE_MONGODB_URI = "mongodb+srv://USER:PASSWORD@HOST/propcluev1"
```

For a self-hosted deployment that runs the app and both source databases together, see [deploy/README.md](deploy/README.md). It keeps database ports on loopback, separates demo workflow records from the read-only PropClue source, and includes local-only backup/restore steps.

### Accounts

People sign up with their name, email and a password. Signup offers Buyer, Builder and Channel Partner account types; builders receive a new private workspace. Passwords are hashed with bcrypt, the scheme the earlier PropClue backend used. After sign-up, a short step asks for the buyer's market and an opt-in (unticked by default) for activity tracking. Admin accounts cannot be created from the sign-up screen.

The React Forgot password flow queues a single-use reset email expiring after 30 minutes. It does not log or display reset links. Configure the transactional sender and worker described in docs/transactional-email.md. The older Streamlit-only preview setting is not used by the React API.

The seeded accounts `demo.buyer@propclue.test`, `demo.builder@propclue.test` and `demo.admin@propclue.test` can sign in only when `PROPCLUE_DEMO_PASSWORD` is set in `.streamlit/secrets.toml` or the environment. Keep that file out of Git.

### Persistence

Local mode uses SQLite. For a persistent hosted deployment, set `DATABASE_URL` to a PostgreSQL connection string in Streamlit Community Cloud app secrets. The app creates its tables on startup and seeds an empty database once. Without a hosted database, Streamlit Community Cloud's local filesystem can reset and demo changes may not persist across restarts.

```toml
# Add through Streamlit Cloud → App settings → Secrets (do not commit this file).
DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@HOST:5432/propclue"
```

## What works in this demo

- Email and password sign-up and sign-in for Buyer, Builder, and Channel partner accounts, with password reset. Signed-in pages share one header fixed to the top, with the account menu at the top right. Buyers get three pages: **Map** (filters and an area checklist in the sidebar, hover cards on the map), **Search** (catalogue filters, recent searches and an Ask AI panel) and **Compare** (up to three areas, colour-coded). Profile and Privacy sit in the account menu.
- Area research data (area_dna) can live in PostgreSQL instead of MongoDB. Load it with `deploy/scripts/load_area_dna_to_postgres.py`. The app reads PostgreSQL first and falls back to MongoDB.
- The Map drills from India to a state, district, area and project. One place is the active work area at a time; everything outside it is greyed. A breadcrumb on the map shows the zoom level and goes back to any earlier level. The panel shows the active area's averages, or the shape under the pointer, with a template that changes by level. State and district shapes come from DataMeet (CC BY 4.0), built by `deploy/scripts/build_boundaries.py` into `assets/geo/`. Area shapes are approximate: each district is divided by nearest area centre.
- The public landing page shows four compact connected-catalogue cards for projects, localities, stated units, and RERA-reference presence, plus three sign-in gated links into the buyer workspace.
- The selected live project detail includes an explainable, partial **Builder evidence score** using observed completed catalogue records, RERA-reference coverage, and a verified city-directory rank where available. It reports evidence coverage and does not infer lifetime project count or completed square footage. If `GOOGLE_PLACES_API_KEY` is configured, users can make an explicit one-time Google Places request; exact-name average rating can contribute to that view's score. Google data is not cached or persisted. Google API usage may be billable; public Terms of Use and a Privacy Policy are required before public use.
- Buyer enquiry form creates a project-scoped builder lead with a request ID, buyer-visible status, preferred follow-up channel, optional per-enquiry contact-email sharing, document requests, site-visit preference, and a 24-hour response target. The builder sees the routed request, can assign an owner, set follow-up deadlines, record contact attempts, schedule or complete visits, and mark booked or closed-lost outcomes. Both sides see the activity timeline.
- Builder lead outcome metrics separate buyer-submitted workflow requests from seeded sample leads. Response time, visits, bookings, and closed-lost counts use only workflow requests. Campaign delivery receipts remain explicitly unconnected.
- Builder inventory workspace separates Available, Reserved, and Sold sample units. Every row shows source, update time, and verification status; buyers see the same unit-level demo register on the project profile.
- Project evidence register shows source, source reference, check time, and verification status for RERA, title/EC, Khata, tax, technical/occupancy, bank approval, and price. All current rows are `Not connected` and `Unverified` until an authorized provider is integrated.
- Sign-in checks passwords, but there is no email verification, sign-in persistence across browser refreshes, or production access control review yet. Use synthetic data only.
- First-time sign-up supports buyer, builder and channel partner accounts. Admin access is not available through public signup. Preconfigured synthetic demo accounts remain separate from public sign-up.
- Channel partner workspace supports consent-confirmed referrals into the assigned builder's project pipeline. Buyers can later sign in with the referred email to track the request. Partner referrals appear in the builder's lead queue with partner attribution and activity history.
- Live database view with active listings and published localities from PostgreSQL plus a matching locality intelligence document from MongoDB. Remaining demo market and builder workflow modules are marked as demo data.
- Live market Map Explorer with pan/zoom, centroid-based radius search, listing-price and property-type filters, click-through locality details, and up-to-four-area comparison using PostgreSQL and MongoDB indicators. HSR Layout includes an isolated synthetic parcel/building overlay labeled `zoomedin_demo`; the builder acquisition map remains a labeled demo map.
- Project intelligence profiles, project saving, up-to-four project comparison, and CSV report downloads.
- 36-month asking-price and simulated-transaction series stored separately, rental indicators, supply, absorption, and enquiry charts.
- Transparent weighted locality demo score: connectivity 16%, employment access 14%, social infrastructure 13%, affordability 13%, price momentum 12%, rental demand 10%, supply-demand balance 10%, environmental quality 8%, and infrastructure certainty 4%.
- Consent-gated hover capture for buyer project/locality cards across Search Property, Map Intelligence, Market intelligence, and Compare & saved. Hover events appear in the buyer activity timeline and do not affect the buyer-intent score.
- Buyer event timeline and timestamped purpose-specific consent history.
- Buyer intent scoring with recency decay and a reason list. Scores use demo engagement events only.
- Builder portfolio filtering, consent-aware lead views, CSV export, segment filters, and simulated campaigns.
- Builder Portfolio MIS with a portfolio-project selector, daily/7/30/60/90-day simulated booking signals, engaged-lead and follow-up queues, inventory proxy, completion proxy, and current launch-stage records.
- Builder Market Intelligence combines market trends, synthetic land/development map points, and transparent pricing scenario cues. Owner/title/approval records, parcel boundaries, and actual plot availability are not connected.
- Buyer demand and campaigns share one builder workspace, with locality/project/activity segmentation and SMS/WhatsApp/voice-bot choices. Preview is simulation-only; optional live delivery sends one test message or call to a private configured destination, never to synthetic lead records.
- Persistent left-sidebar token indicator reports zero LLM calls/tokens with the current deterministic assistant.
- Buyer natural-language assistant embedded in project discovery, with synthetic QoQ/YoY and USP answers and explicit EC, Khata, title, dispute, tax, technical-clearance, and bank-document status; no paid LLM key is required.
- Discover filters for synthetic distance estimates to metro, IT parks, hospitals, malls and schools; project cards include synthetic USPs and same-locality/type/configuration price comparisons.
- Admin data coverage/licensing registry, audit records, and a guarded synthetic-data reset.
- SQLAlchemy workflow models work with local SQLite or a PostgreSQL `DATABASE_URL`; the PropClue source catalogue is queried separately in read-only mode.

## Current demo boundaries

- The demo uses a compact relational model for the core walkthrough, not every table in the full product brief. It does not include PostGIS, Alembic migrations, a separate FastAPI backend, payment workflows, or a production identity/consent governance service. The local persona switcher is for synthetic data only; configure OIDC, provision scoped users, and review consent/retention policy before using real buyer data.
- Demo events, enquiries, project values, legal statuses, environmental signals, infrastructure points, and buyer identities are generated. Live source localities/listings are separate from demo workflows. The live map uses locality centroids and straight-line radius calculations; project rows lack coordinates and the database contains no district polygons, building footprints, or parcel boundaries. HSR `zoomedin_demo` shapes and scenario metrics are illustrative only, not cadastral or listing records.
- Buyer-to-builder enquiry and status workflows are persisted in the demo database, but no email, phone, or WhatsApp notification is sent. The builder sees contact email only after the buyer explicitly shares it; withdrawing `builder_contact` consent hides it in the pipeline.
- Inventory state changes and evidence/source records are demo entries, not synchronized feeds. No official ownership, title, approval, bank, tax, RERA, price, or availability provider is connected, and the app cannot label a project legally verified.
- Builder booking counts, locality-allocated inventory, completion percentages, and land opportunity markers are display proxies generated for the prototype; they are not operational MIS or acquisition leads. Pricing cues use synthetic locality asking/supply/enquiry signals and omit live macroeconomic inputs.
- The assistant is deterministic and answers a small set of analytical question patterns from the database. It is not a general-purpose language model.
- AI usage currently reports zero LLM tokens: intent scoring is local Python, queries use parameterized SQLAlchemy, and insights are deterministic. Flood exposure demo values are synthetic seed placeholders, not calculated from real flood observations; the locality composite uses `100 - flood placeholder` as its environmental component.
- External providers are listed for evaluation only. The app reads the local PropClue database, but does not independently verify those records or connect to external provider APIs.

## Data provenance and procurement checklist

The in-app **Data coverage & licensing** page contains the source registry and demo substitute for each dataset.

| Priority | Dataset to evaluate | Example sources to assess | Demo substitute |
| --- | --- | --- | --- |
| Critical | State-specific transactions and market observations | Authorized registration-data providers; licensed transaction datasets | Synthetic asking and transaction-price series |
| Critical | Land records, encumbrances, title-document metadata | Authorized Karnataka/Delhi sources; Landeed or licensed legal-data providers | Synthetic due-diligence status fields |
| Critical | RERA/project approvals | Karnataka RERA, Delhi RERA, authorized providers | Synthetic project reference and document status |
| High | Project inventory, rental listings and availability | Builder feeds; licensed listing partners | Synthetic project and rent records |
| High | Building footprints and parcel data | Licensed imagery; authorized cadastral GIS; OpenStreetMap where permitted | Illustrative project points and coverage circles |
| High | Roads, transit, facilities and routing | OpenStreetMap, Google Maps Platform, Mapbox, or another licensed provider | Synthetic employment/transit markers |
| Medium–High | Land-use and environmental signals | Copernicus/Sentinel and licensed environmental data providers | Synthetic risk and locality scores |

Confirm the licence, allowed purpose, geographic scope, freshness, and redistribution terms before connecting any real data source. Do not scrape sites or bypass access controls.

## Architecture

```mermaid
flowchart LR
  U[Buyer / Builder / Admin] --> S[Streamlit UI]
  S --> A[SQLAlchemy data layer]
  A --> L[(SQLite local demo)]
  A --> P[(PostgreSQL hosted option)]
  S --> M[PyDeck map + Plotly analytics]
  S --> D[Synthetic seed + provenance registry]
```

## Data model (compact demo ER)

```mermaid
erDiagram
  BUILDERS ||--o{ USERS : has
  BUILDERS ||--o{ PROJECTS : owns_demo
  LOCALITIES ||--o{ PROJECTS : contains_demo
  LOCALITIES ||--o{ MARKET_OBSERVATIONS : tracks
  USERS ||--o{ USER_EVENTS : creates
  PROJECTS ||--o{ USER_EVENTS : relates_to
  USERS ||--o{ CONSENT_RECORDS : grants_or_withdraws
  USERS ||--o{ SAVED_PROPERTIES : saves
  PROJECTS ||--o{ SAVED_PROPERTIES : is_saved
  BUILDERS ||--o{ LEADS : receives_demo
  USERS ||--o{ LEADS : qualifies_demo
  USERS ||--o| CHANNEL_PARTNER_PROFILES : has
  USERS ||--o{ SIGNUP_REQUESTS : requests
  PROJECTS ||--o{ LEADS : relates_to
  LEADS ||--o{ LEAD_ACTIVITIES : tracks
  PROJECTS ||--o{ PROJECT_INVENTORY : lists_demo
  PROJECTS ||--o{ PROJECT_EVIDENCE : records_source_status
  BUILDERS ||--o{ CAMPAIGNS : simulates
  USERS ||--o{ AI_CONVERSATIONS : starts
  AI_CONVERSATIONS ||--o{ AI_MESSAGES : stores
  USERS ||--o{ AUDIT_LOGS : acts
```

## Map-first app (React, in progress)

The next PropClue is a full-screen map. It lives beside the Streamlit demo in this repository:
`api/` is a FastAPI layer over the same Python code, and `web/` is the React app (TypeScript,
Vite, MapLibre GL). The plan and its stages are in `docs/map-first-app.md`.

Run both, each in its own terminal:

```bash
.venv/bin/uvicorn api.main:app --port 8700 --reload --reload-dir api
cd web && npm install && npm run dev      # http://localhost:5173
```

The app reads the pipeline database (`PROPCLUE_DATA_DATABASE_URL`, default `propclue_data` on
port 5433), so run the pipelines first. API docs are at http://localhost:8700/api/docs.
`.venv/bin/python -m unittest tests.test_api` checks the endpoints; `npm run build` in `web/`
type-checks and builds.

## Builder project claims (React + Python)

Outside demo mode, project access is based only on staff-confirmed catalogue project IDs.
Builder accounts use **Your projects** (`/builder/projects`) to search the catalogue, explain
their connection to a project and submit a claim. Pending claims grant no access.
Admins use **Project claims** (`/admin/project-claims`) to confirm, send back with a note, or
remove an existing assignment with a reason. Only one account can hold a catalogue project.

Claims are tied to the submitting account, including for older accounts sharing a company
record. Confirmed IDs restrict enquiries, notifications, listing edits and submissions,
campaigns, leads, CSV exports and inventory updates. Admins can explicitly link an existing
project workspace when its older leads and inventory belong to the claimed project;
there is no automatic name-based migration. Without that link, older lead records remain hidden.
Builder sign-up creates a private workspace; users cannot join an existing company by selecting its name. Signing into a
different account clears the previous account's cached data.

`PROPCLUE_DEMO_MODE` is **off by default**. To enable the old name matching, stand-ins and sample
request controls for a deliberate demo only, set `$env:PROPCLUE_DEMO_MODE = "1"` before starting
the API. Never enable it in production. With the variable unset (or `0`), unmatched builders
see an empty workspace and the claims flow. Existing stand-in rows are kept but confer no access.
New tables are added by normal API startup; existing user and project tables are not replaced.

Verification: `.venv\Scripts\python.exe -m unittest tests.test_project_claims tests.test_listing_review tests.test_auth tests.test_enquiries`.

## Buyer availability controls (React + Python)

In **Portfolio → Edit details → What buyers see**, the builder can switch off **Show prices**,
**Take site visit requests**, or **Take enquiries**, then use **Save buyer controls**.
The controls take effect on the next public read, independently of staff content review.
Saving only these controls keeps an existing approval or pending content submission intact.
Publishing an older content submission cannot reset newer buyer controls.

Hidden prices are removed from Search cards, project pages, map pop-ups and hover cards,
unit price columns, comparison values and API data, including the portfolio pipeline output.
Visit and enquiry actions disappear independently. Direct request links are guarded too,
and the Python API returns 403 for a disabled request type even if a buyer left an old form open.
Existing requests and their timelines remain available. Re-enabling a control uses the last
approved listing content; it never publishes draft prices or other unreviewed edits.
Only the account authorised for a listing can change its controls. Catalogue-only projects
retain their existing defaults until a confirmed builder changes the controls.

The new `listing_buyer_controls` table is created on normal API startup. Public views retain
their existing 30-second refresh and focus refresh behaviour.

Verification: `.venv\Scripts\python.exe -m unittest tests.test_buyer_controls tests.test_buyer_listing_overlay tests.test_listing_review tests.test_project_claims`.

## Buyer listing data (React + Python)

Search, map markers, the map project pop-up, project pages and Compare resolve the same
current public listing. A staff-approved builder snapshot overrides catalogue details,
unit configurations and availability, unit prices, amenities, banks and maintenance.
Empty approved values clear the previous catalogue value instead of reviving stale data.
Saving a draft or a pending change still leaves the last approved public version intact.
Hidden/inactive managed listings are removed from public search, markers, detail endpoints
and comparisons, including when the map pipeline cache still contains an old record.

Catalogue projects without a confirmed builder remain visible with a **Catalogue details**
label and a notice that a confirmed builder is not maintaining them. Confirmed claims without
an approved listing update also retain the labelled catalogue version. Staff-approved builder
versions show **Builder details** and the review date. Catalogue sample labels are preserved.

Builder-created projects work in Search and Compare without a catalogue record. Enter both
map coordinates in the React listing editor to show a new project on the map; a location is
never invented. Existing map locations remain available for unchanged catalogue projects.
If a builder changes the city or area without supplying coordinates, the old map pin is withheld.
Nearby context from an older location is not reused for an updated pin.

Public listing queries refresh on mount, on window focus, and every 30 seconds while open.
Builder publications and visibility are read outside the source and map pipeline caches,
so a fresh request sees the latest approval or hide decision without restarting or running a pipeline.
Hidden prices are also removed from individual unit rows and the comparison API.

Verification: `.venv\Scripts\python.exe -m unittest tests.test_buyer_listing_overlay tests.test_listing_review tests.test_project_claims`.

## React listing review

Builders use **Portfolio → Edit details** to save a draft or submit a listing for review.
Submission requires a RERA number, project address and area, and a stored RERA certificate.
The Documents tab now stores new PDF, PNG, JPEG and WebP files (up to 25 MB each) in private Google Cloud Storage; existing workflow database documents remain readable. See docs/listing-assets.md for configuration.

PropClue staff with the existing admin role use **Listing reviews** (`/admin/reviews`).
They inspect the submitted snapshot and document downloads, confirm the RERA and document checks,
then approve and publish or send back with a required note. Builders see the result and staff note
in Portfolio and receive an in-app notification. Editing a pending submission replaces it;
an old staff browser tab cannot approve that replaced copy.

New listings stay hidden until approved. For edits, buyer search, detail, comparison and map
responses use the last approved snapshot, and the portfolio pipeline reads approved copies only.
Existing catalogue listings remain as their original catalogue version until their first approval;
they do not receive a staff-reviewed badge automatically. A builder can hide a live listing immediately.
Unapproved documents are restricted to their builder and staff; buyers can download only documents
in the current visible approved version. The new tables are created by normal API startup, without
replacing existing listing data. This workflow is implemented in React and the API, not Streamlit UI.

Run the isolated workflow tests with `.venv\Scripts\python.exe -m unittest tests.test_listing_review`.

## Data pipelines

`pipelines/` fetches every source, keeps the file as fetched, maps it onto one target schema and
stores each value as a dated fact with its source and method. The plan behind it is the
[PropClue data plan](https://claude.ai/artifact/Bn3iV5jnkMoPYUVG5tL9Tj); the live picture is the
Data pipelines tab of the [map plan](https://claude.ai/artifact/LsNH4iuggvpLTqxp2d7YzJ).

```bash
python -m pipelines init                 # create the propclue_data database and tables
python -m pipelines sources              # every source, its status and freshness
python -m pipelines run catalogue_projects
python -m pipelines run due              # every source whose cycle has passed
python -m pipelines queue-missing        # queue nearby-places work for projects without it
python -m pipelines worker               # take on-demand jobs (the app queues them)
python -m pipelines status --out s.json  # what the dashboard shows
```

- **Target schema**: `pipelines/schema.py`. A field no source fills still appears, so coverage shows the gap.
- **Sources**: `pipelines/sources/`. Running now: the PropClue catalogue (projects, localities,
  builders), Area DNA, the builder portfolio editor, DataMeet boundaries and OpenStreetMap for
  Bengaluru. Blocked or planned ones (Karnataka RERA, guidance values, RBI index, Census tables,
  health and school registries, licensed market data) are registered so the gaps stay visible.
- **Storage**: its own Postgres database, `PROPCLUE_DATA_DATABASE_URL` (locally `propclue_data` on
  localhost:5433). Schemas `registry` (sources, runs, steps), `core` (entities), `obs` (facts, never
  overwritten), `mart` (what the app reads) and `jobs` (the on-demand queue). Raw files go to
  `PROPCLUE_RAW_ROOT` (`data/raw/` locally, not in git). On the server the database is
  `propclue_demo_data` and raw files are in `/var/lib/propclue-demo/raw/<source>/<date>/`.
- **On demand**: the project pop-up's Nearby tab queues a job when a project has no nearby places
  yet. The worker fetches OpenStreetMap around it if needed and works out the nearest school,
  hospital, office, mall, restaurant, metro station and main road. Travel times are estimates until
  routing is added (T105).
- **On the server**: `propclue-demo-pipelines.timer` runs due sources hourly and
  `propclue-demo-worker` takes on-demand jobs. Logs: `journalctl -u propclue-demo-pipelines -u propclue-demo-worker`.

## Production: demo.propclue.com

Production runs on PropFTX's shared Google Cloud VM (`shared-prod-vm1`, project
`propftx-prod-508711`) behind Cloudflare. Local runs are unaffected: they keep reading the
Postgres on your own machine.

To ship the committed code, run this from the repository root (you need gcloud access to the
project):

```bash
CLOUDSDK_ACTIVE_CONFIG_NAME=propftx bash deploy/gcp/deploy-demo.sh
```

Add `--reload-seed` to also replace the hosted catalogue with `seed/propclue_catalogue.sql.gz`.

What the script sets up on the VM:

- The app runs as the `propclue-demo` user under systemd on 127.0.0.1:8601, with the same
  sandbox as the PropClue API. There's no Docker.
- It reads projects and areas from `propclue_demo_catalogue`, a copy of the seed, through a
  role that is read-only there. Accounts, favourites and saved comparisons go to
  `propclue_demo_app`. PropClue's live `propcluev1` database is never touched.
- The data pipelines write to `propclue_demo_data` and keep each fetched file under
  `/var/lib/propclue-demo/raw/`. Builder uploads have no storage yet; a Cloud Storage bucket is
  planned (T90).
- Settings, including the generated database password, live in `/etc/propclue-demo/app.env`
  on the VM, readable by root and the service only. They never go in git.
- nginx serves the site on 443 with the propclue.com Cloudflare origin certificate. The
  firewall only admits Cloudflare's addresses.
- The demo buyer and builder accounts get their own password, generated once and kept in
  `/etc/propclue-demo/demo-password` on the VM. The demo admin account stays switched off
  there (`PROPCLUE_DEMO_ACCOUNTS` lists the accounts to switch on).
- Visitors see a short error message, never a traceback. Read the service log with
  `sudo journalctl -u propclue-demo` on the VM.

## Deploy to Streamlit Community Cloud

Community Cloud deploys from a GitHub repository. Create or select a private repository for this demo, push this folder, connect GitHub to Community Cloud, then choose `app.py` as the entry point. Add `DATABASE_URL` under the app's Secrets settings if you want persistent cloud writes. Keep `.streamlit/secrets.toml`, database credentials, and other secrets out of Git. Set `PROPCLUE_DEMO_PASSWORD` there too if the seeded demo accounts should be able to sign in. Use only synthetic data; do not add real buyer contact or financial information.

### Optional Twilio test delivery

The app never sends automatically. To enable the manual **Send one live test via Twilio** action, add these values under Community Cloud **Settings → Secrets** (or local `.streamlit/secrets.toml`):

```toml
TWILIO_ACCOUNT_SID = "AC…"
TWILIO_AUTH_TOKEN = "…"
TWILIO_FROM_NUMBER = "+1…" # SMS and voice sender
TWILIO_WHATSAPP_FROM = "+1…" # WhatsApp-enabled Twilio sender
CAMPAIGN_RECEIVER_PHONE = "+<E.164 test destination>"
CAMPAIGN_SEND_PIN = "<private PIN>"
```

Do not add actual credentials, recipient numbers, or the PIN to GitHub or a public config file. Each manual action sends at most one message/call to the configured test destination, applies a five-minute per-session cooldown, and does not contact the synthetic lead audience. Twilio trial accounts may also require the recipient to be verified. SMS, WhatsApp, and voice require the corresponding enabled sender in Twilio. Delivery receipts are for that one test destination only and are not buyer campaign outcome data.

Use the app's **Share** settings to control whether it is public or private. The repository and app visibility are separate settings. A private Community Cloud app requires connected GitHub access and viewer permissions. See [Streamlit's deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy), [GitHub connection instructions](https://docs.streamlit.io/deploy/streamlit-community-cloud/get-started/connect-your-github-account), and [secrets management](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management).

## Reset demo records

Sign in as the demo admin, open **Platform overview**, check the reset confirmation, then click **Reset demo data**. This drops and recreates only the database configured for the app. Use a dedicated demo database; do not point this control at production data.

Private listing media: see [GCS setup and upload workflow](docs/listing-assets.md). New uploads require a configured private bucket; cloud credentials are never sent to React.

### T91: buyer media

Uploaded photos populate search-card strips and the full project carousel after approval. Details includes image and PDF floor plans. The 3D view loads the builder's GLB or self-contained glTF model, with orbit/zoom controls, model selection, retry and download. No model published means an explicit empty state; the sample 2 BHK is no longer used in the React project page. Inline previews stream through the API using current publication access checks; GCS CORS is not required. See docs/listing-assets.md.

### T96: transactional emails

Reset emails, builder new-request emails and buyer status-change emails use a durable outbox with a separate Resend worker. Request notifications have account settings and no-login unsubscribe; password resets remain essential. PropFTX domain/SPF/DKIM setup, secrets and worker deployment are documented in [transactional email setup](docs/transactional-email.md). No provider or DNS credentials are included.

### T97: grounded questions with Groq

React buyers can ask from the map or the page-header Ask PropClue dialog (scoped to the current project where applicable). Both accept typed/voice questions and offer spoken answers. Groq selects evidence IDs from public PropClue records; Python renders the original values with source/method labels, and missing details say Not available. Keys remain server-side. See [grounding, voice and deployment notes](docs/grounded-assistant.md).

### Customer care fulfilment

React request cards now offer buyer-controlled email/WhatsApp, cab and loan permissions, with a delivery/booking history. The builder customer-care dialog queues real provider jobs rather than fabricated trips or sent notices. A separate worker sends approved dockets/locations, submits consented partner bookings/referrals and schedules 24-hour/2-hour visit reminders. Provider configuration and the selected cab/loan API integration remain required for live fulfilment. See [customer-care setup and partner contract](docs/customer-care.md).


### T100 measured buyer demand (React + Python)

Builder > Buyer demand now defaults to measured area-level activity. The API records
consenting signed-in buyers' explicit area searches / exact area or project-name searches,
project and area saves, enquiries and visit requests. Broad search-result impressions,
approximate geographic matches, staff accounts and seeded `@propclue.test` accounts do
not count. Recording is disabled in explicit demo mode. Repeated actions count as one
buyer per area and signal within the reporting period.

The `buyer_area_activity` table is created by normal API table initialization. No external
credentials or migration of existing columns are required. Recording is prospective:
legacy sample demand, old free-text history and inferred buyer personas are not backfilled.
The report covers the last 30 completed UTC days, excluding today. It honors the latest
analytics consent at collection and reporting time.

`PROPCLUE_DEMAND_MIN_BUYERS=10` sets the minimum distinct-buyer cohort, with a hard
floor of 5. Every area and signal needs that minimum independently; smaller groups are
omitted or shown as "Not published", including zero. Published counts are ranges of that
width (for example, 10–19). Totals deduplicate buyers across published cells, rather than
adding area figures. There are no buyer-level records, raw queries, demographic filters,
arbitrary reporting windows or inferred budget averages in the demand response. Activity
older than 90 days is pruned on subsequent recording; reporting always limits to 30 days.

Generated sample preview is a separate, explicitly selected source available only when
`PROPCLUE_DEMO_MODE=1`; it is never mixed into measured figures or used as an empty-state
fallback. The older size/budget Site insights simulation is sample-only and no longer
reads individual buyer requests. Use Buyer demand for measured figures.

Validation: `python -m unittest tests.test_demand_measurement`, plus the existing isolated
Python regression suite, `cd web; npm test`, and `npm run build`.


### T100 synthetic validation on localhost

In explicit demo mode, Buyer demand opens the populated **Sample preview** by default.
Select **Measured buyer activity** to inspect actual eligible activity. Outside demo
mode the default remains measured; empty measured results never trigger sample fallback.

Run `python -m demand_validation --report results.json` using the repository virtual
environment. This creates `data/t100-validation.db`, separate from the application
database, with synthetic consenting/non-consenting buyers and eight privacy/window
scenarios. The command enables recording only in its own seeder process. In explicit
demo mode, open **Builder → Buyer demand → Demand source → T100 synthetic validation**
and select Bengaluru. The preview applies the real aggregation code, shows expected
versus actual results, and labels all figures **Sample**. Its reporting date is fixed
to the seed date so the scenarios remain reproducible. No email or request jobs are
created. Choose a different `PROPCLUE_DEMAND_VALIDATION_DB` to create a fresh fixture.

Landing-page and map autocomplete locality/project selections now record search
interest for eligible signed-in buyers with analytics consent. Typing, city selections
and demo activity do not record measured demand. Repeated actions deduplicate;
today's real activity is eligible from the next UTC day.

### T14 account security

For local Phase J validation, T14 can be deferred using
`powershell -ExecutionPolicy Bypass -File .\deploy\local\start-phase-j.ps1`.
This localhost-only mode keeps existing password sign-in, restores 14-day access sessions,
and disables T14 refresh tokens and attempt limits. Add `-EnableT14` to that command to
restore T14. Deployment defaults remain secure. See the temporary-deferral section in
`docs/authentication-security.md`.

See [authentication security](docs/authentication-security.md). Set a private
`PROPCLUE_AUTH_SECRET` (at least 32 random bytes) before API startup; local development may
use ignored `.env.local`. Access sessions last at most one hour, remembered sign-in uses
rotating refresh tokens, and ordinary logout/password reset revoke every device. Authentication
and password-reset endpoints enforce ten attempts per rolling minute with shared database
counters. Existing long-lived cookies are invalidated by this change. OIDC/provider selection
with Amar has not been assumed; this implementation secures the existing account system.
