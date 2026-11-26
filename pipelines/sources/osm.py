"""Places nearby, metro stations and major roads from OpenStreetMap.

The weekly loads come from Geofabrik's regional extracts, each cut to the catalogue's cities in
that region. The shared Overpass service is used only on demand, for the few kilometres around
one project outside those cities, because its operators ask that heavy or automated use go
elsewhere.

OpenStreetMap data is ODbL: commercial use is allowed with "Map data from OpenStreetMap" shown
on the map, and these tables stay separate from our own data.
"""
from __future__ import annotations

import hashlib
import json
import re
import os
import time
from pathlib import Path

import requests
from shapely.geometry import LineString, MultiLineString
from shapely.ops import linemerge

from .. import routing
from ..runner import Entity, Fact, Mapping, Output, Source

OVERPASS_URLS = os.environ.get(
    "PROPCLUE_OVERPASS_URLS",
    "https://overpass-api.de/api/interpreter,https://overpass.private.coffee/api/interpreter").split(",")
HEADERS = {"User-Agent": "propclue-data-pipeline/0.1"}
BENGALURU = (12.80, 77.40, 13.20, 77.85)  # south, west, north, east

GEOFABRIK_ROOT = "https://download.geofabrik.de/"
# Each region: its extract and the catalogue cities cut from it, as south, west, north, east.
REGIONS = {
    "osm_india_south": ("asia/india/southern-zone-latest.osm.pbf", "South India: Bengaluru and Hyderabad", {
        "Bengaluru": BENGALURU, "Hyderabad": (17.20, 78.20, 17.60, 78.70)}),
    "osm_india_west": ("asia/india/western-zone-latest.osm.pbf", "West India: Mumbai region, Pune and Ahmedabad", {
        "Mumbai region": (18.88, 72.75, 19.60, 73.20), "Pune": (18.40, 73.70, 18.70, 74.05),
        "Ahmedabad": (22.90, 72.45, 23.15, 72.70)}),
    "osm_india_north": ("asia/india/northern-zone-latest.osm.pbf", "North India: Delhi NCR", {
        "Delhi NCR": (28.40, 76.85, 28.90, 77.55)}),
    "osm_gcc": ("asia/gcc-states-latest.osm.pbf", "UAE: Dubai, Abu Dhabi and the northern emirates", {
        "Dubai": (24.85, 54.90, 25.35, 55.60), "Abu Dhabi": (24.20, 54.20, 24.60, 54.75),
        "Sharjah, Ajman, Umm Al Quwain": (25.25, 55.35, 25.65, 55.65),
        "Ras Al Khaimah": (25.60, 55.80, 25.85, 56.10), "Fujairah": (25.00, 56.25, 25.25, 56.40)}),
}

PLACE_FILTERS = """
  nwr["amenity"~"^(school|college|university|kindergarten)$"]{area};
  nwr["amenity"~"^(hospital|clinic)$"]{area};
  nwr["shop"="mall"]{area};
  nwr["leisure"="park"]{area};
  nwr["leisure"="garden"]["name"]{area};
  nwr["amenity"~"^(restaurant|cafe|fast_food)$"]["name"]{area};
  nwr["office"~"^(it|company)$"]["name"]{area};
  nwr["building"="office"]["name"]{area};
  nwr["landuse"="commercial"]["name"~"tech|it park|sez|business park",i]{area};
  node["railway"="station"]["station"="subway"]{area};
  node["public_transport"="station"]["subway"="yes"]{area};
"""
ROAD_FILTER = 'way["highway"~"^(motorway|trunk|primary)$"]{area};'


def _area(params: dict) -> str:
    if "lat" in params:
        return f"(around:{int(params.get('radius_m', 4000))},{params['lat']},{params['lon']})"
    south, west, north, east = params.get("bbox", BENGALURU)
    return f"({south},{west},{north},{east})"


def _overpass(query: str) -> dict:
    """Ask each public Overpass instance in turn. Someone is waiting on the page, so retry briefly
    and fail clearly rather than wait minutes. Some instances refuse cloud servers, hence the list."""
    problems = []
    for attempt in range(2):
        for url in OVERPASS_URLS:
            try:
                response = requests.post(url, data={"data": query}, headers=HEADERS, timeout=120)
            except requests.RequestException as error:
                problems.append(f"{url.split('/')[2]}: {type(error).__name__}")
                continue
            if response.status_code in (429, 502, 503, 504):
                problems.append(f"{url.split('/')[2]}: HTTP {response.status_code}")
                continue
            response.raise_for_status()
            return response.json()
        time.sleep(10 * (attempt + 1))
    raise ConnectionError("No Overpass instance answered: " + "; ".join(problems[-4:]))


def _fetch(params: dict) -> tuple[bytes, str]:
    area = _area(params)
    places = _overpass(f"[out:json][timeout:240];({PLACE_FILTERS.format(area=area)});out center tags;")
    roads = _overpass(f"[out:json][timeout:240];({ROAD_FILTER.format(area=area)});out geom tags;")
    # Overpass stamps each answer with its own time; drop it so an unchanged map keeps its checksum.
    for answer in (places, roads):
        answer.pop("osm3s", None)
    return json.dumps({"places": places.get("elements", []), "roads": roads.get("elements", [])},
                      sort_keys=True).encode(), "json"


ROAD_CLASSES = {"motorway", "trunk", "primary"}
RAIL_ROUTES = {"subway", "light_rail", "monorail"}
# Bump when the subset's shape changes, so cached subsets are rebuilt.
EXTRACT_VERSION = 5


def _md5(path) -> str:
    digest = hashlib.md5()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _wanted(tags: dict) -> str | None:
    if tags.get("highway") in ROAD_CLASSES:
        return "road"
    amenity = tags.get("amenity")
    if amenity in ("school", "college", "university", "kindergarten", "hospital", "clinic"):
        return "place"
    if amenity in ("restaurant", "cafe", "fast_food") and tags.get("name"):
        return "place"
    if tags.get("shop") == "mall":
        return "place"
    if tags.get("leisure") == "park" or (tags.get("leisure") == "garden" and tags.get("name")):
        return "place"
    if tags.get("name") and (tags.get("office") in ("it", "company") or tags.get("building") == "office"):
        return "place"
    name = (tags.get("name") or "").casefold()
    if tags.get("landuse") == "commercial" and any(word in name for word in ("tech", "it park", "sez", "business park")):
        return "place"
    if tags.get("station") == "subway" or (tags.get("public_transport") == "station" and tags.get("subway") == "yes") \
            or _future_station(tags):
        return "place"
    return None


def _fetch_extract(region: str, params: dict) -> tuple[bytes, str]:
    """Stream one Geofabrik extract, keep the region's cities, delete the download.

    Geofabrik publishes extracts for exactly this kind of use, unlike the shared Overpass service.
    The cut is done in two passes so memory stays near 400 MB: nodes inside the boxes first, then
    the ways that use them. Parks mapped as multipolygons get their centre from their outer ways.
    """
    import hashlib
    import os
    import tempfile
    from array import array

    import numpy as np
    import osmium

    from .. import db

    path_part, _label, cities = REGIONS[region]
    url = GEOFABRIK_ROOT + path_part
    boxes = [list(box) for box in cities.values()]
    south, west = min(b[0] for b in boxes), min(b[1] for b in boxes)
    north, east = max(b[2] for b in boxes), max(b[3] for b in boxes)
    md5 = requests.get(url + ".md5", headers=HEADERS, timeout=60).text.split()[0]
    cache = db.RAW_ROOT / region / "extract-cache.json"
    if cache.exists():
        cached = json.loads(cache.read_text())
        if cached.get("md5") == md5 and cached.get("boxes") == boxes and cached.get("version") == EXTRACT_VERSION \
                and os.path.exists(cached["subset"]) and (db.RAW_ROOT / region / routing.GRAPH_FILE).exists():
            with open(cached["subset"], "rb") as handle:
                return handle.read(), "json"

    def inside(lat: float, lon: float) -> bool:
        if not (south <= lat <= north and west <= lon <= east):
            return False
        return any(b[0] <= lat <= b[2] and b[1] <= lon <= b[3] for b in boxes)

    # A copy already on disk (PROPCLUE_OSM_CACHE) is used when its checksum matches Geofabrik's.
    kept = Path(os.environ["PROPCLUE_OSM_CACHE"]) / Path(path_part).name if os.environ.get("PROPCLUE_OSM_CACHE") else None
    if kept is not None and kept.exists() and _md5(kept) == md5:
        path = str(kept)
    else:
        kept = None
        handle, path = tempfile.mkstemp(suffix=".osm.pbf", dir=os.environ.get("PROPCLUE_TMP"))
        os.close(handle)
    try:
        if kept is None:
            digest = hashlib.md5()
            with requests.get(url, headers=HEADERS, stream=True, timeout=600) as response, open(path, "wb") as out:
                response.raise_for_status()
                for chunk in response.iter_content(1 << 20):
                    out.write(chunk)
                    digest.update(chunk)
            if digest.hexdigest() != md5:
                raise ValueError("The downloaded extract does not match Geofabrik's checksum")

        # Metro and light rail routes: name, line number, colour and status from the route
        # relation, stations from its stop members, track from its member ways.
        routes, route_ways, stop_lines = [], set(), {}
        park_rels, park_ways = [], set()
        for rel in osmium.FileProcessor(path, osmium.osm.RELATION):
            tags = dict(rel.tags)
            if tags.get("type") == "multipolygon" and _wanted(tags) == "place" and category(tags) == "park":
                outer = [m.ref for m in rel.members if m.type == "w" and m.role in ("outer", "")]
                if outer:
                    park_rels.append({"id": rel.id, "tags": tags, "ways": outer})
                    park_ways.update(outer)
                continue
            if not metro_route(tags):
                continue
            ways = [m.ref for m in rel.members if m.type == "w" and m.role in ("", "forward", "backward")]
            stops = [m.ref for m in rel.members if m.type == "n" and (m.role.startswith("stop") or m.role.startswith("platform"))]
            routes.append({"id": rel.id, "tags": tags, "ways": ways, "stops": stops})
            route_ways.update(ways)
            for ref in stops:
                stop_lines.setdefault(ref, []).append(rel.id)

        ids, lats, lons, places = array("q"), array("d"), array("d"), []
        for node in osmium.FileProcessor(path, osmium.osm.NODE):
            location = node.location
            if not location.valid():
                continue
            lat, lon = location.lat, location.lon
            if inside(lat, lon):
                ids.append(node.id)
                lats.append(lat)
                lons.append(lon)
                if len(node.tags):
                    tags = dict(node.tags)
                    if _wanted(tags) == "place":
                        places.append({"type": "node", "id": node.id, "lat": lat, "lon": lon, "tags": tags})
        order = np.argsort(np.frombuffer(ids, dtype=np.int64))
        sorted_ids = np.frombuffer(ids, dtype=np.int64)[order]
        lat_arr, lon_arr = np.frombuffer(lats, dtype=np.float64)[order], np.frombuffer(lons, dtype=np.float64)[order]

        roads, tracks = [], {}
        edges = routing.EdgeCollector()
        park_parts: dict[int, tuple[float, float, int]] = {}
        for way in osmium.FileProcessor(path, osmium.osm.WAY):
            in_route = way.id in route_ways
            in_park = way.id in park_ways
            if not len(way.tags) and not in_route and not in_park:
                continue
            tags = dict(way.tags)
            kind = _wanted(tags) or ("track" if in_route else None)
            if in_park:
                refs = np.fromiter((n.ref for n in way.nodes), dtype=np.int64)
                if len(refs) and len(sorted_ids):
                    slots = np.clip(np.searchsorted(sorted_ids, refs), 0, len(sorted_ids) - 1)
                    slots = slots[sorted_ids[slots] == refs]
                    if len(slots):
                        park_parts[way.id] = (float(lat_arr[slots].sum()), float(lon_arr[slots].sum()), len(slots))
            drivable = tags.get("highway") in routing.SPEEDS
            if kind is None and not drivable:
                continue
            refs = np.fromiter((n.ref for n in way.nodes), dtype=np.int64)
            if not len(refs) or not len(sorted_ids):
                continue
            slots = np.clip(np.searchsorted(sorted_ids, refs), 0, len(sorted_ids) - 1)
            found = sorted_ids[slots] == refs
            if drivable:
                edges.add(tags, slots, found)
            if kind is None:
                continue
            if not found.any():
                continue
            points = [{"lat": round(float(lat_arr[s]), 7), "lon": round(float(lon_arr[s]), 7)} for s in slots[found]]
            if in_route:
                tracks[way.id] = [[p["lon"], p["lat"]] for p in points]
                if kind == "track":
                    continue
            if kind == "road":
                roads.append({"type": "way", "id": way.id, "tags": tags, "geometry": points})
            else:
                center = {"lat": sum(p["lat"] for p in points) / len(points), "lon": sum(p["lon"] for p in points) / len(points)}
                places.append({"type": "way", "id": way.id, "center": center, "tags": tags})
        for rel in park_rels:
            parts = [park_parts[w] for w in rel["ways"] if w in park_parts]
            n = sum(part[2] for part in parts)
            if n:
                centre = {"lat": sum(part[0] for part in parts) / n, "lon": sum(part[1] for part in parts) / n}
                places.append({"type": "relation", "id": rel["id"], "center": centre, "tags": rel["tags"]})
        graph = routing.EdgeCollector.save(edges, db.RAW_ROOT / region / routing.GRAPH_FILE, lat_arr, lon_arr)
    finally:
        if kept is None:
            os.remove(path)

    places.sort(key=lambda e: (e["type"], e["id"]))
    roads.sort(key=lambda e: e["id"])
    lines = []
    for route in routes:
        parts = [tracks[w] for w in route["ways"] if w in tracks and len(tracks[w]) >= 2]
        if parts:
            lines.append({"id": route["id"], "tags": route["tags"], "parts": parts, "stops": route["stops"]})
    lines.sort(key=lambda e: e["id"])
    station_lines = {str(ref): ids for ref, ids in stop_lines.items()}
    payload = json.dumps({"extract": url, "md5": md5, "cities": cities, "version": EXTRACT_VERSION,
                          "places": places, "roads": roads, "road_graph": graph, "metro_lines": lines, "station_lines": station_lines},
                         sort_keys=True).encode()
    subset = db.RAW_ROOT / region / "latest-subset.json"
    subset.parent.mkdir(parents=True, exist_ok=True)
    subset.write_bytes(payload)
    cache.write_text(json.dumps({"md5": md5, "boxes": boxes, "subset": str(subset), "version": EXTRACT_VERSION}))
    return payload, "json"


def metro_route(tags: dict) -> bool:
    """A metro, light rail or monorail route relation: running, under construction or proposed.
    OpenStreetMap tags future lines as construction=subway or state=proposed, not route=subway."""
    if tags.get("type") not in (None, "route"):
        return False
    if any(tags.get(key) in RAIL_ROUTES for key in ("route", "disused:route", "construction", "proposed:route", "proposed")):
        return True
    return tags.get("state") in ("proposed", "construction") and "metro" in (tags.get("network") or "").casefold()


def stage(tags: dict) -> str | None:
    """Under construction or proposed, for a planned line or station. None when it runs today."""
    if tags.get("state") == "construction" or "construction" in tags or "construction:railway" in tags \
            or tags.get("railway") == "construction" or "u/c" in (tags.get("name") or "").casefold() \
            or "under construction" in (tags.get("name") or "").casefold():
        return "Under construction"
    if tags.get("state") == "proposed" or "proposed" in tags or "proposed:railway" in tags or "proposed:route" in tags \
            or tags.get("railway") == "proposed" or "proposed" in (tags.get("name") or "").casefold():
        return "Proposed"
    return None


def target_year(tags: dict) -> str | None:
    """The opening year OpenStreetMap records for a planned line or station, when it has one."""
    for key in ("opening_date", "start_date", "opening_date:planned"):
        match = re.search(r"(20\d\d)", str(tags.get(key) or ""))
        if match:
            return match.group(1)
    return None


def _future_station(tags: dict) -> bool:
    """A metro station still being built or only proposed. These often lack station=subway."""
    future = tags.get("construction:railway") == "station" or tags.get("proposed:railway") == "station" \
        or (tags.get("railway") in ("construction", "proposed") and "station" in (tags.get("construction"), tags.get("proposed")))
    metro = tags.get("subway") == "yes" or tags.get("station") == "subway" or "metro" in (tags.get("network") or "").casefold()
    return future and metro


def station_status(tags: dict) -> str:
    """OpenStreetMap maps some future stations too. Treat those as planned, not open."""
    name = " ".join(str(tags.get(key, "")) for key in ("name", "name:en")).casefold()
    if any(key in tags for key in ("proposed", "construction", "proposed:railway", "construction:railway")) \
            or tags.get("railway") in ("proposed", "construction") or "proposed" in name or "under construction" in name:
        return "planned"
    return "open"


def category(tags: dict) -> str | None:
    amenity, shop, office = tags.get("amenity"), tags.get("shop"), tags.get("office")
    if tags.get("station") == "subway" or tags.get("subway") == "yes" or _future_station(tags):
        return "metro_station"
    if amenity in ("school", "college", "university", "kindergarten"):
        return "school"
    if amenity in ("hospital", "clinic"):
        return "hospital"
    if shop == "mall":
        return "mall"
    if tags.get("leisure") in ("park", "garden"):
        return "park"
    if amenity in ("restaurant", "cafe", "fast_food"):
        return "dining"
    if office in ("it", "company") or tags.get("building") == "office" or tags.get("landuse") == "commercial":
        return "office"
    return None


SCHOOL_LEVELS = {"0": "Pre-school", "1": "Primary", "2": "Middle school", "3": "High school"}


def details(tags: dict, kind: str) -> list[str]:
    """Short facts a buyer can use on hover, in plain words, from the place's own OSM tags.
    Only what the mapper recorded; nothing is inferred."""
    out: list[str] = []
    amenity = tags.get("amenity")
    if kind == "school":
        if amenity in ("college", "university", "kindergarten"):
            out.append({"college": "College", "university": "University", "kindergarten": "Pre-school"}[amenity])
        levels = [SCHOOL_LEVELS[v.strip()] for v in re.split(r"[;,-]", tags.get("isced:level", "")) if v.strip() in SCHOOL_LEVELS]
        if levels:
            out.append(" to ".join(dict.fromkeys([levels[0], levels[-1]])))
        if tags.get("operator:type") in ("private", "government", "public", "religious", "community"):
            out.append({"public": "Government"}.get(tags["operator:type"], tags["operator:type"].capitalize()))
        board = tags.get("school:board") or tags.get("board")
        if board:
            out.append(board.upper() if len(board) <= 5 else board)
    elif kind == "hospital":
        if amenity == "clinic":
            out.append("Clinic")
        if tags.get("emergency") == "yes":
            out.append("Emergency care")
        if (tags.get("beds") or "").isdigit():
            out.append(f"{tags['beds']} beds")
        speciality = tags.get("healthcare:speciality")
        if speciality:
            out.append(", ".join(w.replace("_", " ") for w in speciality.split(";")[:3]).capitalize())
    elif kind == "dining":
        out.append({"cafe": "Cafe", "fast_food": "Quick bites"}.get(amenity, "Restaurant"))
        cuisine = tags.get("cuisine")
        if cuisine:
            out.append(", ".join(w.replace("_", " ").strip().title() for w in cuisine.split(";")[:3]))
        if tags.get("diet:vegetarian") in ("only", "yes"):
            out.append("Vegetarian only" if tags["diet:vegetarian"] == "only" else "Vegetarian options")
    elif kind == "park":
        if tags.get("leisure") == "garden":
            out.append("Garden")
        if tags.get("access") in ("private", "no"):
            out.append("Private")
    if kind in ("mall", "office", "hospital", "school") and tags.get("operator") and tags.get("operator") != tags.get("name"):
        out.append(tags["operator"])
    if tags.get("opening_hours"):
        out.append("Open 24 hours" if tags["opening_hours"] == "24/7" else f"Hours {tags['opening_hours']}")
    if tags.get("wheelchair") == "yes":
        out.append("Wheelchair access")
    site = tags.get("website") or tags.get("contact:website")
    if site:
        out.append(re.sub(r"^https?://(www\.)?", "", site).split("/")[0])
    return [d[:60] for d in out if d][:5]


def line_status(tags: dict) -> str:
    if tags.get("state") in ("proposed", "construction") or "construction" in tags or "proposed" in tags \
            or tags.get("disused:route") or "under construction" in (tags.get("name") or "").casefold():
        return "planned"
    return "open"


def line_colour(tags: dict) -> str | None:
    colour = (tags.get("colour") or "").strip()
    if re.fullmatch(r"#[0-9A-Fa-f]{6}|#[0-9A-Fa-f]{3}", colour):
        return colour.lower()
    named = {"purple": "#7b2d8e", "green": "#20a04b", "yellow": "#f2c400", "pink": "#e8559a", "blue": "#1f6fd1",
             "red": "#e03c31", "orange": "#f18a00", "aqua": "#18b2c6", "magenta": "#c2185b", "grey": "#8a8f94",
             "gray": "#8a8f94", "violet": "#7b2d8e", "brown": "#8d5a3b"}
    return named.get(colour.casefold())


def _parse(payload: bytes, _params: dict) -> list[dict]:
    data = json.loads(payload)
    records = []
    lines_by_id = {line["id"]: line for line in data.get("metro_lines", [])}
    station_lines = data.get("station_lines", {})
    for line in data.get("metro_lines", []):
        records.append({"kind": "line", "id": f"osm-relation-{line['id']}", "tags": line["tags"],
                        "category": "metro_line", "parts": line["parts"]})
    for element in data["places"]:
        point = element.get("center") or {"lat": element.get("lat"), "lon": element.get("lon")}
        tags = element.get("tags") or {}
        member_of = [lines_by_id[i] for i in station_lines.get(str(element["id"]), []) if i in lines_by_id] \
            if element["type"] == "node" else []
        records.append({"kind": "place", "id": f"osm-{element['type']}-{element['id']}", "tags": tags,
                        "category": category(tags), "lat": point.get("lat"), "lon": point.get("lon"),
                        "lines": [{"id": f"osm-relation-{m['id']}", "name": _line_name(m["tags"]),
                                   "colour": line_colour(m["tags"])} for m in member_of]})
    for element in data["roads"]:
        tags = element.get("tags") or {}
        records.append({"kind": "road", "id": f"osm-way-{element['id']}", "tags": tags,
                        "category": tags.get("highway"),
                        "line": [[p["lon"], p["lat"]] for p in element.get("geometry") or []]})
    return records


def _line_name(tags: dict) -> str:
    """'Purple Line (Whitefield (Kadugodi) → Challaghatta)' becomes 'Purple Line'. Each
    direction is its own route in OpenStreetMap; the map only needs the line."""
    name = tags.get("name:en") or tags.get("name") or tags.get("ref") or "Metro line"
    return re.split(r"\s*[(:]", name, maxsplit=1)[0].strip() or name


def _check(record: dict) -> str | None:
    if record["kind"] == "line":
        return None if record["parts"] else "without track"
    if not record["category"]:
        return "outside our categories"
    if record["kind"] == "place" and (record["lat"] is None or record["lon"] is None):
        return "without a location"
    if record["kind"] == "road" and len(record["line"]) < 2:
        return "with too few points"
    return None


def _to_schema(records: list[dict], _params: dict) -> Output:
    out = Output()
    for record in records:
        tags, rid = record["tags"], record["id"]
        name = tags.get("name:en") or tags.get("name")
        if record["kind"] == "line":
            merged = linemerge(MultiLineString(record["parts"]))
            merged = merged.simplify(0.00008)
            lines = list(merged.geoms) if merged.geom_type == "MultiLineString" else [merged]
            coords = [[[round(x, 5), round(y, 5)] for x, y in ln.coords] for ln in lines if len(ln.coords) >= 2]
            if not coords:
                continue
            mid = lines[0].interpolate(0.5, normalized=True)
            status, colour = line_status(tags), line_colour(tags)
            attrs = {"ref": tags.get("ref"), "colour": colour, "status": status, "network": tags.get("network"),
                     "operator": tags.get("operator"),
                     "mode": tags.get("route") or tags.get("construction") or tags.get("disused:route") or tags.get("proposed:route")}
            if status == "planned":
                attrs.update({"stage": stage(tags) or "Planned", "target_year": target_year(tags)})
            geometry = {"type": "MultiLineString", "coordinates": coords}
            out.entities.append(Entity("metro_line", rid, _line_name(tags), mid.y, mid.x, geometry, attrs))
            out.facts += [Fact("metro_line", rid, "name", _line_name(tags), "measured"),
                          Fact("metro_line", rid, "status", attrs.get("stage") or "Open", "measured"),
                          Fact("metro_line", rid, "geometry", f"{sum(len(c) for c in coords)} points", "measured")]
            if colour:
                out.facts.append(Fact("metro_line", rid, "colour", colour, "measured"))
            if attrs.get("target_year"):
                out.facts.append(Fact("metro_line", rid, "target_year", attrs["target_year"], "measured"))
            continue
        if record["kind"] == "road":
            line = LineString(record["line"]).simplify(0.0002)
            mid = line.interpolate(0.5, normalized=True)
            geometry = {"type": "LineString", "coordinates": [[round(x, 5), round(y, 5)] for x, y in line.coords]}
            out.entities.append(Entity("road", rid, name, mid.y, mid.x, geometry, {"class": record["category"]}))
            out.facts += [Fact("road", rid, "name", name, "measured"),
                          Fact("road", rid, "road_class", record["category"], "measured"),
                          Fact("road", rid, "geometry", f"{len(geometry['coordinates'])} points", "measured")]
            continue
        location = {"lat": round(record["lat"], 6), "lon": round(record["lon"], 6)}
        if record["category"] == "metro_station":
            member = record.get("lines") or []
            line_name = ", ".join(sorted({m["name"] for m in member})) if member else \
                (tags.get("line") or tags.get("colour") or tags.get("network"))
            status = station_status(tags)
            if status == "planned" and name:
                name = re.sub(r"\s*\((u/c|proposed|under construction)\)\s*$", "", name, flags=re.I).strip() or name
            extra_attrs = {"stage": stage(tags) or "Planned", "target_year": target_year(tags)} if status == "planned" else {}
            out.entities.append(Entity("metro_station", rid, name, record["lat"], record["lon"],
                                       attrs={"line": line_name, "status": status,
                                              "lines": [m["id"] for m in member],
                                              "colour": next((m["colour"] for m in member if m["colour"]), line_colour(tags)),
                                              **extra_attrs}))
            out.facts += [Fact("metro_station", rid, "name", name, "measured"),
                          Fact("metro_station", rid, "line", line_name, "measured"),
                          Fact("metro_station", rid, "status", status, "measured"),
                          Fact("metro_station", rid, "location", location, "measured")]
            continue
        extra = details(tags, record["category"])
        out.entities.append(Entity("poi", rid, name, record["lat"], record["lon"],
                                   attrs={"category": record["category"], **({"details": extra} if extra else {})}))
        out.facts += [Fact("poi", rid, "name", name, "measured"),
                      Fact("poi", rid, "category", record["category"], "measured"),
                      Fact("poi", rid, "location", location, "measured")]
        if extra:
            out.facts.append(Fact("poi", rid, "details", extra, "measured"))
    return out


MAPS = [
    Mapping("tags.name:en or tags.name", "poi.name", "English name when present"),
    Mapping("tags.amenity, shop, office, landuse", "poi.category", "Sorted into school, hospital, mall, dining, office, park"),
    Mapping("tags.cuisine, opening_hours, isced:level, emergency, beds, operator, website", "poi.details",
            "Up to five short facts in plain words, only what the mapper recorded"),
    Mapping("node position, way centre or park multipolygon centre", "poi.location", "Rounded to 6 decimals"),
    Mapping("tags.name", "metro_station.name", "English name when present"),
    Mapping("tags.line, colour, network", "metro_station.line", "First present"),
    Mapping("station=subway with proposed or construction tags", "metro_station.status",
            "Open, or planned when tagged or named as proposed or under construction"),
    Mapping("node position", "metro_station.location", "Rounded to 6 decimals"),
    Mapping("tags.name", "road.name", "As given"),
    Mapping("tags.highway", "road.road_class", "Motorway, trunk or primary"),
    Mapping("way geometry", "road.geometry", "Simplified to about 20 m"),
    Mapping("route=subway, light_rail or monorail relation", "metro_line.name", "English name when present"),
    Mapping("relation tags.colour", "metro_line.colour", "Hex colour, or a colour name turned into hex"),
    Mapping("relation state, construction or proposed tags", "metro_line.status", "Open, under construction or proposed"),
    Mapping("opening_date or start_date", "metro_line.target_year", "Year, when OpenStreetMap records one"),
    Mapping("member ways", "metro_line.geometry", "Joined and simplified to about 9 m"),
    Mapping("relation stop members", "metro_station.line", "Lines the station is a stop on"),
]

def _region_source(region: str) -> Source:
    path_part, label, cities = REGIONS[region]
    return Source(
        id=region, name=f"OpenStreetMap: {label}", owner="OpenStreetMap contributors",
        url=GEOFABRIK_ROOT + path_part, licence="ODbL 1.0: attribution on the map, share-alike on the data",
        access="Geofabrik daily extract, cut to the catalogue's cities", levels="Locality, project",
        cycle_hours=24 * 7, status="active",
        notes=f"Cities: {', '.join(cities)}. Schools, hospitals, malls, dining, offices, parks, metro stations and "
              "motorway, trunk and primary roads. Areas mapped as relations are not included yet.",
        maps=MAPS, fetch=lambda params: _fetch_extract(region, params), parse=_parse, check=_check,
        to_schema=_to_schema)


OSM_REGIONS = [_region_source(region) for region in REGIONS]

OSM_NEARBY = Source(
    id="osm_nearby", name="OpenStreetMap: around one project", owner="OpenStreetMap contributors",
    url="https://overpass-api.de", licence="ODbL 1.0: attribution on the map, share-alike on the data",
    access="Overpass API, on demand", levels="Project", cycle_hours=None, status="active",
    notes="Runs only when a project outside the loaded cities is opened. Covers 4 km around it.",
    maps=MAPS, fetch=_fetch, parse=_parse, check=_check, to_schema=_to_schema, partial=True)
