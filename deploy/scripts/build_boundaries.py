"""Build the simplified India boundary files the map uses, from DataMeet's open data.

Source: DataMeet India community, https://github.com/datameet/maps, CC BY 4.0.
  States/Admin2.*                    36 states and union territories
  Districts/Census_2011/2011_Dist.*  641 districts (Census 2011 lines)
  Country/india-soi.geojson          India outline as Survey of India draws it

Census 2011 predates Telangana, so its district rows still say "Andhra Pradesh". This
script assigns every district to the state whose shape contains it instead of trusting
that label.

    python deploy/scripts/build_boundaries.py <folder with the downloaded files>

Writes assets/geo/india.geojson, states.geojson and districts.geojson.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import shapefile
from shapely.geometry import mapping, shape
from shapely.strtree import STRtree

OUT = Path(__file__).resolve().parents[2] / "assets" / "geo"
# Degrees. About 1.1 km per 0.01 at the equator. Enough detail for drill-down, small files.
TOLERANCE = {"india": 0.02, "states": 0.01, "districts": 0.004}
ATTRIBUTION = "Boundaries: DataMeet India community (CC BY 4.0)"


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


def clean(geometry, tolerance: float):
    geometry = geometry if geometry.is_valid else geometry.buffer(0)
    simple = geometry.simplify(tolerance, preserve_topology=True)
    return simple if not simple.is_empty else geometry


def rounded(geometry) -> dict:
    """GeoJSON geometry with coordinates rounded to 4 decimals (about 11 m)."""
    def walk(value):
        if isinstance(value, (list, tuple)):
            if value and isinstance(value[0], (int, float)):
                return [round(float(value[0]), 4), round(float(value[1]), 4)]
            return [walk(item) for item in value]
        return value
    geo = mapping(geometry)
    return {"type": geo["type"], "coordinates": walk(geo["coordinates"])}


def write(name: str, features: list[dict]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    collection = {"type": "FeatureCollection", "attribution": ATTRIBUTION, "features": features}
    path = OUT / f"{name}.geojson"
    path.write_text(json.dumps(collection, separators=(",", ":")), encoding="utf-8")
    print(f"{path.name}: {len(features)} shapes, {path.stat().st_size / 1024:.0f} KB")


def main() -> None:
    source = Path(sys.argv[1])

    country = json.loads((source / "india-soi.geojson").read_text(encoding="utf-8"))
    india = shape(country["features"][0]["geometry"]) if "features" in country else shape(country)
    for feature in country.get("features", [])[1:]:
        india = india.union(shape(feature["geometry"]))
    write("india", [{"type": "Feature", "properties": {"id": "india", "name": "India", "level": "country"},
                     "geometry": rounded(clean(india, TOLERANCE["india"]))}])

    states = []
    for item in shapefile.Reader(str(source / "Admin2")).iterShapeRecords():
        name = str(item.record.as_dict()["ST_NM"]).strip()
        states.append({"name": name, "id": f"state-{slug(name)}", "geometry": shape(item.shape.__geo_interface__)})
    write("states", [{"type": "Feature", "properties": {"id": s["id"], "name": s["name"], "level": "state"},
                      "geometry": rounded(clean(s["geometry"], TOLERANCE["states"]))} for s in states])

    tree = STRtree([s["geometry"] for s in states])
    districts, unplaced = [], []
    for item in shapefile.Reader(str(source / "2011_Dist")).iterShapeRecords():
        record = item.record.as_dict()
        geometry = shape(item.shape.__geo_interface__)
        geometry = geometry if geometry.is_valid else geometry.buffer(0)
        point = geometry.representative_point()
        hits = [states[i] for i in tree.query(point, predicate="within")]
        hits = hits or [states[i] for i in tree.query(geometry, predicate="intersects")]
        hits = hits or [states[int(tree.nearest(point))]]
        if not hits:
            unplaced.append(record["DISTRICT"])
            continue
        state = hits[0]
        name = str(record["DISTRICT"]).strip()
        districts.append({"type": "Feature", "properties": {
            "id": f"district-{slug(state['name'])}-{slug(name)}-{record['censuscode']}", "name": name,
            "level": "district", "state_id": state["id"], "census_code": record["censuscode"]},
            "geometry": rounded(clean(geometry, TOLERANCE["districts"]))})
    write("districts", districts)
    if unplaced:
        print("Not inside any state shape:", ", ".join(unplaced))


if __name__ == "__main__":
    main()
