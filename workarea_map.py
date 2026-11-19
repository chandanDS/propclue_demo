"""The map page: drill from India to a state, district, area and project.

Layout follows the PropClue map plan (artifact "PropClue map plan", Screens tab):
one active work area at a time, everything outside it greyed, its children highlighted on
hover and opened on click, a zoom-level chip and breadcrumb on the map, and a panel whose
template changes with the level. The panel floats over the map so the map stays visible.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import Any

import pandas as pd
import streamlit as st

import workarea as wa

CHOROPLETH = ["#e9efe6", "#c9ddc4", "#9ec59a", "#6aa572", "#3f7d53"]
NO_DATA = "#fdeedf"
COLOUR_BY = {"Overall score": "overall", "Apartment price": "price_psf", "Projects listed": "projects"}


@st.cache_resource(show_spinner=False)
def boundaries() -> wa.Boundaries:
    return wa.load_boundaries()


@st.cache_data(show_spinner=False)
def _placements(points: tuple[tuple[str, float, float], ...]) -> dict[str, str]:
    return wa.place_areas(boundaries(), [{"slug": s, "latitude": lat, "longitude": lon} for s, lat, lon in points])


@st.cache_resource(show_spinner=False)
def _cells(district_id: str, points: tuple[tuple[str, float, float], ...]) -> dict[str, Any]:
    areas = [{"slug": s, "latitude": lat, "longitude": lon} for s, lat, lon in points]
    return wa.area_cells(boundaries().districts[district_id]["geometry"], areas)


def _bounds(geometry) -> list[list[float]]:
    west, south, east, north = geometry.bounds
    return [[south, west], [north, east]]


def _panel(level: str, name: str, subtitle: str, sections) -> dict:
    out = []
    for title, rows in sections:
        items = []
        for label, value in rows:
            if value == wa.DOES_NOT_APPLY:
                items.append({"t": label, "v": "Does not apply", "s": "dna"})
            elif value is None:
                items.append({"t": label, "v": "Not available", "s": "na"})
            else:
                items.append({"t": label, "v": str(value), "s": "ok"})
        out.append({"title": title, "rows": items})
    return {"level": wa.LEVEL_LABELS[level], "name": name, "subtitle": subtitle, "sections": out}


def _colours(values: list[float | None]) -> list[str]:
    known = sorted(v for v in values if v is not None)
    if not known:
        return [NO_DATA] * len(values)
    def bucket(value):
        if value is None:
            return NO_DATA
        if known[-1] == known[0]:
            return CHOROPLETH[2]
        rank = sum(1 for k in known if k <= value) / len(known)
        return CHOROPLETH[min(4, int(rank * 5 - 1e-9))]
    return [bucket(v) for v in values]


def _price_text(row, money: Callable) -> str | None:
    values = [v for v in (row.get("price_min"), row.get("price_max")) if pd.notna(v)]
    return " to ".join(money(v, True) for v in values) if values else None


class Model:
    """Everything the page needs for one render: places, figures and the active path."""

    def __init__(self, localities: pd.DataFrame, listings: pd.DataFrame, highlights_loader: Callable):
        self.b = boundaries()
        located = localities.dropna(subset=["latitude", "longitude"])
        points = tuple((str(r.slug), float(r.latitude), float(r.longitude)) for r in located.itertuples(index=False))
        self.points = {p[0]: p for p in points}
        self.placed = _placements(points)
        self.localities = {str(r.slug): r for r in localities.itertuples(index=False)}
        figures = highlights_loader(tuple(sorted(self.placed))) or {}
        counts = listings["locality_match_slug"].dropna().astype(str).value_counts().to_dict() if not listings.empty else {}
        self.listings = listings
        self.areas: dict[str, dict] = {}
        for slug, district_id in self.placed.items():
            loc = self.localities[slug]
            fig = figures.get(slug, {})
            overall = wa._number(fig.get("overall"))
            if overall is None:
                composite = wa._number(getattr(loc, "composite_score", None))
                overall = composite / 10 if composite and composite > 10 else composite
            self.areas[slug] = {**fig, "slug": slug, "name": str(loc.name), "district_id": district_id,
                                "overall": overall, "projects": counts.get(slug, 0)}
        self.by_district: dict[str, list[str]] = {}
        for slug, district_id in self.placed.items():
            self.by_district.setdefault(district_id, []).append(slug)

    # ----- hierarchy -----
    def parent(self, node: str) -> str | None:
        if node == "india":
            return None
        if node.startswith("state-"):
            return "india"
        if node.startswith("district-"):
            return self.b.districts[node]["state_id"]
        if node.startswith("area:"):
            return self.placed.get(node[5:])
        if node.startswith("project:"):
            match = self.listings.loc[self.listings["id"].astype(str) == node[8:], "locality_match_slug"]
            return f"area:{match.iloc[0]}" if not match.empty and pd.notna(match.iloc[0]) else None
        return None

    def path_to(self, node: str) -> list[str]:
        path = [node]
        while (up := self.parent(path[0])) is not None:
            path.insert(0, up)
        return path if path[0] == "india" else ["india"]

    def valid(self, node: str) -> bool:
        if node == "india":
            return True
        if node.startswith("state-"):
            return node in self.b.states
        if node.startswith("district-"):
            return node in self.b.districts
        if node.startswith("area:"):
            return node[5:] in self.areas
        if node.startswith("project:"):
            return self.parent(node) is not None
        return False

    @staticmethod
    def level(node: str) -> str:
        if node == "india":
            return "country"
        return "state" if node.startswith("state-") else "district" if node.startswith("district-") else \
            "area" if node.startswith("area:") else "project"

    def name(self, node: str) -> str:
        level = self.level(node)
        if level == "country":
            return "India"
        if level == "state":
            return self.b.states[node]["name"]
        if level == "district":
            return self.b.districts[node]["name"]
        if level == "area":
            return self.areas[node[5:]]["name"]
        row = self.listings.loc[self.listings["id"].astype(str) == node[8:]]
        return str(row.iloc[0]["project_name"]) if not row.empty else "Project"

    def areas_under(self, node: str) -> list[dict]:
        level = self.level(node)
        if level == "country":
            return list(self.areas.values())
        if level == "state":
            return [a for a in self.areas.values() if self.b.districts[a["district_id"]]["state_id"] == node]
        if level == "district":
            return [self.areas[s] for s in self.by_district.get(node, [])]
        if level == "area":
            return [self.areas[node[5:]]]
        return []


def _active_geometry(model: "Model", active: str, level: str):
    if level == "country":
        return model.b.india
    if level == "state":
        return model.b.states[active]["geometry"]
    if level == "district":
        return model.b.districts[active]["geometry"]
    area_node = active if level == "area" else model.parent(active)
    district = model.placed[area_node[5:]]
    return _cells(district, tuple(sorted(model.points[s] for s in model.by_district[district])))[area_node[5:]]


def _district_for_market(model: Model, market_slug: str, localities: pd.DataFrame) -> str | None:
    slugs = localities.loc[localities["city_slug"] == market_slug, "slug"].astype(str)
    districts = Counter(model.placed[s] for s in slugs if s in model.placed)
    return districts.most_common(1)[0][0] if districts else None


def _goto_options(model: Model) -> dict[str, str]:
    options = {"india": "Country · India"}
    for sid, state in sorted(model.b.states.items(), key=lambda kv: kv[1]["name"]):
        options[sid] = f"State · {state['name']}"
    covered = {a["district_id"] for a in model.areas.values()}
    for did in sorted(covered, key=lambda d: model.b.districts[d]["name"]):
        state = model.b.states[model.b.districts[did]["state_id"]]["name"]
        options[did] = f"District · {model.b.districts[did]['name']}, {state}"
    for slug, area in sorted(model.areas.items(), key=lambda kv: kv[1]["name"]):
        options[f"area:{slug}"] = f"Area · {area['name']}, {model.b.districts[area['district_id']]['name']}"
    return options


def _article(word: str | None) -> str:
    return "an" if word and word[0] in "aeiou" else "a"


def _set_path(path: list[str]) -> None:
    st.session_state["wa-path"] = path


def render_map_page(*, localities: pd.DataFrame, listings: pd.DataFrame, market_slug: str,
                    highlights_loader: Callable, project_points: Callable, money: Callable) -> None:
    project_types = sorted(listings["project_type"].dropna().astype(str).unique().tolist())
    price_low = listings["price_min"].fillna(listings["price_max"])
    price_high = listings["price_max"].fillna(listings["price_min"])

    # ---- Sidebar: go to, filters, map options ----
    side = st.sidebar
    side.html("<div class='pc-side-title'>Go to</div>")
    model_all = Model(localities, listings, highlights_loader)
    options = _goto_options(model_all)
    path = st.session_state.get("wa-path")
    if st.session_state.get("wa-market") != market_slug or not path or not all(model_all.valid(n) for n in path):
        st.session_state["wa-market"] = market_slug
        district = _district_for_market(model_all, market_slug, localities)
        path = model_all.path_to(district) if district else ["india"]
        _set_path(path)

    def jump() -> None:
        choice = st.session_state.get("wa-goto")
        if choice:
            _set_path(model_all.path_to(choice))
        st.session_state["wa-goto"] = None
    side.selectbox("Go to", list(options), index=None, format_func=options.get, key="wa-goto", on_change=jump,
                   placeholder="Search a state, district or area", label_visibility="collapsed")

    side.html("<div class='pc-side-title'>Filters</div>")
    prices = pd.concat([price_low, price_high]).dropna().astype(float)
    filtered = listings.copy()
    if not prices.empty:
        lo = max(0.0, round(float(prices.min()) / 1e7, 1))
        hi = max(lo + 0.1, round(float(prices.max()) / 1e7, 1))
        price_range = side.slider("Price (₹ Cr)", lo, hi, (lo, hi), step=0.1, key="wa-price")
        include_unpriced = side.toggle("Include projects without a price", value=True, key="wa-unpriced")
        keep = (price_high >= price_range[0] * 1e7) & (price_low <= price_range[1] * 1e7)
        if include_unpriced:
            keep |= price_low.isna() & price_high.isna()
        filtered = filtered[keep]
    types = side.multiselect("Property type", project_types, default=project_types, key="wa-types")
    filtered = filtered[filtered["project_type"].isin(types)] if types else filtered.iloc[0:0]
    with side.expander("Map options", icon=":material/tune:"):
        colour_label = st.selectbox("Colour shapes by", list(COLOUR_BY), key="wa-colour")

    model = Model(localities, filtered, highlights_loader)
    active = path[-1]
    level = model.level(active)
    child_label = wa.CHILD_LABELS.get(level)

    # ---- Children of the active work area ----
    children: list[dict] = []
    if level == "country":
        for sid, state in model.b.states.items():
            children.append({"id": sid, "name": state["name"], "geometry": state["geometry"], "stats": wa.aggregate(model.areas_under(sid))})
    elif level == "state":
        for did, district in model.b.districts.items():
            if district["state_id"] == active:
                children.append({"id": did, "name": district["name"], "geometry": district["geometry"],
                                 "stats": wa.aggregate(model.areas_under(did))})
    elif level == "district":
        slugs = model.by_district.get(active, [])
        cells = _cells(active, tuple(sorted(model.points[s] for s in slugs)))
        for slug in slugs:
            if slug in cells:
                children.append({"id": f"area:{slug}", "name": model.areas[slug]["name"], "geometry": cells[slug], "area": model.areas[slug]})
    elif level == "area":
        slug = active[5:]
        area_listings = filtered[filtered["locality_match_slug"].astype(str) == slug]
        pins = project_points(area_listings, localities)
        for pin in (pins.to_dict("records") if not pins.empty else []):
            row = area_listings.loc[area_listings["id"] == pin["listing_id"]].iloc[0].to_dict()
            children.append({"id": f"project:{pin['listing_id']}", "name": pin["name"], "lat": pin["latitude"], "lon": pin["longitude"], "row": row})

    # ---- Children checklist (all ticked) ----
    children.sort(key=lambda c: c["name"].casefold())
    if children:
        keys = {c["id"]: f"wa-show-{c['id']}" for c in children}
        for key in keys.values():
            st.session_state.setdefault(key, True)
        side.divider()
        with side.container(horizontal=True, vertical_alignment="center", key="map-area-head"):
            shown = sum(1 for k in keys.values() if st.session_state[k])
            side_title = f"{child_label.capitalize()}s" if child_label else "Places"
            st.html(f"<div class='pc-side-title'>{side_title} <span>{shown} of {len(children)} shown</span></div>", width="content")
            st.space("stretch")
            all_clicked = st.button("All", key="wa-all", type="tertiary")
            none_clicked = st.button("None", key="wa-none", type="tertiary")
        if all_clicked or none_clicked:
            for key in keys.values():
                st.session_state[key] = bool(all_clicked)
            st.rerun()
        side.caption(f"Untick {_article(child_label)} {child_label} to hide it on the map and leave it out of the averages.")
        with side.container(height=min(420, 34 * len(children) + 16), border=False, key="map-area-list"):
            for child in children:
                st.checkbox(child["name"], key=keys[child["id"]])
        children = [c for c in children if st.session_state[keys[c["id"]]]]

    # ---- Panels and colours ----
    metric = COLOUR_BY[colour_label]
    if level in ("country", "state", "district"):
        if level == "district":
            values = [wa._number(c["area"].get(metric)) for c in children]
        else:
            values = [c["stats"].get(metric) if metric != "projects" else c["stats"]["projects"] or None for c in children]
        colours = _colours(values)
    else:
        colours = ["#2563eb"] * len(children)

    payload_children = []
    active_area = _active_geometry(model, active, level).area or 1.0
    for child, colour in zip(children, colours):
        if "area" in child:
            area = child["area"]
            sources = area.get("data_sources") or []
            source = "AI-generated estimate" if "ai_generated" in sources else "PropClue research data"
            panel = _panel("area", child["name"], f"Approximate boundary · {source}", wa.area_template(area))
        elif "stats" in child:
            child_level = model.level(child["id"])
            panel = _panel(child_level, child["name"], "Averages of the PropClue areas inside",
                           wa.region_template(child["stats"], wa.CHILD_LABELS[child_level]))
        else:
            row = child["row"]
            project = {"builder": row.get("builder_name"), "type": str(row.get("project_type") or "").replace("_", " ").capitalize() or None,
                       "status": str(row.get("construction_status") or "").replace("_", " ").capitalize() or None,
                       "price": _price_text(row, money), "units": row.get("units"), "rera": row.get("rera_number"),
                       "possession": row.get("possession_date") if pd.notna(row.get("possession_date")) else None}
            panel = _panel("project", child["name"], "Map point is approximate", wa.project_template(project))
        item = {"id": child["id"], "name": child["name"], "colour": colour, "panel": panel}
        if "geometry" in child:
            item["geometry"] = wa.geojson(child["geometry"])
            # Label only shapes big enough to hold their name, so small territories don't pile up.
            item["label"] = child["geometry"].area >= active_area * 0.006
        else:
            item["lat"], item["lon"] = child["lat"], child["lon"]
        payload_children.append(item)

    # ---- Active work area ----
    geometry = _active_geometry(model, active, level)
    visible_areas = model.areas_under(active)
    if level in ("country", "state", "district"):
        shown_ids = {c["id"] for c in children}
        if level == "district":
            visible_areas = [a for a in visible_areas if f"area:{a['slug']}" in shown_ids]
        else:
            visible_areas = [a for a in visible_areas if (a["district_id"] if level == "state" else model.b.districts[a["district_id"]]["state_id"]) in shown_ids]
        active_panel = _panel(level, model.name(active), f"Averages of the {child_label}s shown on the map",
                              wa.region_template(wa.aggregate(visible_areas), child_label))
        hint = f"Hover {_article(child_label)} {child_label} to preview it. Click to zoom in."
    elif level == "area":
        area = model.areas[active[5:]]
        active_panel = _panel("area", area["name"], "Approximate boundary · AI-generated estimate", wa.area_template(area))
        hint = "Hover a project pin to preview it. Click to open it." if children else "No projects match your filters in this area."
    else:
        row = filtered.loc[filtered["id"].astype(str) == active[8:]]
        record = row.iloc[0].to_dict() if not row.empty else {}
        project = {"builder": record.get("builder_name"), "type": str(record.get("project_type") or "").replace("_", " ").capitalize() or None,
                   "status": str(record.get("construction_status") or "").replace("_", " ").capitalize() or None,
                   "price": _price_text(record, money) if record else None, "units": record.get("units"),
                   "rera": record.get("rera_number"),
                   "possession": record.get("possession_date") if record and pd.notna(record.get("possession_date")) else None}
        active_panel = _panel("project", model.name(active), "Parcel details appear when parcel data is connected",
                              wa.project_template(project))
        hint = "Use the breadcrumb to go back to the area."

    payload = {
        "context_id": "/".join(path) + f"|{colour_label}|{len(payload_children)}",
        "level": level, "level_label": wa.LEVEL_LABELS[level], "child_label": child_label or "",
        "crumbs": [{"id": node, "name": model.name(node), "level": wa.LEVEL_LABELS[model.level(node)]} for node in path],
        "active": {"id": active, "geometry": wa.geojson(geometry), "bounds": _bounds(geometry)},
        "focus_point": None,
        "children": payload_children if level != "project" else [],
        "panel": active_panel, "hint": hint,
        "legend": {"title": colour_label if level in ("country", "state", "district") else "",
                   "colours": CHOROPLETH, "no_data": NO_DATA},
        "attribution": wa.ATTRIBUTION,
    }
    if level == "project":
        pin = project_points(filtered.loc[filtered["id"].astype(str) == active[8:]], localities)
        if not pin.empty:
            lat, lon = float(pin.iloc[0]["latitude"]), float(pin.iloc[0]["longitude"])
            payload["focus_point"] = {"lat": lat, "lon": lon}
            # Zoom in close to the project; the area outline stays as the work area around it.
            payload["active"]["bounds"] = [[lat - 0.004, lon - 0.004], [lat + 0.004, lon + 0.004]]

    result = _COMPONENT(key="propclue-workarea-map", data=payload, width="stretch", height="content",
                        on_action_change=lambda: None)
    action = getattr(result, "action", None)
    # Ignore repeats and anything sent from a work area that is no longer active.
    if isinstance(action, dict) and action.get("nonce") != st.session_state.get("wa-last-nonce") \
            and action.get("from") == active:
        st.session_state["wa-last-nonce"] = action.get("nonce")
        target = action.get("id")
        if action.get("type") == "up" and len(path) > 1:
            _set_path(path[:-1])
            st.rerun()
        elif action.get("type") in ("drill", "go") and target and model.valid(target):
            _set_path(model.path_to(target))
            st.rerun()
    st.caption("Area shapes are approximate: each district is divided by nearest area centre. "
               "Most area figures are AI-generated estimates. Project pins are approximate.")


_HTML = """
<section class="wa-shell">
  <div class="wa-map" role="application" aria-label="PropClue map"></div>
  <div class="wa-zoom" aria-live="polite"><small>ZOOM LEVEL</small><nav class="wa-crumbs" aria-label="Where you are"></nav><span class="wa-zoom-num"></span></div>
  <div class="wa-legend"></div>
  <aside class="wa-panel" aria-live="polite">
    <button class="wa-panel-toggle" type="button" aria-label="Show or hide details"></button>
    <header><div class="wa-lvl"></div><div class="wa-name"></div><p class="wa-hint"></p></header>
    <div class="wa-fields"></div>
  </aside>
</section>
"""

_CSS = """
.wa-shell{position:relative;width:100%;height:calc(100dvh - 132px);min-height:460px;border:1px solid #dce7ed;border-radius:18px;overflow:hidden;background:#e9eef1;font-family:Inter,ui-sans-serif,system-ui,sans-serif;color:#18232b}
.wa-map{position:absolute!important;top:0;left:0;right:0;bottom:0;height:auto}
.wa-zoom{position:absolute;top:12px;left:56px;right:384px;width:max-content;max-width:calc(100% - 450px);z-index:900;display:flex;align-items:center;gap:.6rem;padding:.4rem .75rem;background:rgba(255,255,255,.95);border:1px solid #e1e8ec;border-radius:12px;box-shadow:0 4px 14px rgba(12,33,60,.1);font-size:12px}
.wa-zoom small{font-size:9px;font-weight:800;letter-spacing:.12em;color:#1D9E75}
.wa-zoom b{font-size:13px}.wa-zoom-num{color:#8a949b;font-size:11px}
.wa-legend{position:absolute;left:12px;bottom:28px;z-index:900;background:rgba(255,255,255,.95);border:1px solid #e1e8ec;border-radius:10px;padding:.45rem .6rem;font-size:11px;display:grid;gap:.3rem}
.wa-legend:empty{display:none}
.wa-legend .ramp{display:flex;height:8px;width:130px;border-radius:2px;overflow:hidden}.wa-legend .ramp i{flex:1}
.wa-legend .row{display:flex;gap:.35rem;align-items:center;color:#5b6872}.wa-legend .sw{width:11px;height:11px;border-radius:2px;border:1.5px solid #e8730c;background:#fdeedf}
.wa-legend .ends{display:flex;justify-content:space-between;width:130px;color:#8a949b;font-size:10px}
.wa-panel{position:absolute;z-index:950;top:12px;right:12px;width:min(350px,calc(100% - 24px));max-height:calc(100% - 24px);display:flex;flex-direction:column;background:rgba(255,255,255,.97);border:1px solid #e1e8ec;border-radius:18px;box-shadow:0 18px 44px rgba(12,33,60,.18);overflow:hidden}
.wa-panel header{padding:.9rem 1rem .6rem;border-bottom:1px solid #edf1f3}
.wa-lvl{font-size:10px;font-weight:800;letter-spacing:.12em;text-transform:uppercase;color:#1D9E75}
.wa-name{font-size:1.15rem;font-weight:800;letter-spacing:-.02em;margin-top:.1rem}
.wa-hint{margin:.25rem 0 0;font-size:12px;color:#5b6872;line-height:1.4}
.wa-fields{overflow-y:auto;padding:.2rem 1rem 1rem}
.wa-sec h4{margin:.8rem 0 .2rem;font-size:10px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:#8a949b}
.wa-row{display:flex;justify-content:space-between;gap:.75rem;padding:.32rem 0;border-bottom:1px dashed #e5eaee;font-size:13px}
.wa-row .v{font-weight:700;text-align:right;overflow-wrap:anywhere;min-width:0}
.wa-row .t{flex-shrink:0;max-width:55%}
.wa-row.na .v{color:#e8730c;background:#fdeedf;padding:0 .4rem;border-radius:5px;font-weight:600;font-size:11.5px}
.wa-row.na .t{border-left:3px solid #e8730c;padding-left:.4rem}
.wa-row.dna .v{color:#8a949b;font-weight:500;font-size:11.5px}
.wa-panel.wa-hover{border-color:#1155cc}
.wa-panel-toggle{display:none}
.wa-crumbs{display:flex;flex-wrap:wrap;align-items:center;gap:.15rem .35rem;min-width:0}
.wa-crumbs button{font:inherit;font-size:13px;border:0;background:none;color:#1D9E75;padding:.1rem .15rem;border-radius:6px;cursor:pointer;font-weight:600}
.wa-crumbs button:hover{background:#e7f7f0;text-decoration:underline}
.wa-crumbs button[disabled]{cursor:default;color:#18232b;font-weight:800;text-decoration:none;background:none}
.wa-crumbs button[disabled] em{font-style:normal;font-weight:600;font-size:11px;color:#8a949b;margin-left:.3rem}
.wa-crumbs span{color:#b0b8be}
.wa-label{background:transparent;border:0;box-shadow:none;font-size:11px;font-weight:700;color:#18232b;text-shadow:0 0 3px #fff,0 0 3px #fff,0 0 3px #fff}
.wa-label::before{display:none}
@media(max-width:850px){
  .wa-shell{height:calc(100dvh - 150px);min-height:420px}
  .wa-panel{top:auto;bottom:58px;left:10px;right:10px;width:auto;max-height:44%}
  .wa-panel header{padding-top:1rem}
  .leaflet-control-zoom{display:none}
  .wa-panel-toggle{display:block;position:absolute;top:6px;left:50%;transform:translateX(-50%);width:44px;height:5px;border-radius:99px;border:0;background:#cbd5db;cursor:pointer;padding:0}
  .wa-panel.collapsed .wa-fields,.wa-panel.collapsed .wa-hint{display:none}
  .wa-legend{display:none}
  .wa-zoom{left:10px;right:10px;top:10px;max-width:none;width:auto;flex-wrap:wrap;gap:.2rem .5rem}
}
"""

_JS = r"""
export default function(component){
  const {data,parentElement,setTriggerValue}=component;
  const shell=parentElement.querySelector('.wa-shell');
  const mapEl=parentElement.querySelector('.wa-map');
  const panelEl=parentElement.querySelector('.wa-panel');
  if(!shell||!mapEl||!data)return;
  const active=data.active.id;
  const send=(type,id)=>setTriggerValue('action',{type,id,from:active,nonce:Date.now()+':'+Math.random()});
  parentElement.__waSend=send;
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

  const renderPanel=(p,hint,hover)=>{
    panelEl.classList.toggle('wa-hover',!!hover);
    panelEl.querySelector('.wa-lvl').textContent=p.level+(hover?' · preview':'');
    panelEl.querySelector('.wa-name').textContent=p.name;
    panelEl.querySelector('.wa-hint').textContent=hint||p.subtitle||'';
    panelEl.querySelector('.wa-fields').innerHTML=(p.sections||[]).map(sec=>
      '<div class="wa-sec"><h4>'+esc(sec.title)+'</h4>'+sec.rows.map(r=>
        '<div class="wa-row '+(r.s==='ok'?'':r.s)+'"><span class="t">'+esc(r.t)+'</span><span class="v">'+esc(r.v)+'</span></div>').join('')+'</div>').join('');
  };
  const showActive=()=>renderPanel(data.panel,(data.panel.subtitle?data.panel.subtitle+'. ':'')+(data.hint||''),false);
  const toggle=panelEl.querySelector('.wa-panel-toggle');
  if(!toggle.__bound){toggle.__bound=true;toggle.addEventListener('click',()=>panelEl.classList.toggle('collapsed'));
    panelEl.querySelector('header').addEventListener('click',()=>{if(window.innerWidth<=850)panelEl.classList.toggle('collapsed');});
    if(window.innerWidth<=850)panelEl.classList.add('collapsed');}
  const touch=window.matchMedia('(hover: none)').matches;

  const crumbs=parentElement.querySelector('.wa-crumbs');
  crumbs.innerHTML='';
  data.crumbs.forEach((c,i)=>{
    const last=i===data.crumbs.length-1;
    if(i){const s=document.createElement('span');s.textContent='›';s.setAttribute('aria-hidden','true');crumbs.appendChild(s);}
    const b=document.createElement('button');b.type='button';b.disabled=last;
    b.title=last?c.level:'Back to '+c.level.toLowerCase()+' level';
    b.textContent=c.name;
    if(last){const em=document.createElement('em');em.textContent=c.level;b.appendChild(em);b.setAttribute('aria-current','location');}
    b.onclick=()=>send('go',c.id);crumbs.appendChild(b);
  });
  const legend=parentElement.querySelector('.wa-legend');
  legend.innerHTML=data.legend.title?('<b>'+esc(data.legend.title)+'</b><div class="ramp">'+data.legend.colours.map(c=>'<i style="background:'+c+'"></i>').join('')+
    '</div><div class="ends"><span>Lower</span><span>Higher</span></div><div class="row"><i class="sw"></i>Not available</div>'):'';

  const ensureLeaflet=(done)=>{
    const root=mapEl.getRootNode();const host=root.nodeType===9?root.head:root;
    if(!host.querySelector('style[data-wa-core]')){const s=document.createElement('style');s.dataset.waCore='1';
      s.textContent='.leaflet-container{position:relative;overflow:hidden;outline:0}.leaflet-pane,.leaflet-tile,.leaflet-marker-icon,.leaflet-marker-shadow,.leaflet-tile-container,.leaflet-pane>svg,.leaflet-pane>canvas,.leaflet-zoom-box{position:absolute;left:0;top:0}.leaflet-container img.leaflet-tile{max-width:none!important;max-height:none!important}.leaflet-container .leaflet-pane>svg{max-width:none!important;max-height:none!important}.leaflet-control-container{position:absolute;inset:0;pointer-events:none}.leaflet-top,.leaflet-bottom{position:absolute;z-index:1000;pointer-events:none}.leaflet-top{top:0}.leaflet-bottom{bottom:0}.leaflet-left{left:0}.leaflet-right{right:0}.leaflet-control{position:relative;z-index:800;pointer-events:auto}.leaflet-control-zoom{margin:12px}.leaflet-control-attribution{padding:0 5px;background:rgba(255,255,255,.85);font:10px/1.5 Arial,sans-serif}.leaflet-interactive{cursor:pointer}';
      host.appendChild(s);}
    if(!host.querySelector('link[data-wa-leaflet]')){const l=document.createElement('link');l.rel='stylesheet';l.href='https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';l.dataset.waLeaflet='1';host.appendChild(l);}
    if(window.L){done();return;}
    const existing=document.querySelector('script[data-pc-leaflet],script[data-wa-leaflet]');
    if(existing){existing.addEventListener('load',done,{once:true});return;}
    const sc=document.createElement('script');sc.src='https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';sc.dataset.waLeaflet='1';sc.onload=done;document.head.appendChild(sc);
  };

  const flip=ring=>ring.map(([x,y])=>[y,x]);
  const outerRings=g=>g.type==='Polygon'?[g.coordinates[0]]:g.type==='MultiPolygon'?g.coordinates.map(p=>p[0]):[];

  const draw=()=>{
    let map=parentElement.__waMap;
    if(map&&map.getContainer()!==mapEl){try{map.remove();}catch(e){} map=null;}
    if(!map){
      map=L.map(mapEl,{zoomSnap:0.25,scrollWheelZoom:true,minZoom:4,maxBounds:[[-5,50],[45,110]],maxBoundsViscosity:0.9,worldCopyJump:false,renderer:L.svg({padding:1.5})});
      parentElement.__waMap=map;
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,noWrap:true,attribution:'&copy; OpenStreetMap'}).addTo(map);
      map.attributionControl.addAttribution(data.attribution);
      map.on('click',()=>{});
      map.on('zoomend',()=>{
        const z=map.getZoom();parentElement.querySelector('.wa-zoom-num').textContent='z '+z.toFixed(1);
        const st=parentElement.__waState;
        if(!st||st.programmatic||st.level==='country')return;
        if(z<st.fitZoom-1.25){st.programmatic=true;parentElement.__waSend('up');}
      });
      new ResizeObserver(()=>{map.invalidateSize({pan:false});const pending=parentElement.__waNeedsFit;if(pending)pending();}).observe(mapEl);
    }
    const ctx=data.context_id;
    const fresh=parentElement.__waCtx!==ctx;
    parentElement.__waCtx=ctx;
    if(parentElement.__waLayer)parentElement.__waLayer.remove();
    const layer=L.layerGroup().addTo(map);parentElement.__waLayer=layer;

    // Grey everything outside the active work area.
    const world=[[-89,-179],[-89,179],[89,179],[89,-179]];
    const holes=outerRings(data.active.geometry).map(flip);
    L.polygon([world,...holes],{stroke:false,fillColor:'#56636b',fillOpacity:.42,interactive:false}).addTo(layer);
    L.geoJSON(data.active.geometry,{style:{color:'#0f7a5c',weight:2.5,fill:false},interactive:false}).addTo(layer);

    let hideTimer=null;
    const preview=(item,on)=>{if(touch)return;clearTimeout(hideTimer);if(on){renderPanel(item.panel,'Click to open this '+(data.child_label||'place')+'.',true);}else{hideTimer=setTimeout(showActive,180);}};
    const labels=data.children.length<=80;
    data.children.forEach(item=>{
      if(item.geometry){
        const base={color:'#ffffff',weight:1.2,fillColor:item.colour,fillOpacity:.62};
        const shape=L.geoJSON(item.geometry,{style:base});
        shape.on('mouseover',e=>{shape.setStyle({color:'#1155cc',weight:3.2,fillOpacity:.78});shape.bringToFront();preview(item,true);});
        shape.on('mouseout',()=>{shape.setStyle(base);preview(item,false);});
        shape.on('click',e=>{L.DomEvent.stopPropagation(e);if(touch&&parentElement.__waTapped!==item.id){parentElement.__waTapped=item.id;layer.eachLayer(l=>l.__waReset&&l.__waReset());shape.setStyle({color:'#1155cc',weight:3.2,fillOpacity:.78});shape.bringToFront();renderPanel(item.panel,'Tap again to open this '+(data.child_label||'place')+'.',true);return;}parentElement.__waState&&(parentElement.__waState.programmatic=true);send('drill',item.id);});
        shape.__waReset=()=>shape.setStyle(base);
        if(labels&&item.label)shape.bindTooltip(item.name,{permanent:true,direction:'center',className:'wa-label',interactive:false});
        else shape.bindTooltip(item.name,{direction:'top',sticky:true});
        shape.addTo(layer);
      }else{
        const pin=L.circleMarker([item.lat,item.lon],{radius:8,weight:2.5,color:'#fff',fillColor:item.colour,fillOpacity:.95});
        pin.bindTooltip(item.name,{direction:'top'});
        pin.on('mouseover',()=>{pin.setStyle({radius:11,color:'#1155cc'});preview(item,true);});
        pin.on('mouseout',()=>{pin.setStyle({radius:8,color:'#fff'});preview(item,false);});
        pin.on('click',e=>{L.DomEvent.stopPropagation(e);if(touch&&parentElement.__waTapped!==item.id){parentElement.__waTapped=item.id;renderPanel(item.panel,'Tap again to open this project.',true);return;}send('drill',item.id);});
        pin.addTo(layer);
      }
    });
    if(data.focus_point){L.circleMarker([data.focus_point.lat,data.focus_point.lon],{radius:11,weight:3,color:'#1155cc',fillColor:'#2563eb',fillOpacity:1}).addTo(layer);}
    showActive();

    const fit=()=>{
      if(mapEl.clientHeight<50||mapEl.clientWidth<50){parentElement.__waNeedsFit=fit;return;}
      parentElement.__waNeedsFit=null;
      map.invalidateSize({pan:false});
      const b=L.latLngBounds(data.active.bounds);
      const wide=mapEl.clientWidth>850;
      const right=wide?Math.min(370,mapEl.clientWidth*.4):0;
      const tl=[wide?40:16,(wide?40:16)+40], br=[(wide?40:16)+right,wide?40:16];
      const fitZoom=map.getBoundsZoom(b,false,L.point(tl[0]+br[0],tl[1]+br[1]));
      parentElement.__waState={level:data.level,fitZoom,programmatic:true};
      map.fitBounds(b,{paddingTopLeft:tl,paddingBottomRight:br,animate:false});
      setTimeout(()=>{if(parentElement.__waState)parentElement.__waState.programmatic=false;},400);
      parentElement.querySelector('.wa-zoom-num').textContent='z '+map.getZoom().toFixed(1);
    };
    if(fresh)requestAnimationFrame(()=>requestAnimationFrame(fit));
  };
  ensureLeaflet(draw);
}
"""

_COMPONENT = st.components.v2.component("propclue_workarea_map_v1", html=_HTML, css=_CSS, js=_JS)
