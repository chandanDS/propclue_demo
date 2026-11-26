"""Ready answers for the app: a summary per place, a card per project and an area per locality.

The app reads these tables only. They are rebuilt after every run; at today's size a full
rebuild takes about a second, which is simpler than tracking exactly which places changed.
"""
from __future__ import annotations

import json
import statistics
import time
from collections import defaultdict

import math

import shapely
from shapely.geometry import MultiPoint, Point, mapping, shape
from shapely.ops import transform, unary_union
from shapely.strtree import STRtree
from sqlalchemy import text
from sqlalchemy.engine import Connection

# When two sources give the same field, the first in this list wins on the card.
PRECEDENCE = ["portfolio_listings", "project_context", "catalogue_projects", "catalogue_localities",
              "area_dna", "catalogue_builders", "datameet_boundaries", "osm_india_south", "osm_india_west",
              "osm_india_north", "osm_gcc", "osm_nearby"]
OUTSIDE = "outside-loaded-boundaries"


def assign_places(conn: Connection) -> int:
    """Put every located entity in the deepest place that holds it: a ward where wards exist,
    otherwise its district. Re-checks everything, so a newly loaded ward map takes effect."""
    entities = conn.execute(text(
        "SELECT entity_type, entity_id, lat, lon, place_id FROM core.entities "
        "WHERE lat IS NOT NULL AND entity_type <> 'place'")).all()
    if not entities:
        return 0
    trees = {}
    for level in ("ward", "district"):
        rows = conn.execute(text(
            "SELECT entity_id, geometry FROM core.entities WHERE entity_type = 'place' "
            "AND attrs->>'level' = :l AND geometry IS NOT NULL"), {"l": level}).all()
        if rows:
            trees[level] = (rows, STRtree([shape(row.geometry) for row in rows]))
    if "district" not in trees:
        return 0
    updates = []
    for row in entities:
        point = Point(row.lon, row.lat)
        place = OUTSIDE
        for level in ("ward", "district"):
            if level not in trees:
                continue
            rows, tree = trees[level]
            hits = tree.query(point, predicate="within")
            if len(hits):
                place = rows[int(hits[0])].entity_id
                break
        if place != row.place_id:
            updates.append({"t": row.entity_type, "i": row.entity_id, "p": place})
    if updates:
        conn.execute(text("UPDATE core.entities SET place_id = :p WHERE entity_type = :t AND entity_id = :i"), updates)
    return len(updates)


def place_summaries(conn: Connection) -> int:
    places = {row.entity_id: row for row in conn.execute(text(
        "SELECT entity_id, name, attrs->>'level' AS level, attrs->>'parent' AS parent "
        "FROM core.entities WHERE entity_type = 'place'"))}
    if not places:
        return 0
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for row in conn.execute(text(
            "SELECT place_id, CASE WHEN entity_type = 'poi' THEN 'poi_' || (attrs->>'category') ELSE entity_type END AS kind, "
            "count(*) AS n FROM core.entities WHERE place_id IS NOT NULL AND entity_type <> 'place' GROUP BY 1, 2")):
        counts[row.place_id][row.kind] += row.n
    prices: dict[str, list[float]] = defaultdict(list)
    for row in conn.execute(text(
            "SELECT e.place_id, (f.value #>> '{}')::float AS v FROM obs.facts f "
            "JOIN core.entities e ON e.entity_type = 'locality' AND e.entity_id = f.entity_id "
            "WHERE f.entity_type = 'locality' AND f.field = 'price_psf' AND f.is_current AND e.place_id IS NOT NULL")):
        prices[row.place_id].append(row.v)

    def climb(place_id: str):
        seen = set()
        while place_id and place_id in places and place_id not in seen:
            seen.add(place_id)
            yield place_id
            place_id = places[place_id].parent

    total: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    price_all: dict[str, list[float]] = defaultdict(list)
    for district, kinds in counts.items():
        for place in climb(district):
            for kind, n in kinds.items():
                total[place][kind] += n
    for district, values in prices.items():
        for place in climb(district):
            price_all[place].extend(values)

    rows = []
    for place_id, place in places.items():
        figures = dict(total.get(place_id, {}))
        values = price_all.get(place_id)
        if values:
            figures["median_locality_price_psf"] = {"value": round(statistics.median(values)),
                                                    "localities": len(values), "method": "generated"}
        rows.append({"p": place_id, "l": place.level, "n": place.name, "parent": place.parent,
                     "f": json.dumps(figures)})
    conn.execute(text("""
        INSERT INTO mart.place_summary (place_id, level, name, parent_id, figures, updated_at)
        VALUES (:p, :l, :n, :parent, CAST(:f AS jsonb), now())
        ON CONFLICT (place_id) DO UPDATE SET level = EXCLUDED.level, name = EXCLUDED.name,
            parent_id = EXCLUDED.parent_id, figures = EXCLUDED.figures, updated_at = now()
    """), rows)
    return len(rows)


def project_cards(conn: Connection) -> int:
    rank = {source: i for i, source in enumerate(PRECEDENCE)}
    cards: dict[str, dict] = defaultdict(dict)
    for row in conn.execute(text(
            "SELECT entity_id, field, value, method, source_id, as_of FROM obs.facts "
            "WHERE entity_type = 'project' AND is_current")):
        best = cards[row.entity_id].get(row.field)
        if best is None or rank.get(row.source_id, 99) < rank.get(best["source"], 99):
            cards[row.entity_id][row.field] = {"value": row.value, "method": row.method,
                                               "source": row.source_id, "as_of": str(row.as_of)}
    rows = [{"p": pid, "c": json.dumps(card)} for pid, card in cards.items()]
    if rows:
        conn.execute(text("""
            INSERT INTO mart.project_card (project_id, card, updated_at) VALUES (:p, CAST(:c AS jsonb), now())
            ON CONFLICT (project_id) DO UPDATE SET card = EXCLUDED.card, updated_at = now()
        """), rows)
    return len(rows)


# Locality areas. Where official wards exist (Bengaluru) the wards are the areas and no cells
# are drawn. Elsewhere no source gives locality boundaries yet (decision D03), so each city is
# shared out between its locality centres: every spot goes to the nearest centre, trimmed to
# the districts the city sits in and to AREA_REACH_KM from a centre. The result is labelled
# estimated. Official ward or locality shapes replace it later under the same ids.
AREA_REACH_KM = 2.5
AREA_NOTE = "Drawn around the locality centre from the nearest-centre rule. Not an official boundary."


def _rounded(value):
    if isinstance(value, (list, tuple)):
        if value and isinstance(value[0], (int, float)):
            return [round(float(value[0]), 5), round(float(value[1]), 5)]
        return [_rounded(v) for v in value]
    return value


def locality_areas(conn: Connection) -> int:
    rows = conn.execute(text(
        "SELECT e.entity_id, e.lat, e.lon, e.place_id, f.value #>> '{}' AS city FROM core.entities e "
        "LEFT JOIN obs.facts f ON f.entity_type = 'locality' AND f.entity_id = e.entity_id "
        "AND f.field = 'city' AND f.is_current "
        "WHERE e.entity_type = 'locality' AND e.lat IS NOT NULL "
        "AND (e.place_id IS NULL OR e.place_id NOT LIKE 'gba-ward-%')")).all()
    districts = {r.entity_id: shape(r.geometry) for r in conn.execute(text(
        "SELECT entity_id, geometry FROM core.entities WHERE entity_type = 'place' "
        "AND attrs->>'level' = 'district' AND geometry IS NOT NULL"))}
    cities: dict[str, list] = defaultdict(list)
    for row in rows:
        cities[row.city or "?"].append(row)

    out = []
    for city, items in cities.items():
        # Work in a local flat frame so distances are roughly metres-true.
        lat0 = sum(r.lat for r in items) / len(items)
        kx = math.cos(math.radians(lat0))
        fwd = lambda x, y, z=None: (x * kx, y)  # noqa: E731
        back = lambda x, y, z=None: (x / kx, y)  # noqa: E731
        reach = AREA_REACH_KM / 111.0
        seen: dict[tuple, str] = {}
        centres = []
        for r in items:
            key = (round(r.lon, 5), round(r.lat, 5))
            if key in seen:
                continue  # two localities on one point: the first keeps the area
            seen[key] = r.entity_id
            centres.append((r, Point(r.lon * kx, r.lat)))
        clip = unary_union([p.buffer(reach, 24) for _, p in centres])
        land = [districts[r.place_id] for r, _ in centres if r.place_id in districts]
        if land:
            clip = clip.intersection(transform(fwd, unary_union(list({id(g): g for g in land}.values()))))
        if len(centres) == 1:
            cells = [clip]
        else:
            cells = list(shapely.voronoi_polygons(MultiPoint([p for _, p in centres]), extend_to=clip).geoms)
        tree = shapely.STRtree(cells)
        for r, p in centres:
            hits = tree.query(p, predicate="intersects")
            if not len(hits):
                continue
            area = cells[int(hits[0])].intersection(clip).intersection(p.buffer(reach, 24))
            if area.is_empty:
                continue
            if area.geom_type == "GeometryCollection":
                area = unary_union([g for g in area.geoms if g.geom_type in ("Polygon", "MultiPolygon")])
            geo = mapping(transform(back, area.simplify(0.0002)))
            out.append({"id": r.entity_id, "c": None if city == "?" else city, "m": "estimated", "n": AREA_NOTE,
                        "g": json.dumps({"type": geo["type"], "coordinates": _rounded(geo["coordinates"])})})
    conn.execute(text("DELETE FROM mart.locality_area"))
    if out:
        conn.execute(text("""
            INSERT INTO mart.locality_area (locality_id, city, geometry, method, note, updated_at)
            VALUES (:id, :c, CAST(:g AS jsonb), :m, :n, now())
        """), out)
    return len(out)


def rebuild(conn: Connection) -> str:
    started = time.monotonic()
    placed = assign_places(conn)
    places = place_summaries(conn)
    cards = project_cards(conn)
    areas = locality_areas(conn)
    conn.commit()
    return (f"{placed:,} entities placed in districts; {places:,} place summaries and {cards:,} project cards "
            f"rebuilt, {areas:,} locality areas drawn, in {time.monotonic() - started:.1f} s")
