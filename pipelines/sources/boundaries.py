"""India, state and district boundaries from DataMeet (CC BY 4.0).

Uses the same place ids as the app's map (`india`, `state-<name>`, `district-<state>-<name>-<code>`),
so the map and the marts join without a lookup table. Census 2011 predates Telangana, so each
district is placed in the state whose shape contains it rather than by its label.
"""
from __future__ import annotations

import io
import json
import re
import zipfile

import requests
import shapefile
from shapely.geometry import mapping, shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

from ..runner import Entity, Fact, Mapping, Output, Source

BASE = "https://raw.githubusercontent.com/datameet/maps/master/"
FILES = [f"States/Admin2.{ext}" for ext in ("shp", "shx", "dbf", "prj")] + \
        [f"Districts/Census_2011/2011_Dist.{ext}" for ext in ("shp", "shx", "dbf", "prj")]
TOLERANCE = {"country": 0.02, "state": 0.01, "district": 0.004}
HEADERS = {"User-Agent": "propclue-data-pipeline/0.1"}


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")


def _fetch(_params: dict) -> tuple[bytes, str]:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in FILES:
            response = requests.get(BASE + name, headers=HEADERS, timeout=120)
            response.raise_for_status()
            # A fixed timestamp keeps the zip's checksum stable when the files are unchanged.
            archive.writestr(zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0)), response.content)
    return buffer.getvalue(), "zip"


def _rounded(geometry, tolerance: float) -> dict:
    geometry = geometry if geometry.is_valid else geometry.buffer(0)
    simple = geometry.simplify(tolerance, preserve_topology=True)
    geometry = simple if not simple.is_empty else geometry

    def walk(value):
        if isinstance(value, (list, tuple)):
            if value and isinstance(value[0], (int, float)):
                return [round(float(value[0]), 4), round(float(value[1]), 4)]
            return [walk(item) for item in value]
        return value
    geo = mapping(geometry)
    return {"type": geo["type"], "coordinates": walk(geo["coordinates"])}


def _reader(archive: zipfile.ZipFile, stem: str) -> shapefile.Reader:
    return shapefile.Reader(shp=io.BytesIO(archive.read(f"{stem}.shp")), shx=io.BytesIO(archive.read(f"{stem}.shx")),
                            dbf=io.BytesIO(archive.read(f"{stem}.dbf")))


def _parse(payload: bytes, _params: dict) -> list[dict]:
    archive = zipfile.ZipFile(io.BytesIO(payload))
    records = []
    for item in _reader(archive, "States/Admin2").iterShapeRecords():
        records.append({"level": "state", "name": str(item.record.as_dict()["ST_NM"]).strip(),
                        "geometry": shape(item.shape.__geo_interface__)})
    for item in _reader(archive, "Districts/Census_2011/2011_Dist").iterShapeRecords():
        record = item.record.as_dict()
        records.append({"level": "district", "name": str(record["DISTRICT"]).strip(),
                        "census_code": str(record.get("censuscode") or ""),
                        "geometry": shape(item.shape.__geo_interface__)})
    return records


def _check(record: dict) -> str | None:
    if not record["name"]:
        return "without a name"
    if record["geometry"].is_empty:
        return "with an empty shape"
    return None


def _to_schema(records: list[dict], _params: dict) -> Output:
    out = Output()
    states = [r for r in records if r["level"] == "state"]
    for state in states:
        state["geometry"] = state["geometry"] if state["geometry"].is_valid else state["geometry"].buffer(0)
    country = unary_union([s["geometry"] for s in states])
    point = country.representative_point()
    out.entities.append(Entity("place", "india", "India", point.y, point.x, _rounded(country, TOLERANCE["country"]),
                               {"level": "country"}))
    out.facts += [Fact("place", "india", "name", "India", "measured"), Fact("place", "india", "level", "country", "measured"),
                  Fact("place", "india", "parent", "none", "measured"),
                  Fact("place", "india", "boundary", "DataMeet, union of state shapes", "derived")]
    for state in states:
        sid = f"state-{slug(state['name'])}"
        point = state["geometry"].representative_point()
        out.entities.append(Entity("place", sid, state["name"], point.y, point.x,
                                   _rounded(state["geometry"], TOLERANCE["state"]), {"level": "state", "parent": "india"}))
        out.facts += [Fact("place", sid, "name", state["name"], "measured"), Fact("place", sid, "level", "state", "measured"),
                      Fact("place", sid, "parent", "india", "measured"),
                      Fact("place", sid, "boundary", "DataMeet States/Admin2", "measured")]
    tree = STRtree([s["geometry"] for s in states])
    for district in (r for r in records if r["level"] == "district"):
        geometry = district["geometry"] if district["geometry"].is_valid else district["geometry"].buffer(0)
        point = geometry.representative_point()
        hits = [states[i] for i in tree.query(point, predicate="within")]
        hits = hits or [states[i] for i in tree.query(geometry, predicate="intersects")]
        hits = hits or [states[int(tree.nearest(point))]]
        state = hits[0]
        sid = f"state-{slug(state['name'])}"
        did = f"district-{slug(state['name'])}-{slug(district['name'])}-{district['census_code']}"
        out.entities.append(Entity("place", did, district["name"], point.y, point.x,
                                   _rounded(geometry, TOLERANCE["district"]), {"level": "district", "parent": sid}))
        out.facts += [Fact("place", did, "name", district["name"], "measured"),
                      Fact("place", did, "level", "district", "measured"), Fact("place", did, "parent", sid, "derived"),
                      Fact("place", did, "census_code", district["census_code"], "measured"),
                      Fact("place", did, "boundary", "DataMeet Census 2011 districts", "measured")]
    return out


BOUNDARIES = Source(
    id="datameet_boundaries", name="DataMeet India boundaries", owner="DataMeet India community",
    url="https://github.com/datameet/maps", licence="CC BY 4.0, attribution on the map",
    access="Public files on GitHub", levels="Country, state, district", cycle_hours=24 * 30, status="active",
    notes="36 states and union territories, 641 Census 2011 districts. Districts are placed by shape, not label.",
    maps=[Mapping("Admin2.ST_NM", "place.name", "State name, trimmed"),
          Mapping("2011_Dist.DISTRICT", "place.name", "District name, trimmed"),
          Mapping("2011_Dist.censuscode", "place.census_code", "As given"),
          Mapping("shape file level", "place.level", "Country, state or district"),
          Mapping("containing state shape", "place.parent", "District placed by point in polygon"),
          Mapping("shapes", "place.boundary", "Simplified to about 1 km and rounded to 11 m")],
    fetch=_fetch, parse=_parse, check=_check, to_schema=_to_schema)
