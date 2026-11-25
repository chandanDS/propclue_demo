"""Ready answers for the app: a summary per place and a card per project.

The app reads these tables only. They are rebuilt after every run; at today's size a full
rebuild takes about a second, which is simpler than tracking exactly which places changed.
"""
from __future__ import annotations

import json
import statistics
import time
from collections import defaultdict

from shapely.geometry import Point, shape
from shapely.strtree import STRtree
from sqlalchemy import text
from sqlalchemy.engine import Connection

# When two sources give the same field, the first in this list wins on the card.
PRECEDENCE = ["portfolio_listings", "project_context", "catalogue_projects", "catalogue_localities",
              "area_dna", "catalogue_builders", "datameet_boundaries", "osm_india_south", "osm_india_west",
              "osm_india_north", "osm_gcc", "osm_nearby"]
OUTSIDE = "outside-loaded-boundaries"


def assign_places(conn: Connection) -> int:
    """Put every located entity in its district, by point in polygon."""
    pending = conn.execute(text(
        "SELECT entity_type, entity_id, lat, lon FROM core.entities "
        "WHERE place_id IS NULL AND lat IS NOT NULL AND entity_type <> 'place'")).all()
    if not pending:
        return 0
    districts = conn.execute(text(
        "SELECT entity_id, geometry FROM core.entities WHERE entity_type = 'place' "
        "AND attrs->>'level' = 'district' AND geometry IS NOT NULL")).all()
    if not districts:
        return 0
    shapes = [shape(row.geometry) for row in districts]
    tree = STRtree(shapes)
    updates = []
    for row in pending:
        point = Point(row.lon, row.lat)
        hits = tree.query(point, predicate="within")
        place = districts[int(hits[0])].entity_id if len(hits) else OUTSIDE
        updates.append({"t": row.entity_type, "i": row.entity_id, "p": place})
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


def rebuild(conn: Connection) -> str:
    started = time.monotonic()
    placed = assign_places(conn)
    places = place_summaries(conn)
    cards = project_cards(conn)
    conn.commit()
    return (f"{placed:,} entities placed in districts; {places:,} place summaries and {cards:,} project cards "
            f"rebuilt in {time.monotonic() - started:.1f} s")
