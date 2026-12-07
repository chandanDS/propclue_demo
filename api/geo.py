"""Read the map's data from the pipeline database.

Everything here is read only. Values keep their method and source, so the front end can label
a generated figure as generated. Field lists follow `pipelines.schema.TARGET`, which means a
field we have no value for still comes back, with `value: None`, and the panel can say
"Not available".
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
from collections import defaultdict
from functools import wraps
from typing import Any, Callable

import shapely.affinity
import shapely.prepared
from shapely.geometry import Point, shape
from shapely.strtree import STRtree
from sqlalchemy import text

from pipelines import db
from pipelines.marts import PRECEDENCE
from pipelines.schema import METHODS, TARGET

LEVELS = ("country", "state", "district", "corporation", "ward")
_RANK = {source: i for i, source in enumerate(PRECEDENCE)}


def _offline_snapshot():
    from app_config import local_setting
    from catalogue_snapshot import configured
    return configured() if not local_setting("PROPCLUE_DATA_DATABASE_URL") else None


def cached(seconds: int) -> Callable:
    """Keep a result in memory for a while. The data changes hourly at most.

    Once a result has been built, nobody waits for it again: after it expires, callers get the
    previous result while one background thread builds the next (stale while revalidate)."""
    def wrap(fn):
        store: dict[tuple, tuple[float, Any]] = {}
        building: set[tuple] = set()
        lock = threading.Lock()

        def rebuild(args):
            try:
                store[args] = (time.monotonic(), fn(*args))
            except Exception:  # keep serving the old result; the next expiry tries again
                pass
            finally:
                with lock:
                    building.discard(args)

        @wraps(fn)
        def inner(*args):
            hit = store.get(args)
            if hit and time.monotonic() - hit[0] < seconds:
                return hit[1]
            if hit:
                with lock:
                    start = args not in building
                    building.add(args)
                if start:
                    threading.Thread(target=rebuild, args=(args,), name=f"refresh-{fn.__name__}", daemon=True).start()
                return hit[1]
            value = fn(*args)
            if len(store) > 2000:  # keyed by arguments, so bound it
                store.clear()
            store[args] = (time.monotonic(), value)
            return value
        inner.clear = store.clear  # type: ignore[attr-defined]
        return inner
    return wrap


def _rows(sql: str, **params) -> list:
    with db.engine().connect() as conn:
        return list(conn.execute(text(sql), params))


def _feature(fid: str, geometry: dict | None, props: dict) -> dict:
    return {"type": "Feature", "id": fid, "geometry": geometry, "properties": {"id": fid, **props}}


def _collection(features: list[dict]) -> dict:
    return {"type": "FeatureCollection", "features": features}


def _point(lat, lon) -> dict | None:
    if lat is None or lon is None:
        return None
    return {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]}


def _current(entity_type: str, ids: list[str] | None = None) -> dict[str, dict[str, dict]]:
    """Best current value per field, by source precedence, for every entity of a type."""
    if entity_type == "locality" and (snapshot := _offline_snapshot()):
        return snapshot.locality_facts(ids)
    sql = ("SELECT entity_id, field, value, method, source_id, as_of FROM obs.facts "
           "WHERE entity_type = :t AND is_current")
    params: dict[str, Any] = {"t": entity_type}
    if ids is not None:
        sql += " AND entity_id = ANY(:ids)"
        params["ids"] = ids
    best: dict[str, dict[str, dict]] = defaultdict(dict)
    for row in _rows(sql, **params):
        have = best[row.entity_id].get(row.field)
        if have is None or _RANK.get(row.source_id, 99) < _RANK.get(have["source"], 99):
            best[row.entity_id][row.field] = {"value": row.value, "method": row.method,
                                              "source": row.source_id, "as_of": str(row.as_of) if row.as_of else None}
    return best


def _number(fact: dict | None) -> float | None:
    if not fact:
        return None
    value = fact["value"]
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def source_name(source_id: str | None) -> str | None:
    """The registry's readable name for a source id, so the page never shows an internal id."""
    if not source_id:
        return None
    global _SOURCE_NAMES
    if _SOURCE_NAMES is None:
        from pipelines.ondemand import CONTEXT
        from pipelines.sources import ALL
        _SOURCE_NAMES = {s.id: s.name for s in [*ALL, CONTEXT]}
    return _SOURCE_NAMES.get(source_id, source_id)


_SOURCE_NAMES: dict[str, str] | None = None


def fields(entity: str, facts: dict[str, dict]) -> list[dict]:
    """Every field title in the target schema, with its value or None."""
    out = []
    for key, label, kind, required in TARGET[entity]["fields"]:
        fact = facts.get(key)
        value = fact["value"] if fact else None
        if key == "city" and value == "Bangalore":
            value = "Bengaluru"  # the catalogue's spelling; the map and ward data say Bengaluru
        out.append({"key": key, "label": label, "type": kind, "required": required,
                    "value": value,
                    "method": fact["method"] if fact else None,
                    "source": source_name(fact["source"]) if fact else None,
                    "as_of": fact["as_of"] if fact else None})
    return out


# ---------- places: country, state, district ----------

@cached(900)
def places(level: str) -> dict:
    if _offline_snapshot():
        return _collection([])  # The catalogue has centres, not administrative boundaries.
    rows = _rows("SELECT e.entity_id, e.name, e.geometry, e.attrs, s.figures FROM core.entities e "
                 "LEFT JOIN mart.place_summary s ON s.place_id = e.entity_id "
                 "WHERE e.entity_type = 'place' AND e.attrs->>'level' = :l ORDER BY e.name", l=level)
    population = {k: _number(v.get("population")) for k, v in _current("place").items()} if level in ("ward", "corporation") else {}
    features = []
    for r in rows:
        attrs, figures = r.attrs or {}, r.figures or {}
        price = figures.get("median_locality_price_psf") or {}
        props = {"name": r.name, "level": level, "parent": attrs.get("parent"),
                 "price_psf": price.get("value"), "population": population.get(r.entity_id)}
        if level == "ward":
            props.update({"ward_number": attrs.get("ward_number"), "corporation": attrs.get("corporation")})
        features.append(_feature(r.entity_id, r.geometry, props))
    return _collection(features)


def display_name(name: str | None) -> str | None:
    """Boundary datasets still use the old city name. Show the one people use today."""
    return re.sub(r"\bBangalore\b", "Bengaluru", name) if name else name


@cached(900)
def _place_index() -> dict[str, dict]:
    if snapshot := _offline_snapshot():
        return {"catalogue-city-" + row["slug"]: {"id": "catalogue-city-" + row["slug"],
            "name": display_name(row["name"]), "level": "corporation", "parent": None,
            "lat": float(row["center_lat"]) if row["center_lat"] else None,
            "lon": float(row["center_lng"]) if row["center_lng"] else None}
            for row in snapshot.tables["cities"]}
    rows = _rows("SELECT entity_id, name, attrs->>'level' AS level, attrs->>'parent' AS parent, lat, lon "
                 "FROM core.entities WHERE entity_type = 'place'")
    return {r.entity_id: {"id": r.entity_id, "name": display_name(r.name), "level": r.level, "parent": r.parent,
                          "lat": r.lat, "lon": r.lon} for r in rows}


def place_chain(place_id: str | None) -> list[dict]:
    index, chain, seen = _place_index(), [], set()
    while place_id and place_id in index and place_id not in seen:
        seen.add(place_id)
        item = index[place_id]
        chain.append({"id": item["id"], "name": item["name"], "level": item["level"]})
        place_id = item["parent"]
    return list(reversed(chain))


@cached(300)
def place(place_id: str) -> dict | None:
    if _offline_snapshot():
        item = _place_index().get(place_id)
        if not item:
            return None
        return {**item, "bbox": None, "chain": [], "children": [], "counts": {},
                "median_locality_price_psf": None, "fields": fields("place", {}), "updated_at": None,
                "localities": [], "projects": []}
    rows = _rows("SELECT e.entity_id, e.name, e.geometry, e.attrs, s.figures, s.updated_at "
                 "FROM core.entities e LEFT JOIN mart.place_summary s ON s.place_id = e.entity_id "
                 "WHERE e.entity_type = 'place' AND e.entity_id = :id", id=place_id)
    if not rows:
        return None
    row = rows[0]
    attrs, figures = row.attrs or {}, dict(row.figures or {})
    bbox = list(shape(row.geometry).bounds) if row.geometry else None
    facts = _current("place", [place_id]).get(place_id, {})
    price = figures.pop("median_locality_price_psf", None)
    counts = {
        "localities": figures.get("locality", 0), "projects": figures.get("project", 0),
        "metro_stations": figures.get("metro_station", 0), "major_roads": figures.get("road", 0),
        "schools": figures.get("poi_school", 0), "hospitals": figures.get("poi_hospital", 0),
        "malls": figures.get("poi_mall", 0), "offices": figures.get("poi_office", 0),
        "parks": figures.get("poi_park", 0),
        "dining": figures.get("poi_dining", 0),
    }
    children = [{"id": i["id"], "name": i["name"], "level": i["level"]}
                for i in _place_index().values() if i["parent"] == place_id]
    inside = {"localities": [], "projects": []}
    if attrs.get("level") in ("ward", "corporation"):
        ids = [place_id] + [c["id"] for c in children]
        for r in _rows("SELECT entity_type, entity_id, name FROM core.entities WHERE entity_type IN ('locality', 'project') "
                       "AND place_id = ANY(:ids) ORDER BY name", ids=ids):
            inside["localities" if r.entity_type == "locality" else "projects"].append({"id": r.entity_id, "name": r.name})
    centre = _place_index().get(place_id, {})
    return {"id": place_id, "name": display_name(row.name), "level": attrs.get("level"), "bbox": bbox, **inside,
            "lat": centre.get("lat"), "lon": centre.get("lon"),
            "attrs": {k: attrs.get(k) for k in ("ward_number", "corporation", "zone", "assembly") if attrs.get(k)},
            "chain": place_chain(place_id), "children": sorted(children, key=lambda c: c["name"]),
            "counts": counts, "median_locality_price_psf": price,
            "fields": fields("place", facts),
            "updated_at": row.updated_at.isoformat() if row.updated_at else None}


# ---------- localities ----------

_LOCALITY_PROPS = ("price_psf", "rental_yield", "score_composite", "price_trend_6m", "score_connectivity", "score_lifestyle")


def _locality_props(r, f: dict, has_area: bool) -> dict:
    props = {"name": r.name, "city": (f.get("city") or {}).get("value"), "place": r.place_id,
             "country": (r.attrs or {}).get("country"), "has_area": has_area,
             "in_ward": bool(r.place_id and r.place_id.startswith("gba-ward-"))}
    for key in _LOCALITY_PROPS:
        props[key] = _number(f.get(key))
    props["generated"] = any((f.get(k) or {}).get("method") == "generated" for k in _LOCALITY_PROPS)
    return props


@cached(600)
def _area_ids() -> set[str]:
    return {r.locality_id for r in _rows("SELECT locality_id FROM mart.locality_area")}


@cached(600)
def localities() -> dict:
    """Locality centres. Used for labels, search and localities that have no area yet."""
    if snapshot := _offline_snapshot():
        return _collection(snapshot.locality_features())
    rows = _rows("SELECT entity_id, name, lat, lon, place_id, attrs FROM core.entities "
                 "WHERE entity_type = 'locality' AND lat IS NOT NULL")
    facts, areas = _current("locality"), _area_ids()
    return _collection([_feature(r.entity_id, _point(r.lat, r.lon),
                                 _locality_props(r, facts.get(r.entity_id, {}), r.entity_id in areas)) for r in rows])


@cached(600)
def locality_areas() -> dict:
    if _offline_snapshot():
        return _collection([])
    """Locality areas drawn by the pipelines (estimated until official shapes exist)."""
    rows = _rows("SELECT e.entity_id, e.name, e.place_id, e.attrs, a.geometry FROM mart.locality_area a "
                 "JOIN core.entities e ON e.entity_type = 'locality' AND e.entity_id = a.locality_id")
    facts = _current("locality")
    return _collection([_feature(r.entity_id, r.geometry, _locality_props(r, facts.get(r.entity_id, {}), True))
                        for r in rows])


def locality(locality_id: str) -> dict | None:
    if snapshot := _offline_snapshot():
        feature = next((f for f in localities()["features"] if f["id"] == locality_id), None)
        if feature is None:
            return None
        from . import buyer_data
        lon, lat = feature["geometry"]["coordinates"]
        return {"id": locality_id, "name": feature["properties"]["name"], "lat": lat, "lon": lon,
                "chain": [], "fields": fields("locality", snapshot.locality_facts([locality_id]).get(locality_id, {})),
                "boundary": None, "projects": [{"id": f"listing-{p['id']}", "name": p["name"]}
                    for p in buyer_data.catalogue()["items"] if p.get("area_slug") == locality_id]}
    rows = _rows("SELECT entity_id, name, lat, lon, place_id FROM core.entities "
                 "WHERE entity_type = 'locality' AND entity_id = :id", id=locality_id)
    if not rows:
        return None
    r = rows[0]
    facts = _current("locality", [locality_id]).get(locality_id, {})
    projects = _rows("SELECT entity_id, name FROM core.entities WHERE entity_type = 'project' "
                     "AND attrs->>'locality_slug' = :id ORDER BY name", id=locality_id)
    area = _rows("SELECT method, note, geometry FROM mart.locality_area WHERE locality_id = :id", id=locality_id)
    boundary = None
    if area:
        boundary = {"method": area[0].method, "note": area[0].note, "bbox": list(shape(area[0].geometry).bounds)}
    return {"id": r.entity_id, "name": r.name, "lat": r.lat, "lon": r.lon,
            "chain": place_chain(r.place_id), "fields": fields("locality", facts), "boundary": boundary,
            "projects": [{"id": p.entity_id, "name": p.name} for p in projects]}


# ---------- projects ----------

def _card_value(card: dict, key: str):
    item = card.get(key)
    return item.get("value") if isinstance(item, dict) else None


@cached(300)
def _projects() -> dict:
    rows = _rows("SELECT e.entity_id, e.name, e.lat, e.lon, e.place_id, c.card, x.context FROM core.entities e "
                 "LEFT JOIN mart.project_card c ON c.project_id = e.entity_id "
                 "LEFT JOIN mart.project_context x ON x.project_id = e.entity_id "
                 "WHERE e.entity_type = 'project' AND e.lat IS NOT NULL")
    features = []
    for r in rows:
        card = r.card or {}
        features.append(_feature(r.entity_id, _point(r.lat, r.lon), {
            "name": r.name, "place": r.place_id,
            "builder": _card_value(card, "builder"), "status": _card_value(card, "status"),
            "locality": _card_value(card, "locality"), "city": _card_value(card, "city"),
            "price_min": _number(card.get("price_min")), "price_max": _number(card.get("price_max")),
            # Nearest of each amenity (km only), so the map can score every project for the buyer.
            "nearest": {k: {"km": v.get("km"), "name": v.get("name")} for k, v in (r.context or {}).items()
                        if isinstance(v, dict) and v.get("km") is not None},
        }))
    return _collection(features)


def projects() -> dict:
    from .public_projects import features
    if _offline_snapshot():
        return features(_collection([]))
    try:
        base = _projects()
    except Exception:
        base = _collection([])
    return features(base)


def project(project_id: str) -> dict | None:
    from .public_projects import detail, listing_id
    if listing_id(project_id) is not None:
        return detail(project_id)
    rows = _rows("SELECT e.entity_id, e.name, e.lat, e.lon, e.place_id, c.card, x.context, x.method, x.computed_at "
                 "FROM core.entities e LEFT JOIN mart.project_card c ON c.project_id = e.entity_id "
                 "LEFT JOIN mart.project_context x ON x.project_id = e.entity_id "
                 "WHERE e.entity_type = 'project' AND e.entity_id = :id", id=project_id)
    if not rows:
        return None
    r = rows[0]
    card = r.card or {}
    nearby = None
    if r.context:
        nearby = {"method": r.method, "computed_at": r.computed_at.isoformat() if r.computed_at else None,
                  "places": r.context}
    from .listing_review import map_project
    return map_project({"id": r.entity_id, "name": r.name, "lat": r.lat, "lon": r.lon,
            "chain": place_chain(r.place_id), "fields": fields("project", card), "nearby": nearby})


# ---------- metro and places nearby ----------

@cached(900)
def metro() -> dict:
    if _offline_snapshot():
        return _collection([])
    rows = _rows("SELECT entity_id, name, lat, lon, attrs FROM core.entities "
                 "WHERE entity_type = 'metro_station' AND lat IS NOT NULL")
    # OpenStreetMap routes often list platforms rather than the station, so most stations
    # don't name their line. Those take the line whose track passes within about 250 m.
    lines = [(f["id"], f["properties"], shape(f["geometry"])) for f in metro_lines()["features"] if f.get("geometry")]
    tree = STRtree([g for _, _, g in lines]) if lines else None
    features = []
    for r in rows:
        attrs = r.attrs or {}
        colour, ids, name = attrs.get("colour"), list(attrs.get("lines") or []), attrs.get("line")
        if tree is not None and not ids:  # not a stop on any line relation: take the nearest line
            here = Point(r.lon, r.lat)
            near = [lines[i] for i in tree.query(here.buffer(0.0025), predicate="intersects")]
            near.sort(key=lambda item: item[2].distance(here))
            if near:
                colour = near[0][1].get("colour")
                ids = sorted({item[0] for item in near if item[1].get("name") == near[0][1].get("name")})
                name = near[0][1].get("name")
        features.append(_feature(r.entity_id, _point(r.lat, r.lon), {
            "name": r.name, "line": name, "status": attrs.get("status"), "colour": colour, "lines": ",".join(ids),
            **({"stage": attrs.get("stage") or "Planned", "target_year": attrs.get("target_year")}
               if attrs.get("status") == "planned" else {})}))
    return _collection(features)


@cached(900)
def metro_lines() -> dict:
    if _offline_snapshot():
        return _collection([])
    rows = _rows("SELECT entity_id, name, geometry, attrs FROM core.entities "
                 "WHERE entity_type = 'metro_line' AND geometry IS NOT NULL")
    return _collection([_feature(r.entity_id, r.geometry, {
        "name": r.name, "colour": (r.attrs or {}).get("colour"), "status": (r.attrs or {}).get("status"),
        "ref": (r.attrs or {}).get("ref"), "network": (r.attrs or {}).get("network"),
        "stage": (r.attrs or {}).get("stage"), "target_year": (r.attrs or {}).get("target_year")}) for r in rows])


POI_CATEGORIES = ("school", "hospital", "mall", "office", "dining", "park")
POI_LIMIT = 1500


def _poi_props(row) -> dict:
    """Name, category and the place's own short facts, joined so map tiles can carry them."""
    props = {"name": row.name, "category": row.category}
    details = getattr(row, "details", None)
    if details:
        props["details"] = details if isinstance(details, str) else " · ".join(details)
    return props


def pois(west: float, south: float, east: float, north: float, categories: list[str]) -> dict:
    wanted = [c for c in categories if c in POI_CATEGORIES] or list(POI_CATEGORIES)
    rows = _rows("SELECT entity_id, name, lat, lon, attrs->>'category' AS category, attrs->'details' AS details "
                 "FROM core.entities WHERE entity_type = 'poi' AND lat BETWEEN :s AND :n AND lon BETWEEN :w AND :e "
                 "AND attrs->>'category' = ANY(:c) LIMIT :lim",
                 s=south, n=north, w=west, e=east, c=wanted, lim=POI_LIMIT + 1)
    collection = _collection([_feature(r.entity_id, _point(r.lat, r.lon), _poi_props(r)) for r in rows[:POI_LIMIT]])
    collection["truncated"] = len(rows) > POI_LIMIT
    return collection


AREA_REACH_KM = 1.0  # an area with no boundary of its own: what sits within this of its centre
AREA_AMENITY_LIMIT = 400


@cached(600)
def area_amenities(kind: str, area_id: str, categories: tuple[str, ...]) -> dict | None:
    """The chosen amenities inside a ward or locality, for highlighting on the map. Uses the
    area's boundary when we have one (ward map, or the estimated locality area), otherwise a
    1 km circle round its centre. Metro means open stations."""
    if kind == "place":
        rows = _rows("SELECT lat, lon, geometry FROM core.entities WHERE entity_type = 'place' AND entity_id = :id", id=area_id)
    else:
        rows = _rows("SELECT e.lat, e.lon, a.geometry FROM core.entities e LEFT JOIN mart.locality_area a "
                     "ON a.locality_id = e.entity_id WHERE e.entity_type = 'locality' AND e.entity_id = :id", id=area_id)
    if not rows or rows[0].lat is None:
        return None
    row = rows[0]
    reach = "boundary" if row.geometry else "circle"
    if row.geometry:
        outline = shape(row.geometry)
    else:
        scale = math.cos(math.radians(row.lat))
        outline = Point(row.lon, row.lat).buffer(AREA_REACH_KM / 110.57, 32)
        outline = shapely.affinity.scale(outline, xfact=1 / scale, yfact=1.0, origin=(row.lon, row.lat))
    west, south, east, north = outline.bounds
    wanted = [c for c in categories if c in POI_CATEGORIES]
    found = []
    if wanted:
        found += _rows("SELECT entity_id, name, lat, lon, attrs->>'category' AS category, attrs->'details' AS details "
                       "FROM core.entities WHERE entity_type = 'poi' AND lat BETWEEN :s AND :n AND lon BETWEEN :w AND :e "
                       "AND attrs->>'category' = ANY(:c)", s=south, n=north, w=west, e=east, c=wanted)
    if "metro" in categories:
        found += _rows("SELECT entity_id, name, lat, lon, 'metro' AS category, attrs->>'line' AS details FROM core.entities "
                       "WHERE entity_type = 'metro_station' AND coalesce(attrs->>'status', 'open') <> 'planned' "
                       "AND lat BETWEEN :s AND :n AND lon BETWEEN :w AND :e", s=south, n=north, w=west, e=east)
    prepared = shapely.prepared.prep(outline)
    inside = [r for r in found if r.lat is not None and prepared.contains(Point(r.lon, r.lat))]
    counts: dict[str, int] = {}
    for r in inside:
        counts[r.category] = counts.get(r.category, 0) + 1
    collection = _collection([_feature(r.entity_id, _point(r.lat, r.lon), _poi_props(r))
                              for r in inside[:AREA_AMENITY_LIMIT]])
    collection.update({"counts": counts, "reach": reach, "truncated": len(inside) > AREA_AMENITY_LIMIT})
    return collection


SURROUND_KM = 2.0


@cached(600)
def surroundings(lat: float, lon: float, radius_km: float = SURROUND_KM) -> dict:
    """What sits around a site: amenities by kind and metro stations (open and planned) within
    `radius_km`, the nearest main road, and the ward it falls in with its official population.
    Counts come from OpenStreetMap and the GBA ward map, so they are measured, not estimated."""
    dlat = radius_km / 110.57
    dlon = radius_km / (111.32 * math.cos(math.radians(lat)))
    box = {"s": lat - dlat, "n": lat + dlat, "w": lon - dlon, "e": lon + dlon}

    def km(r) -> float:
        return math.hypot((r.lat - lat) * 110.57, (r.lon - lon) * 111.32 * math.cos(math.radians(lat)))

    counts: dict[str, int] = {c: 0 for c in POI_CATEGORIES}
    for r in _rows("SELECT lat, lon, attrs->>'category' AS category FROM core.entities WHERE entity_type = 'poi' "
                   "AND lat BETWEEN :s AND :n AND lon BETWEEN :w AND :e", **box):
        if r.category in counts and km(r) <= radius_km:
            counts[r.category] += 1
    metro = {"open": 0, "planned": 0}
    for r in _rows("SELECT lat, lon, coalesce(attrs->>'status', 'open') AS status FROM core.entities "
                   "WHERE entity_type = 'metro_station' AND lat BETWEEN :s AND :n AND lon BETWEEN :w AND :e", **box):
        if km(r) <= radius_km:
            metro["planned" if r.status == "planned" else "open"] += 1
    road = None
    with db.engine().connect() as conn:
        from pipelines import ondemand
        nearest, _counts = ondemand.nearest_to(conn, lat, lon)
    if nearest.get("major_road"):
        road = {"name": nearest["major_road"]["name"], "km": nearest["major_road"]["km"]}
    ward = None
    hit = Point(lon, lat)
    for f in places("ward")["features"]:
        if f["geometry"] and shape(f["geometry"]).contains(hit):
            ward = {"id": f["id"], "name": f["properties"]["name"], "population": f["properties"].get("population")}
            break
    return {"radius_km": radius_km, "counts": counts, "metro": metro, "main_road": road, "ward": ward,
            "method": "measured", "source": "OpenStreetMap; ward and population from the GBA ward map"}


# ---------- search ----------

@cached(600)
def _area_search_index() -> list[dict]:
    items = []
    for p in _place_index().values():
        if p["level"] in ("state", "district", "corporation", "ward"):
            parent = _place_index().get(p["parent"] or "", {}).get("name")
            items.append({"id": p["id"], "kind": p["level"], "name": p["name"], "hint": parent,
                          "lat": p["lat"], "lon": p["lon"]})
    for feature in localities()["features"]:
        lon, lat = feature["geometry"]["coordinates"]
        props = feature["properties"]
        items.append({"id": props["id"], "kind": "locality", "name": props["name"], "hint": props.get("city"), "lat": lat, "lon": lon})
    return items


def _search_index() -> list[dict]:
    items = [dict(item) for item in _area_search_index()]
    for f in projects()["features"]:
        lon, lat = f["geometry"]["coordinates"]
        p = f["properties"]
        items.append({"id": p["id"], "kind": "project", "name": p["name"],
                      "hint": ", ".join(x for x in (p.get("locality"), p.get("city")) if x) or None,
                      "lat": lat, "lon": lon})
    for item in items:
        item["_key"] = _norm(item["name"])
    return items


def _norm(value: str | None) -> str:
    normal = re.sub(r"[^a-z0-9]+", " ", (value or "").casefold()).strip()
    return re.sub(r"\bbangalore\b", "bengaluru", normal)


_KIND_ORDER = {"state": 0, "district": 1, "corporation": 2, "locality": 3, "ward": 4, "project": 5}


def search(query: str, limit: int = 12) -> list[dict]:
    q = _norm(query)
    if len(q) < 2:
        return []
    scored = []
    for item in _search_index():
        key = item["_key"]
        if key == q:
            score = 0
        elif key.startswith(q):
            score = 1
        elif f" {q}" in f" {key}":
            score = 2
        elif q in key:
            score = 3
        else:
            continue
        scored.append((score, _KIND_ORDER[item["kind"]], len(key), item))
    scored.sort(key=lambda s: s[:3])
    return [{k: v for k, v in s[3].items() if not k.startswith("_")} for s in scored[:limit]]


def methods() -> dict[str, str]:
    return METHODS


def clear_caches() -> None:
    for fn in (places, _place_index, place, area_amenities, localities, locality_areas, _area_ids, _area_search_index, _projects, metro, metro_lines, coverage):
        fn.clear()  # type: ignore[attr-defined]


def dumps(value: Any) -> str:
    return json.dumps(value, default=str, separators=(",", ":"))


@cached(600)
def coverage() -> dict:
    if snapshot := _offline_snapshot():
        areas, listings = snapshot.catalogue()
        return {"states": 0, "districts": 0, "wards": 0, "localities": len(areas), "projects": len(listings),
                "places_nearby": 0, "metro_stations": 0}
    counts = dict(_rows("SELECT CASE WHEN entity_type = 'place' THEN 'place_' || (attrs->>'level') ELSE entity_type END, "
                        "count(*) FROM core.entities GROUP BY 1"))
    return {"states": counts.get("place_state", 0), "districts": counts.get("place_district", 0),
            "wards": counts.get("place_ward", 0), "localities": counts.get("locality", 0),
            "projects": counts.get("project", 0), "places_nearby": counts.get("poi", 0),
            "metro_stations": counts.get("metro_station", 0)}


def nearest(lat: float, lon: float) -> dict:
    """Nearest school, hospital, metro, mall, office, dining and main road to a point, with
    counts within 1 km. Straight-line distance, estimated minutes (pipelines.ondemand)."""
    from pipelines import ondemand
    key = (round(lat, 4), round(lon, 4))
    hit = _NEAREST.get(key)
    if hit:
        return hit
    with db.engine().connect() as conn:
        places, counts = ondemand.nearest_to(conn, key[0], key[1])
    result = {"lat": key[0], "lon": key[1], "nearest": places, "within_1km": counts, "method": ondemand.METHOD_NOTE}
    if len(_NEAREST) > 5000:
        _NEAREST.clear()
    _NEAREST[key] = result
    return result


_NEAREST: dict[tuple, dict] = {}


def ask(question: str, bbox: list[float] | None, workplace: dict | None, scope_name: str, city: str = "") -> dict:
    """Compatibility entry point; both React QA surfaces now use grounded Groq selection."""
    from .grounded_assistant import answer
    return answer(question, city=city, bbox=bbox, workplace=workplace)



CITY_NAMES = {"Bangalore": "Bengaluru", "Delhi": "Delhi NCR"}


@cached(900)
def cities() -> list[dict]:
    """Localities and projects per city, for the landing page."""
    out: dict[str, dict] = {}
    for f in localities()["features"]:
        city = f["properties"].get("city")
        if city:
            out.setdefault(CITY_NAMES.get(city, city), {"localities": 0, "projects": 0})["localities"] += 1
    for f in projects()["features"]:
        city = f["properties"].get("city")
        if city:
            out.setdefault(CITY_NAMES.get(city, city), {"localities": 0, "projects": 0})["projects"] += 1
    wards = coverage().get("wards", 0)
    return sorted(({"name": k, **v, "wards": wards if k == "Bengaluru" else 0} for k, v in out.items()),
                  key=lambda c: (-c["projects"], -c["localities"]))
