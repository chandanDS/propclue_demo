"""The map's work-area model: India, then state, district, area and project.

One place is always the active work area. Its children are the shapes you can hover and
click: states inside India, districts inside a state, area cells inside a district, and
project pins inside an area. The side panel shows the active area's averages, or the
hovered child, using a template that depends on the level.

Area cells are approximate. No official locality boundaries exist (plan decision D03), so
each district is divided by nearest area centre (a Voronoi diagram) and clipped to the
district border. Every point in the district belongs to exactly one area.

Nothing here imports Streamlit, so it can be tested on its own.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean
from typing import Any

from shapely.ops import voronoi_diagram
from shapely.geometry import MultiPoint, Point, mapping, shape
from shapely.strtree import STRtree

GEO_DIR = Path(__file__).resolve().parent / "assets" / "geo"
LEVELS = ["country", "state", "district", "area", "project"]
LEVEL_LABELS = {"country": "Country", "state": "State", "district": "District", "area": "Area", "project": "Project"}
CHILD_LABELS = {"country": "state", "state": "district", "district": "area", "area": "project"}
ATTRIBUTION = 'Boundaries <a href="https://github.com/datameet/maps" target="_blank" rel="noopener">DataMeet</a> (CC BY 4.0)'


@dataclass
class Boundaries:
    india: Any
    states: dict[str, dict]       # id -> {name, geometry}
    districts: dict[str, dict]    # id -> {name, state_id, geometry}
    district_tree: STRtree = field(repr=False, default=None)
    district_ids: list[str] = field(repr=False, default_factory=list)


def load_boundaries(geo_dir: Path = GEO_DIR) -> Boundaries:
    def features(name: str) -> list[dict]:
        return json.loads((geo_dir / f"{name}.geojson").read_text(encoding="utf-8"))["features"]
    india = shape(features("india")[0]["geometry"])
    states = {f["properties"]["id"]: {"name": f["properties"]["name"], "geometry": shape(f["geometry"])}
              for f in features("states")}
    districts = {f["properties"]["id"]: {"name": f["properties"]["name"], "state_id": f["properties"]["state_id"],
                                         "geometry": shape(f["geometry"])} for f in features("districts")}
    ids = list(districts)
    return Boundaries(india, states, districts, STRtree([districts[i]["geometry"] for i in ids]), ids)


def place_areas(boundaries: Boundaries, areas: list[dict]) -> dict[str, str]:
    """Map each area slug to the district that contains its centre. Areas outside India are left out."""
    placed = {}
    for area in areas:
        lat, lon = area.get("latitude"), area.get("longitude")
        if lat is None or lon is None:
            continue
        point = Point(float(lon), float(lat))
        hits = boundaries.district_tree.query(point, predicate="within")
        if len(hits):
            placed[area["slug"]] = boundaries.district_ids[int(hits[0])]
    return placed


def area_cells(district_geometry, areas: list[dict]) -> dict[str, Any]:
    """Divide a district into one cell per area, by nearest centre, clipped to the district."""
    if not areas:
        return {}
    if len(areas) == 1:
        return {areas[0]["slug"]: district_geometry}
    points, slugs, seen = [], [], set()
    for area in areas:
        key = (round(float(area["longitude"]), 5), round(float(area["latitude"]), 5))
        while key in seen:  # Two areas on the same point would share one cell. Nudge by about 10 m.
            key = (key[0] + 0.0001, key[1] + 0.0001)
        seen.add(key)
        points.append(Point(*key))
        slugs.append(area["slug"])
    diagram = voronoi_diagram(MultiPoint(points), envelope=district_geometry.envelope.buffer(0.5))
    cells = {}
    for cell in diagram.geoms:
        for index, point in enumerate(points):
            if slugs[index] not in cells and cell.contains(point):
                clipped = cell.intersection(district_geometry)
                if not clipped.is_empty:
                    cells[slugs[index]] = clipped
                break
    return cells


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number  # NaN check


def _average(values: list[Any]) -> float | None:
    numbers = [n for n in (_number(v) for v in values) if n is not None]
    return mean(numbers) if numbers else None


def aggregate(areas: list[dict]) -> dict[str, Any]:
    """Averages over a set of areas. Each area dict carries its figures and listing count."""
    return {
        "areas": len(areas),
        "areas_with_data": sum(1 for a in areas if _number(a.get("overall")) is not None),
        "projects": sum(int(a.get("projects") or 0) for a in areas),
        "overall": _average([a.get("overall") for a in areas]),
        "lifestyle": _average([a.get("lifestyle") for a in areas]),
        "connectivity": _average([a.get("connectivity") for a in areas]),
        "price_psf": _average([a.get("price_psf") for a in areas]),
        "trend_6m": _average([a.get("trend_6m") for a in areas]),
        "rental_yield": _average([a.get("rental_yield") for a in areas]),
        "safety": _average([a.get("safety") for a in areas]),
        "growth_3yr": _average([a.get("growth_3yr") for a in areas]),
    }


# ---------- Panel templates ----------
# A row is (title, value). None means "Not available". The string DOES_NOT_APPLY greys the row.
DOES_NOT_APPLY = "__does_not_apply__"


def _score(value):
    number = _number(value)
    return f"{number:.1f} / 10" if number is not None else None


def _money(value, suffix=""):
    number = _number(value)
    return f"₹{number:,.0f}{suffix}" if number is not None else None


def _pct(value, signed=False):
    number = _number(value)
    if number is None:
        return None
    return f"{number:+.1f}%" if signed else f"{number:.1f}%"


def _count(value):
    number = _number(value)
    return f"{number:,.0f}" if number is not None else None


def region_template(stats: dict[str, Any], child_label: str) -> list[tuple[str, list[tuple[str, Any]]]]:
    """Country, state and district: averages of the areas inside."""
    covered = f"{stats['areas_with_data']} of {stats['areas']}" if stats["areas"] else None
    return [
        (f"Averages across {child_label}s with PropClue data", [
            ("PropClue areas covered", covered),
            ("Overall score", _score(stats["overall"])),
            ("Apartment price", _money(stats["price_psf"], " / sq ft")),
            ("Price change, 6 months", _pct(stats["trend_6m"], signed=True)),
            ("Rental yield", _pct(stats["rental_yield"])),
            ("Safety", _score(stats["safety"])),
            ("Expected growth, 3 years", _pct(stats["growth_3yr"])),
            ("Projects listed on PropClue", _count(stats["projects"])),
        ]),
        ("Official records", [
            ("Population", None),
            ("Guidance value range", None),
            ("RERA-registered projects", None),
        ]),
        ("PropClue signals", [
            ("Expected return", None),
            ("Risk level", None),
        ]),
    ]


def area_template(area: dict[str, Any]) -> list[tuple[str, list[tuple[str, Any]]]]:
    metro = area.get("metro_station")
    metro_km = _number(area.get("metro_km"))
    metro_text = f"{metro} · {metro_km:.1f} km" if metro and metro_km is not None else (metro or None)
    flood = area.get("flood_risk")
    return [
        ("Scores", [
            ("Overall", _score(area.get("overall"))),
            ("Lifestyle", _score(area.get("lifestyle"))),
            ("Connectivity", _score(area.get("connectivity"))),
            ("Safety", _score(area.get("safety"))),
        ]),
        ("Market", [
            ("Apartment price", _money(area.get("price_psf"), " / sq ft")),
            ("Price change, 6 months", _pct(area.get("trend_6m"), signed=True)),
            ("Rental yield", _pct(area.get("rental_yield"))),
            ("2 BHK rent", _money(area.get("rent_2bhk"), " / month")),
            ("Projects listed on PropClue", _count(area.get("projects"))),
            ("Guidance value range", None),
        ]),
        ("Living here", [
            ("Nearest metro", metro_text),
            ("Flood risk", str(flood).capitalize() if flood else None),
            ("Schools nearby", None),
            ("Hospitals nearby", None),
        ]),
        ("PropClue signals", [
            ("Expected growth, 3 years", _pct(area.get("growth_3yr"))),
            ("Investment grade", area.get("grade") or None),
            ("Expected return", None),
            ("Risk level", None),
        ]),
    ]


def project_template(project: dict[str, Any]) -> list[tuple[str, list[tuple[str, Any]]]]:
    return [
        ("Project", [
            ("Builder", project.get("builder") or None),
            ("Property type", project.get("type") or None),
            ("Construction", project.get("status") or None),
            ("Price range", project.get("price") or None),
            ("Units", _count(project.get("units"))),
            ("RERA registration", project.get("rera") or None),
            ("Possession", project.get("possession") or None),
        ]),
        ("Parcel", [
            ("Survey number", None),
            ("Land category", None),
            ("Distance to nearest lake", None),
        ]),
        ("Title and ownership", [
            ("Owner on RTC", None),
            ("Encumbrance certificate", None),
            ("e-Khata", None),
        ]),
    ]


def geojson(geometry) -> dict:
    return mapping(geometry)
