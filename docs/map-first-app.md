# Map-first PropClue: plan for the React app

Date: 26 November 2026. Owner: Amar. Tracker: phase K (T111 to T124) in PropFTX/propclue-map-tracker.

## Why

PropClue is a map you point at a place to learn what is known about it. The Streamlit demo
proved the flows, but every click reruns the page, the map is a component inside an iframe-like
box, and the look is hard to control. Brickfi's map shows the bar: a calm basemap, pill labels,
and a map that moves when the assistant names a place. We move the product to a React front end
with MapLibre GL, served by a small API over the Python code we already have.

## Shape of the system

```
web/   React + TypeScript + Vite + MapLibre GL      (the product)
api/   FastAPI, imports the existing Python modules  (the contract)
pipelines/, auth.py, database.py                     (unchanged, shared with Streamlit)
```

- One repository. The API imports `auth`, `database` and `pipelines` directly, so there is one
  copy of the rules. Streamlit keeps running from the same code until the React app replaces it.
- The API reads two databases. The pipeline database (`propclue_data`) has places, localities,
  projects, metro stations, places nearby, roads and the marts. The app database has accounts,
  sessions, favourites and saved searches.
- Sign-in uses the `user_sessions` table from T95. The API sets the token in an HttpOnly,
  Secure, SameSite=Lax cookie, which closes the one gap the Streamlit cookie had.
- The basemap is OpenFreeMap (free, no key, OpenStreetMap data). We start from its Positron
  style and restyle it in our palette. Satellite comes later from a licensed provider.
- In development, Vite proxies `/api` to uvicorn. In production nginx serves `web/dist` and
  proxies `/api` to uvicorn on localhost, on the same VM as today, behind Cloudflare.

## The map

| Zoom | What lights up under the mouse | Source today | Panel |
|---|---|---|---|
| below 5 | State | DataMeet states | State summary, data coverage |
| 5 to 8 | District | DataMeet Census 2011 districts | District summary: localities, projects, metro |
| 9 to 12 | Locality (a soft circle until shapes exist) | Catalogue localities | Area report fields |
| 11 and up | Projects as pill labels, metro stations | Catalogue, OSM | Project card and nearby context |
| 13 and up | Places nearby on request (schools, hospitals, malls) | OSM | Distance and minutes |
| 15 and up | Parcel | Not loaded yet (KSRSAC, T-stories in phase B) | Land facts |

Rules that carry over from the map plan:
- Every panel shows all its field titles. A missing value says "Not available" in orange.
- Every value carries its method (measured, derived, estimated, builder, sample, generated)
  and its source and date, one hover away.
- Generated figures are labelled as generated. Nothing from `random.uniform` ships.

Layers the user can switch: boundaries, localities, projects, metro, places nearby, price
colouring. Each layer is a MapLibre style layer, so turning one on or off costs nothing.

## Stages

Each stage ends with something that runs and is checked at desktop and 390px phone width.

1. **API foundation (T111, T112).** FastAPI app, settings, health, CORS for development, error
   format, OpenAPI. Read endpoints: places as GeoJSON by level, one place with its summary,
   localities, projects, one project with card and nearby context, metro stations, search.
   Tests with the FastAPI test client.
2. **Web shell and map (T113).** Vite, React, TypeScript, React Router, TanStack Query,
   MapLibre GL. Full-screen map, search box on top, panel on the right (a bottom sheet on a
   phone), layer menu, zoom controls, breadcrumb. Design tokens in one CSS file.
3. **Zoom ladder with real data (T114).** State and district shapes with hover highlight via
   feature state, click to fly in, locality circles, project pills, metro stations, places
   nearby around a selected project.
4. **Panels (T115).** Place panel, locality panel, project panel with every field title and the
   method and source of each value.
5. **Search (T116).** One box for states, districts, localities and projects. Arrow keys, enter
   to fly there.
6. **Accounts (T117).** Sign in, sign up, sign out, reset, stay signed in, with the HttpOnly
   cookie. Same rules and tables as Streamlit, so an account works in both.
7. **Favourites, saved searches and compare (T118).** The buyer pages from phase J, on the map.
8. **Assistant beside the map (T119; superseded by T97).** The React map and general assistant now use grounded Groq evidence selection; see `docs/grounded-assistant.md`. The earlier design below described the rule-based assistant. When it
   names places or projects, the map flies there and highlights them. An LLM comes later.
9. **Landing page (T120).** Search first, then into the map.
10. **Builder workspace (T121).** Portfolio, listings and enquiries pages from phase J.
11. **Deploy (T122).** API as a systemd unit, nginx for the static build, a new hostname behind
    Cloudflare. No new open ports.
12. **Vector tiles (T123).** Once locality shapes and parcels arrive, serve them as tiles.
13. **Retire Streamlit (T124).** When the React app covers what people use.

## Progress (26 November 2026)

Running locally on branch `amar/map-first-app`, not yet deployed:

- Map: the zoom ladder from India to Bengaluru's official GBA wards (369 wards, 5 corporations),
  locality areas elsewhere, project pills with the buyer's fit score, metro, places nearby,
  amenities menu, fit score with lines to the nearest places, 3D buildings, Ask PropClue.
- Buyers: first-visit questions, landing, search, project page, compare, saved, privacy.
- Builders, channel partners and admins: every Streamlit page.
- Accounts: shared with Streamlit, HttpOnly session cookie.

Next: metro line colours (the OSM extract change runs on the server), deploy (T122), then
retire Streamlit (T124).

## Not in scope yet

City, zone and ward shapes, locality polygons and parcels need the data work in phases B and C.
The map is built so each arrives as a new layer and a new rung, without changing the shell.

## Working rules

- No Docker. Node 22 and the existing Python virtual environment.
- No secrets in the repository. Settings come from environment variables, as in Streamlit.
- Never touch the live `propcluev1` database.
- All copy follows the Greyquill writing rules: no dashes as punctuation, sentence case, plain.
