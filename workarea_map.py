"""The map page: drill from India to a state, district, area and project.

Layout follows the PropClue map plan (artifact "PropClue map plan", Screens tab):
one active work area at a time, everything outside it greyed, its children highlighted on
hover and opened on click, a zoom-level chip and breadcrumb on the map, and a panel whose
template changes with the level. The panel floats over the map so the map stays visible.
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from typing import Any

import pandas as pd
import streamlit as st

import map_assistant
import workarea as wa
from map_pins import distance_km

CHOROPLETH = ["#e9efe6", "#c9ddc4", "#9ec59a", "#6aa572", "#3f7d53"]
# Price gets its own blues, so a higher price never reads as "better" the way green does.
PRICE_RAMP = ["#eef3fb", "#cddbf2", "#9db7e3", "#6a8fcf", "#3b62ad"]
HEAT_RAMP = ["#fff4e5", "#fdd49e", "#fc8d59", "#e34a33", "#a5281b"]
RAMPS = {"green": CHOROPLETH, "blue": PRICE_RAMP, "heat": HEAT_RAMP}
NO_DATA = "#fdeedf"
METRICS = map_assistant.METRICS
DEFAULT_METRIC = "livability"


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


def _legend_end(value: float | None, spec: dict) -> str:
    if value is None:
        return ""
    fmt = spec.get("fmt") or ("rupees" if spec.get("field") == "price_psf" else "score")
    if fmt == "rupees":
        return f"₹{value:,.0f}"
    if fmt == "crore":
        return f"₹{value / 1e7:.2f} Cr"
    if fmt == "count":
        return f"{value:,.0f}"
    return f"{value:.1f}"


def _combine(values: list, how: str) -> float | None:
    numbers = [n for n in (wa._number(v) for v in values) if n is not None]
    if not numbers:
        return None
    return float(sum(numbers)) if how == "sum" else sum(numbers) / len(numbers)


def _pin_rows(lat: float | None, lon: float | None, pins: list[dict]) -> list[tuple[str, Any]]:
    if lat is None or lon is None:
        return []
    return [(f"From {p['label']}", f"{distance_km(p['lat'], p['lon'], lat, lon):.1f} km, straight line") for p in pins[:4]]


def render_map_page(*, localities: pd.DataFrame, listings: pd.DataFrame, market_slug: str,
                    highlights_loader: Callable, project_points: Callable, money: Callable,
                    pins: list[dict] | None = None, on_pin_add: Callable | None = None,
                    on_pin_remove: Callable | None = None, metrics: dict | None = None,
                    default_metric: str | None = None, metric_key: str = "wa-metric",
                    area_sections: Callable | None = None, region_sections: Callable | None = None,
                    region_subtitle: str = "Averages of the PropClue areas inside", sidebar: Callable | None = None,
                    assistant: bool = True, note: str | None = None, on_ready: Callable | None = None) -> None:
    """The drill-down map. Analyse uses the defaults; other pages pass their own measures, panels and filters."""
    pins = list(pins or [])
    metric_specs = metrics or METRICS
    default_metric = default_metric or (DEFAULT_METRIC if DEFAULT_METRIC in metric_specs else next(iter(metric_specs)))
    area_sections = area_sections or wa.area_template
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
    if sidebar is not None:
        sidebar(side)
        prices = prices.iloc[0:0]
    if not prices.empty:
        lo = max(0.0, round(float(prices.min()) / 1e7, 1))
        hi = max(lo + 0.1, round(float(prices.max()) / 1e7, 1))
        price_range = side.slider("Price (₹ Cr)", lo, hi, (lo, hi), step=0.1, key="wa-price")
        include_unpriced = side.toggle("Include projects without a price", value=True, key="wa-unpriced")
        keep = (price_high >= price_range[0] * 1e7) & (price_low <= price_range[1] * 1e7)
        if include_unpriced:
            keep |= price_low.isna() & price_high.isna()
        filtered = filtered[keep]
    if sidebar is None:
        types = side.multiselect("Property type", project_types, default=project_types, key="wa-types")
        filtered = filtered[filtered["project_type"].isin(types)] if types else filtered.iloc[0:0]
    metric = st.session_state.get(metric_key, default_metric)
    if metric not in metric_specs:
        metric = default_metric
    spec = metric_specs[metric]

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
        project_pins = project_points(area_listings, localities)
        for pin in (project_pins.to_dict("records") if not project_pins.empty else []):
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
    field = spec["field"]
    ramp = RAMPS.get(spec.get("ramp") or ("blue" if field == "price_psf" else "green"), CHOROPLETH)
    values: list[float | None] = []
    if level in ("country", "state", "district"):
        if level == "district":
            values = [wa._number(c["area"].get(field)) for c in children]
        else:
            values = [_combine([a.get(field) for a in model.areas_under(c["id"])], spec.get("agg", "mean")) for c in children]
        colours = [ramp[CHOROPLETH.index(c)] if c in CHOROPLETH else c for c in _colours(values)]
    else:
        colours = ["#2563eb"] * len(children)
    known = [v for v in values if v is not None]

    payload_children = []
    active_area = _active_geometry(model, active, level).area or 1.0
    for child, colour in zip(children, colours):
        if "area" in child:
            area = child["area"]
            sources = area.get("data_sources") or []
            source = "AI-generated estimate" if "ai_generated" in sources else "PropClue research data"
            point = model.points.get(area["slug"])
            sections = area_sections(area)
            pin_rows = _pin_rows(point[1] if point else None, point[2] if point else None, pins)
            if pin_rows:
                sections = [("Your pins", pin_rows)] + sections
            panel = _panel("area", child["name"], f"Approximate boundary · {source}", sections)
        elif "stats" in child:
            child_level = model.level(child["id"])
            inside = (region_sections(model.areas_under(child["id"]), wa.CHILD_LABELS[child_level]) if region_sections
                      else wa.region_template(child["stats"], wa.CHILD_LABELS[child_level]))
            panel = _panel(child_level, child["name"], region_subtitle, inside)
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
        active_panel = _panel(level, model.name(active),
                              f"Averages of the {child_label}s shown on the map" if region_sections is None
                              else f"Across the {child_label}s shown on the map",
                              region_sections(visible_areas, child_label) if region_sections
                              else wa.region_template(wa.aggregate(visible_areas), child_label))
        hint = f"Hover {_article(child_label)} {child_label} to preview it. Click to zoom in."
    elif level == "area":
        area = model.areas[active[5:]]
        point = model.points.get(area["slug"])
        sections = area_sections(area)
        pin_rows = _pin_rows(point[1] if point else None, point[2] if point else None, pins)
        if pin_rows:
            sections = [("Your pins", pin_rows)] + sections
        active_panel = _panel("area", area["name"], "Approximate boundary · AI-generated estimate", sections)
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

    # ---- Areas the assistant can talk about: the active district (or the one around an area) ----
    scope_node = active if level in ("country", "state", "district") else model.parent(active if level == "area" else model.parent(active) or active)
    scope_node = scope_node if scope_node and model.valid(scope_node) else active
    scope_areas = []
    for a in model.areas_under(scope_node):
        point = model.points.get(a["slug"])
        scope_areas.append({**a, "lat": point[1] if point else None, "lon": point[2] if point else None})
    answer = st.session_state.get("wa-answer")
    ranked_marks = []
    if answer:
        by_slug = {a["slug"]: a for a in scope_areas}
        for rank, slug in enumerate(answer.get("ranked", []), start=1):
            a = by_slug.get(slug) or model.areas.get(slug)
            point = model.points.get(slug)
            if a and point:
                ranked_marks.append({"rank": rank, "name": a["name"], "lat": point[1], "lon": point[2], "id": f"area:{slug}"})

    payload = {
        "context_id": "/".join(path) + f"|{len(payload_children)}",
        "level": level, "level_label": wa.LEVEL_LABELS[level], "child_label": child_label or "",
        "crumbs": [{"id": node, "name": model.name(node), "level": wa.LEVEL_LABELS[model.level(node)]} for node in path],
        "active": {"id": active, "geometry": wa.geojson(geometry), "bounds": _bounds(geometry)},
        "focus_point": None,
        "children": payload_children if level != "project" else [],
        "panel": active_panel, "hint": hint,
        "legend": {"title": spec["title"] if level in ("country", "state", "district") else "",
                   "colours": ramp, "no_data": NO_DATA,
                   "low": _legend_end(min(known) if known else None, spec),
                   "high": _legend_end(max(known) if known else None, spec)},
        "metrics": [{"id": k, "label": v["label"], "dot": RAMPS.get(v.get("ramp") or ("blue" if v["field"] == "price_psf" else "green"))[3]}
                    for k, v in metric_specs.items()],
        "assistant": assistant,
        "metric": metric, "show_pills": level in ("country", "state", "district"),
        # Sent as JSON text: Streamlit can turn a list of records into a table object on the way.
        "pins": json.dumps(pins) if on_pin_add else None,
        "answer": ({"text": answer["text"], "speech": answer.get("speech", answer["text"]), "nonce": answer["nonce"],
                    "speak": bool(answer.get("speak"))} if answer else None),
        "ranked": json.dumps(ranked_marks),
        "attribution": wa.ATTRIBUTION,
    }
    if level == "project":
        pin = project_points(filtered.loc[filtered["id"].astype(str) == active[8:]], localities)
        if not pin.empty:
            lat, lon = float(pin.iloc[0]["latitude"]), float(pin.iloc[0]["longitude"])
            payload["focus_point"] = {"lat": lat, "lon": lon}
            # Zoom in close to the project; the area outline stays as the work area around it.
            payload["active"]["bounds"] = [[lat - 0.004, lon - 0.004], [lat + 0.004, lon + 0.004]]

    if on_ready:
        on_ready()  # Clears any loading message the page put up while the figures were worked out.
    result = _COMPONENT(key="propclue-workarea-map", data=payload, width="stretch", height="content",
                        on_action_change=lambda: None)
    action = getattr(result, "action", None)
    # Ignore repeats and anything sent from a work area that is no longer active.
    if isinstance(action, dict) and action.get("nonce") != st.session_state.get("wa-last-nonce") \
            and action.get("from") == active:
        st.session_state["wa-last-nonce"] = action.get("nonce")
        target = action.get("id")
        kind = action.get("type")
        if kind == "metric" and target in metric_specs:
            st.session_state[metric_key] = target
            st.rerun()
        elif kind == "ask" and assistant:
            scope_name = model.name(scope_node)
            reply = map_assistant.answer(str(action.get("text") or "")[:300], scope_areas, pins, metric, scope_name)
            if reply.get("metric"):
                st.session_state["wa-metric"] = reply["metric"]
            if reply.get("focus") and model.valid(f"area:{reply['focus']}"):
                _set_path(model.path_to(f"area:{reply['focus']}"))
            st.session_state["wa-answer"] = {**reply, "nonce": action.get("nonce"), "speak": bool(action.get("voice"))}
            st.rerun()
        elif kind == "clear":
            st.session_state.pop("wa-answer", None)
            st.rerun()
        elif kind == "pin_add" and on_pin_add:
            problem = on_pin_add(action.get("kind"), action.get("label"), action.get("lat"), action.get("lon"))
            if problem:
                st.session_state["wa-answer"] = {"text": problem, "nonce": action.get("nonce"), "ranked": []}
            st.rerun()
        elif kind == "pin_remove" and on_pin_remove and target is not None:
            on_pin_remove(target)
            st.rerun()
        elif kind == "up" and len(path) > 1:
            _set_path(path[:-1])
            st.rerun()
        elif kind in ("drill", "go") and target and model.valid(target):
            _set_path(model.path_to(target))
            st.rerun()
    st.caption(note or ("Area shapes are approximate: each district is divided by nearest area centre. "
                        "Most area figures are AI-generated estimates. Project pins are approximate."))


_HTML = """
<section class="wa-shell">
  <div class="wa-map" role="application" aria-label="PropClue map"></div>
  <div class="wa-loading" role="status" aria-live="polite"><i></i><span>Loading the map…</span></div>
  <div class="wa-top">
    <div class="wa-zoom" aria-live="polite"><small>ZOOM LEVEL</small><nav class="wa-crumbs" aria-label="Where you are"></nav><span class="wa-zoom-num"></span></div>
    <form class="wa-ask" role="search" autocomplete="off">
      <span class="wa-ask-spark" aria-hidden="true">✦</span>
      <input class="wa-ask-input" type="text" maxlength="300" aria-label="Ask PropClue about areas on the map"
             placeholder="Ask PropClue, like &quot;cheapest areas near my office&quot;">
      <button class="wa-mic" type="button" aria-label="Ask by voice" title="Ask by voice"></button>
      <button class="wa-ask-go" type="submit" aria-label="Ask">Ask</button>
    </form>
    <div class="wa-tools">
      <div class="wa-pills" role="radiogroup" aria-label="Colour the map by"></div>
      <span class="wa-tools-sep" aria-hidden="true"></span>
      <button class="wa-pinbtn" type="button" data-kind="home" title="Drop a home pin"></button>
      <button class="wa-pinbtn" type="button" data-kind="work" title="Drop a work pin"></button>
    </div>
    <div class="wa-note" hidden></div>
    <div class="wa-answer" hidden aria-live="polite"></div>
  </div>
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
.wa-loading{position:absolute;inset:0;z-index:1200;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:.8rem;
  background:linear-gradient(120deg,#f1f5f4 0%,#e9efed 40%,#f1f5f4 80%);background-size:200% 100%;animation:wa-shimmer 1.6s linear infinite;
  font-size:13px;font-weight:700;color:#0f7a5c;transition:opacity .35s ease}
.wa-loading i{width:38px;height:38px;border-radius:50%;border:3.5px solid #cfe9df;border-top-color:#1D9E75;animation:wa-spin .8s linear infinite}
.wa-shell.ready .wa-loading{opacity:0;pointer-events:none}
@keyframes wa-spin{to{transform:rotate(360deg)}}
@keyframes wa-shimmer{to{background-position:-200% 0}}
.wa-top{position:absolute;top:12px;left:56px;z-index:960;display:flex;flex-direction:column;align-items:flex-start;gap:8px;max-width:min(560px,calc(100% - 450px));pointer-events:none}
.wa-top>*{pointer-events:auto}
.wa-zoom{width:max-content;max-width:100%;z-index:900;display:flex;align-items:center;gap:.6rem;padding:.4rem .75rem;background:rgba(255,255,255,.95);border:1px solid #e1e8ec;border-radius:12px;box-shadow:0 4px 14px rgba(12,33,60,.1);font-size:12px}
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

.wa-ask{display:flex;align-items:center;gap:.35rem;width:min(460px,100%);padding:.3rem .35rem .3rem .75rem;background:#fff;border:1px solid #d5e3dc;border-radius:999px;box-shadow:0 6px 18px rgba(12,33,60,.12)}
.wa-ask:focus-within{border-color:#1D9E75;box-shadow:0 0 0 3px rgba(29,158,117,.15),0 6px 18px rgba(12,33,60,.12)}
.wa-ask-spark{color:#1D9E75;font-size:13px}
.wa-ask-input{flex:1;min-width:0;border:0;outline:0;font:inherit;font-size:13px;background:transparent;color:#18232b;padding:.35rem 0}
.wa-mic,.wa-ask-go{flex-shrink:0;border:0;cursor:pointer;font:inherit}
.wa-mic{width:32px;height:32px;border-radius:50%;background:#eef6f2;display:grid;place-items:center;color:#0f7a5c}
.wa-mic svg{width:17px;height:17px}
.wa-mic.on{background:#dc2626;color:#fff;animation:wa-pulse 1.2s ease-in-out infinite}
@keyframes wa-pulse{0%,100%{box-shadow:0 0 0 0 rgba(220,38,38,.45)}50%{box-shadow:0 0 0 7px rgba(220,38,38,0)}}
.wa-ask-go{height:32px;padding:0 .9rem;border-radius:999px;background:#1D9E75;color:#fff;font-size:12.5px;font-weight:700}
.wa-ask-go:hover{background:#178a66}
.wa-tools{display:flex;align-items:center;gap:.3rem;flex-wrap:wrap;padding:.25rem;background:rgba(255,255,255,.96);border:1px solid #e1e8ec;border-radius:999px;box-shadow:0 4px 14px rgba(12,33,60,.1)}
.wa-pills{display:flex;gap:.25rem}
.wa-pills:empty,.wa-pills:empty+.wa-tools-sep{display:none}
.wa-pill,.wa-pinbtn{border:0;cursor:pointer;font:inherit;font-size:12px;font-weight:700;padding:.32rem .75rem;border-radius:999px;background:transparent;color:#4b5a63;display:inline-flex;align-items:center;gap:.3rem;white-space:nowrap}
.wa-pill:hover,.wa-pinbtn:hover{background:#f1f5f4}
.wa-pill[aria-checked="true"]{background:#0c213c;color:#fff}
.wa-pill i{width:8px;height:8px;border-radius:50%}
.wa-tools-sep{width:1px;height:18px;background:#dfe6ea;margin:0 .1rem}
.wa-pinbtn svg{width:14px;height:14px}
.wa-pinbtn[data-kind="home"]{color:#b45309}.wa-pinbtn[data-kind="work"]{color:#4338ca}
.wa-pinbtn.on{background:#0c213c;color:#fff}
.wa-note,.wa-answer{width:min(460px,100%);background:#fff;border:1px solid #e1e8ec;border-radius:14px;box-shadow:0 10px 26px rgba(12,33,60,.14);font-size:13px;line-height:1.45;color:#18232b}
.wa-note{padding:.55rem .75rem}
.wa-note form{display:flex;flex-wrap:wrap;gap:.4rem;align-items:center;margin-top:.45rem}
.wa-note input{flex:1;min-width:140px;border:1px solid #d5dde2;border-radius:8px;padding:.35rem .5rem;font:inherit;font-size:13px}
.wa-note button{border:0;border-radius:8px;padding:.38rem .7rem;font:inherit;font-size:12.5px;font-weight:700;cursor:pointer;background:#eef2f4;color:#334155}
.wa-note button.primary{background:#1D9E75;color:#fff}
.wa-answer{padding:.65rem .8rem .55rem;max-height:220px;overflow-y:auto}
.wa-answer .lbl{font-size:10px;font-weight:800;letter-spacing:.12em;text-transform:uppercase;color:#1D9E75;margin-bottom:.2rem}
.wa-answer .acts{display:flex;gap:.4rem;margin-top:.45rem}
.wa-answer .acts button{border:0;background:#f1f5f4;border-radius:8px;padding:.28rem .6rem;font:inherit;font-size:12px;font-weight:700;color:#334155;cursor:pointer;display:inline-flex;align-items:center;gap:.3rem}
.wa-answer .acts svg{width:13px;height:13px}
.wa-answer.thinking{color:#5b6872}
.wa-shell.placing .leaflet-container,.wa-shell.placing .leaflet-interactive{cursor:crosshair!important}
.wa-mypin{background:none;border:0}
.wa-mypin div{display:flex;align-items:center;gap:.3rem;transform:translate(-14px,-30px);white-space:nowrap}
.wa-mypin b{width:28px;height:28px;border-radius:50% 50% 50% 0;transform:rotate(-45deg);display:grid;place-items:center;border:2px solid #fff;box-shadow:0 3px 8px rgba(0,0,0,.3)}
.wa-mypin b svg{transform:rotate(45deg);width:14px;height:14px;color:#fff}
.wa-mypin.home b{background:#d97706}.wa-mypin.work b{background:#4f46e5}
.wa-mypin span{font-size:11px;font-weight:800;color:#18232b;background:rgba(255,255,255,.95);padding:.1rem .4rem;border-radius:6px;box-shadow:0 1px 4px rgba(0,0,0,.15)}
.wa-rank{background:none;border:0}
.wa-rank div{width:26px;height:26px;transform:translate(-13px,-13px);border-radius:50%;background:#0c213c;color:#fff;font-size:12px;font-weight:800;display:grid;place-items:center;border:2px solid #fff;box-shadow:0 2px 8px rgba(0,0,0,.35)}
.wa-pinpop{font:12.5px/1.4 Inter,ui-sans-serif,system-ui,sans-serif;min-width:150px}
.wa-pinpop small{display:block;color:#8a949b;font-size:10px;font-weight:800;letter-spacing:.1em;text-transform:uppercase}
.wa-pinpop button{margin-top:.4rem;border:0;background:#fdf1ef;color:#b4413c;border-radius:7px;padding:.25rem .55rem;font:inherit;font-size:12px;font-weight:700;cursor:pointer}
@media(max-width:850px){
  .wa-shell{height:calc(100dvh - 150px);min-height:420px}
  .wa-panel{top:auto;bottom:58px;left:10px;right:10px;width:auto;max-height:44%}
  .wa-panel header{padding-top:1rem}
  .leaflet-control-zoom{display:none}
  .wa-panel-toggle{display:block;position:absolute;top:6px;left:50%;transform:translateX(-50%);width:44px;height:5px;border-radius:99px;border:0;background:#cbd5db;cursor:pointer;padding:0}
  .wa-panel.collapsed .wa-fields,.wa-panel.collapsed .wa-hint{display:none}
  .wa-legend{display:none}
  .wa-top{left:10px;right:10px;top:10px;max-width:none;gap:6px}
  .wa-zoom{width:auto;max-width:100%;flex-wrap:wrap;gap:.2rem .5rem}
  .wa-ask,.wa-answer,.wa-note{width:100%}
  .wa-tools{max-width:100%;overflow-x:auto;flex-wrap:nowrap}
  .wa-answer{max-height:150px}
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
  const send=(type,id,extra)=>setTriggerValue('action',{...(extra||{}),type,id,from:active,nonce:Date.now()+':'+Math.random()});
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
    '</div><div class="ends"><span>'+esc(data.legend.low||'Lower')+'</span><span>'+esc(data.legend.high||'Higher')+'</span></div><div class="row"><i class="sw"></i>Not available</div>'):'';

  // ---- Floating tools: colour pills, pin buttons, the Ask box ----
  const ICON={
    home:'<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 3 2 11h3v9h6v-6h2v6h6v-9h3z"/></svg>',
    work:'<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M9 4h6a2 2 0 0 1 2 2v1h3a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2h3V6a2 2 0 0 1 2-2zm0 3h6V6H9z"/></svg>',
    mic:'<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 15a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-2.08A7 7 0 0 0 19 12z"/></svg>',
    speaker:'<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M3 9v6h4l5 5V4L7 9zm13.5 3A4.5 4.5 0 0 0 14 8v8a4.5 4.5 0 0 0 2.5-4z"/></svg>'};
  const pillsEl=parentElement.querySelector('.wa-pills');
  pillsEl.innerHTML='';
  if(data.show_pills){
    data.metrics.forEach(m=>{const b=document.createElement('button');b.type='button';b.className='wa-pill';b.setAttribute('role','radio');
      b.setAttribute('aria-checked',m.id===data.metric?'true':'false');
      b.innerHTML='<i style="background:'+esc(m.dot||'#3f7d53')+'"></i>'+esc(m.label);
      b.onclick=()=>{if(m.id!==data.metric)send('metric',m.id);};pillsEl.appendChild(b);});
  }
  const noteEl=parentElement.querySelector('.wa-note');
  const shellEl=shell;
  const pinBtns=[...parentElement.querySelectorAll('.wa-pinbtn')];
  const parseList=v=>{if(Array.isArray(v))return v;if(typeof v==='string'){try{const x=JSON.parse(v);return Array.isArray(x)?x:[];}catch(e){return [];}}return [];};
  const pinList=data.pins==null?null:parseList(data.pins);
  const rankedList=parseList(data.ranked);
  const pinsOn=pinList!==null;
  parentElement.querySelector('.wa-tools-sep').style.display=pinsOn?'':'none';
  pinBtns.forEach(b=>{const k=b.dataset.kind;b.style.display=pinsOn?'':'none';b.innerHTML=ICON[k]+(k==='home'?'Home pin':'Work pin');
    b.classList.toggle('on',parentElement.__waPinMode===k);
    b.onclick=()=>{parentElement.__waPinMode=parentElement.__waPinMode===k?null:k;showPinMode();};});
  const showPinMode=()=>{
    const mode=parentElement.__waPinMode;
    pinBtns.forEach(b=>b.classList.toggle('on',b.dataset.kind===mode));
    shellEl.classList.toggle('placing',!!mode);
    if(!mode){noteEl.hidden=true;noteEl.innerHTML='';return;}
    noteEl.hidden=false;
    noteEl.innerHTML='Click the map where your '+mode+' is. <button type="button" class="cancel">Cancel</button>';
    noteEl.querySelector('.cancel').onclick=()=>{parentElement.__waPinMode=null;showPinMode();};
  };
  parentElement.__waDrop=(latlng)=>{
    const mode=parentElement.__waPinMode;if(!mode)return;
    noteEl.hidden=false;
    noteEl.innerHTML='<b>Name this '+mode+' pin</b><form><input maxlength="60" value="'+(mode==='home'?'Home':'Work')+'" aria-label="Pin name">'+
      '<button type="submit" class="primary">Save pin</button><button type="button" class="cancel">Cancel</button></form>';
    const f=noteEl.querySelector('form'),inp=f.querySelector('input');inp.focus();inp.select();
    f.onsubmit=e=>{e.preventDefault();parentElement.__waPinMode=null;shellEl.classList.remove('placing');
      noteEl.innerHTML='Saving your pin…';parentElement.__waSend('pin_add',null,{kind:mode,label:inp.value,lat:latlng.lat,lon:latlng.lng});};
    f.querySelector('.cancel').onclick=()=>{parentElement.__waPinMode=null;showPinMode();};
  };
  if(!parentElement.__waKeys){parentElement.__waKeys=true;
    parentElement.addEventListener('keydown',e=>{if(e.key==='Escape'&&parentElement.__waPinMode){parentElement.__waPinMode=null;parentElement.__waShowPinMode&&parentElement.__waShowPinMode();}});}
  parentElement.__waShowPinMode=showPinMode;
  if(!parentElement.__waPinMode&&noteEl.textContent.startsWith('Saving'))showPinMode();

  const askForm=parentElement.querySelector('.wa-ask'),askInput=parentElement.querySelector('.wa-ask-input');
  askForm.style.display=data.assistant===false?'none':'';
  const answerEl=parentElement.querySelector('.wa-answer');
  const speak=(text)=>{try{if(!('speechSynthesis' in window))return;speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(text);u.lang='en-IN';u.rate=1;speechSynthesis.speak(u);}catch(e){}};
  const ask=(voice)=>{const q=askInput.value.trim();if(!q)return;try{speechSynthesis.cancel();}catch(e){}
    answerEl.hidden=false;answerEl.className='wa-answer thinking';answerEl.textContent='Looking at the areas on the map…';
    send('ask',null,{text:q,voice:!!voice});};
  askForm.onsubmit=e=>{e.preventDefault();ask(false);};
  const mic=parentElement.querySelector('.wa-mic');
  mic.innerHTML=ICON.mic;
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  mic.hidden=!SR;
  mic.onclick=()=>{
    if(parentElement.__waRec){try{parentElement.__waRec.stop();}catch(e){}return;}
    const rec=new SR();rec.lang='en-IN';rec.interimResults=true;rec.maxAlternatives=1;
    parentElement.__waRec=rec;mic.classList.add('on');mic.setAttribute('aria-label','Stop listening');
    askInput.value='';askInput.placeholder='Listening… ask about areas, prices or your pins';
    let finalText='';
    rec.onresult=e=>{let t='';for(const r of e.results){t+=r[0].transcript;if(r.isFinal)finalText=t;}askInput.value=t;};
    rec.onerror=e=>{answerEl.hidden=false;answerEl.className='wa-answer';
      answerEl.textContent=e.error==='not-allowed'||e.error==='service-not-allowed'?'Your browser blocked the microphone. Allow it for this site, or type your question.':'I didn\'t catch that. Try again, or type your question.';};
    rec.onend=()=>{parentElement.__waRec=null;mic.classList.remove('on');mic.setAttribute('aria-label','Ask by voice');
      askInput.placeholder='Ask PropClue, like "cheapest areas near my office"';
      if((finalText||askInput.value).trim()){askInput.value=(finalText||askInput.value).trim();ask(true);}};
    try{rec.start();}catch(e){parentElement.__waRec=null;mic.classList.remove('on');}
  };
  if(data.answer){
    answerEl.hidden=false;answerEl.className='wa-answer';
    answerEl.innerHTML='<div class="lbl">PropClue</div><div class="txt"></div><div class="acts"><button type="button" class="listen">'+ICON.speaker+'Listen</button><button type="button" class="close">Clear</button></div>';
    answerEl.querySelector('.txt').textContent=data.answer.text;
    answerEl.querySelector('.listen').onclick=()=>{if(window.speechSynthesis&&speechSynthesis.speaking){speechSynthesis.cancel();}else{speak(data.answer.speech);}};
    answerEl.querySelector('.close').onclick=()=>{try{speechSynthesis.cancel();}catch(e){}answerEl.hidden=true;send('clear');};
    if(data.answer.speak&&parentElement.__waSpoken!==data.answer.nonce){parentElement.__waSpoken=data.answer.nonce;speak(data.answer.speech);}
  }else if(!answerEl.classList.contains('thinking')){answerEl.hidden=true;answerEl.innerHTML='';}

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
      map.on('click',e=>{if(parentElement.__waPinMode&&parentElement.__waDrop)parentElement.__waDrop(e.latlng);});
      map.on('zoomend',()=>{
        const z=map.getZoom();parentElement.querySelector('.wa-zoom-num').textContent='z '+z.toFixed(1);
        const st=parentElement.__waState;
        if(!st||st.programmatic||st.level==='country')return;
        if(z<st.fitZoom-1.25&&!parentElement.__waPinMode){st.programmatic=true;parentElement.__waSend('up');}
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
        shape.on('click',e=>{L.DomEvent.stopPropagation(e);if(parentElement.__waPinMode){parentElement.__waDrop(e.latlng);return;}if(touch&&parentElement.__waTapped!==item.id){parentElement.__waTapped=item.id;layer.eachLayer(l=>l.__waReset&&l.__waReset());shape.setStyle({color:'#1155cc',weight:3.2,fillOpacity:.78});shape.bringToFront();renderPanel(item.panel,'Tap again to open this '+(data.child_label||'place')+'.',true);return;}parentElement.__waState&&(parentElement.__waState.programmatic=true);send('drill',item.id);});
        shape.__waReset=()=>shape.setStyle(base);
        if(labels&&item.label)shape.bindTooltip(item.name,{permanent:true,direction:'center',className:'wa-label',interactive:false});
        else shape.bindTooltip(item.name,{direction:'top',sticky:true});
        shape.addTo(layer);
      }else{
        const pin=L.circleMarker([item.lat,item.lon],{radius:8,weight:2.5,color:'#fff',fillColor:item.colour,fillOpacity:.95});
        pin.bindTooltip(item.name,{direction:'top'});
        pin.on('mouseover',()=>{pin.setStyle({radius:11,color:'#1155cc'});preview(item,true);});
        pin.on('mouseout',()=>{pin.setStyle({radius:8,color:'#fff'});preview(item,false);});
        pin.on('click',e=>{L.DomEvent.stopPropagation(e);if(parentElement.__waPinMode){parentElement.__waDrop(e.latlng);return;}if(touch&&parentElement.__waTapped!==item.id){parentElement.__waTapped=item.id;renderPanel(item.panel,'Tap again to open this project.',true);return;}send('drill',item.id);});
        pin.addTo(layer);
      }
    });
    rankedList.forEach(r=>{
      const m=L.marker([r.lat,r.lon],{icon:L.divIcon({className:'wa-rank',html:'<div>'+r.rank+'</div>',iconSize:[0,0]}),zIndexOffset:900,keyboard:false});
      m.bindTooltip(r.rank+'. '+r.name,{direction:'top',offset:[0,-14]});
      m.on('click',e=>{L.DomEvent.stopPropagation(e);if(parentElement.__waPinMode){parentElement.__waDrop(e.latlng);return;}if(r.id!==active)send('drill',r.id);});
      m.addTo(layer);
    });
    (pinList||[]).forEach(p=>{
      const m=L.marker([p.lat,p.lon],{icon:L.divIcon({className:'wa-mypin '+p.kind,html:'<div><b>'+ICON[p.kind]+'</b><span>'+esc(p.label)+'</span></div>',iconSize:[0,0]}),zIndexOffset:1000,title:p.label});
      const pop=document.createElement('div');pop.className='wa-pinpop';
      pop.innerHTML='<small>'+(p.kind==='home'?'Home pin':'Work pin')+'</small><b></b><br>';
      pop.querySelector('b').textContent=p.label;
      const rm=document.createElement('button');rm.type='button';rm.textContent='Remove pin';rm.onclick=()=>{map.closePopup();send('pin_remove',p.id);};
      pop.appendChild(rm);m.bindPopup(pop,{offset:[0,-26]});
      m.addTo(layer);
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
    // Lift the loading cover once the shapes are on the map and it has a size to show them in.
    const reveal=()=>{if(mapEl.clientHeight<50){setTimeout(reveal,120);return;}shell.classList.add('ready');};
    requestAnimationFrame(()=>requestAnimationFrame(reveal));
  };
  ensureLeaflet(draw);
}
"""

_COMPONENT = st.components.v2.component("propclue_workarea_map_v2", html=_HTML, css=_CSS, js=_JS)
