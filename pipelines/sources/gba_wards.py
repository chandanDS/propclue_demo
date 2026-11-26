"""Bengaluru's 369 wards and five city corporations, from the Greater Bengaluru Authority.

The ward map was notified on 19 November 2025 and its names updated on 1 December 2025. GBA
publishes it; OpenCity hosts the KML (data.opencity.in, dataset gba-wards-delimitation-2025).
OpenCity blocks scripted downloads, so a person downloads the file and puts it where
WARDS_FILE points. The pipeline then reads it like any other source and keeps a raw copy.

Wards become places under the Bangalore Urban district: district, then corporation, then ward.
Entities inside a ward are placed in the ward, so counts and prices roll up through every level.
"""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from collections import defaultdict

from shapely.geometry import MultiPolygon, Polygon, mapping
from shapely.ops import unary_union

from ..db import RAW_ROOT
from ..runner import Entity, Fact, Mapping, Output, Source

WARDS_FILE = os.environ.get("PROPCLUE_GBA_WARDS_FILE",
                            str(RAW_ROOT.parent / "inbox" / "gba-369-wards-december-2025.kml"))
# Census 2011 calls the district "Bangalore"; GBA sits inside it.
DISTRICT = "district-karnataka-bangalore-572"
KML = {"k": "http://www.opengis.net/kml/2.2"}


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")


def _fetch(_params: dict) -> tuple[bytes, str]:
    if not os.path.exists(WARDS_FILE):
        raise FileNotFoundError(f"Put the GBA ward map (KML) at {WARDS_FILE}. Download it from "
                                "data.opencity.in/dataset/gba-wards-delimitation-2025.")
    with open(WARDS_FILE, "rb") as handle:
        return handle.read(), "kml"


def _ring(text: str) -> list[tuple[float, float]]:
    points = []
    for item in text.split():
        parts = item.split(",")
        if len(parts) >= 2:
            points.append((float(parts[0]), float(parts[1])))
    return points


def _parse(payload: bytes, _params: dict) -> list[dict]:
    root = ET.fromstring(payload)
    records = []
    for placemark in root.iterfind(".//k:Placemark", KML):
        data = {d.get("name"): (d.text or "").strip() for d in placemark.iterfind(".//k:SimpleData", KML)}
        polygons = []
        for poly in placemark.iterfind(".//k:Polygon", KML):
            outer = poly.find("k:outerBoundaryIs/k:LinearRing/k:coordinates", KML)
            inner = [_ring(c.text or "") for c in poly.iterfind("k:innerBoundaryIs/k:LinearRing/k:coordinates", KML)]
            if outer is not None:
                polygons.append(Polygon(_ring(outer.text or ""), [r for r in inner if len(r) >= 4]))
        geometry = MultiPolygon(polygons) if len(polygons) > 1 else (polygons[0] if polygons else None)
        if geometry is not None and not geometry.is_valid:
            geometry = geometry.buffer(0)
        records.append({**data, "geometry": geometry})
    return records


def _check(record: dict) -> str | None:
    if not record.get("ward_id") or not record.get("ward_name"):
        return "without a ward number or name"
    if record["geometry"] is None or record["geometry"].is_empty:
        return "with an empty shape"
    if not record.get("Corporation"):
        return "without a corporation"
    return None


def _rounded(geometry, tolerance: float) -> dict:
    simple = geometry.simplify(tolerance, preserve_topology=True)
    geometry = simple if not simple.is_empty else geometry

    def walk(value):
        if isinstance(value, (list, tuple)):
            if value and isinstance(value[0], (int, float)):
                return [round(float(value[0]), 5), round(float(value[1]), 5)]
            return [walk(item) for item in value]
        return value
    geo = mapping(geometry)
    return {"type": geo["type"], "coordinates": walk(geo["coordinates"])}


def _number(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def corporation_id(name: str) -> str:
    return f"gba-corporation-{slug(name)}"


def _to_schema(records: list[dict], _params: dict) -> Output:
    out = Output()
    by_corporation: dict[str, list] = defaultdict(list)
    population: dict[str, float] = defaultdict(float)
    for r in records:
        corp = r["Corporation"].strip()
        cid = corporation_id(corp)
        wid = f"gba-ward-{slug(corp)}-{int(float(r['ward_id']))}"  # numbers restart in each corporation
        name = r["ward_name"].strip()
        point = r["geometry"].representative_point()
        attrs = {"level": "ward", "parent": cid, "ward_number": str(int(float(r["ward_id"]))),
                 "corporation": corp, "zone": r.get("zone_name", "").strip() or None,
                 "assembly": r.get("Assembly", "").strip() or None}
        out.entities.append(Entity("place", wid, name, point.y, point.x, _rounded(r["geometry"], 0.00004), attrs))
        out.facts += [Fact("place", wid, "name", name, "measured"), Fact("place", wid, "level", "ward", "measured"),
                      Fact("place", wid, "parent", cid, "measured"),
                      Fact("place", wid, "ward_number", attrs["ward_number"], "measured"),
                      Fact("place", wid, "boundary", "GBA ward map, December 2025", "measured")]
        if attrs["zone"]:
            out.facts.append(Fact("place", wid, "zone", attrs["zone"], "measured"))
        if attrs["assembly"]:
            out.facts.append(Fact("place", wid, "assembly_constituency", attrs["assembly"], "measured"))
        people = _number(r.get("TOT_P", ""))
        if people:
            out.facts.append(Fact("place", wid, "population", int(people), "measured", "persons"))
            population[cid] += people
        by_corporation[corp].append(r["geometry"])

    for corp, shapes in by_corporation.items():
        cid = corporation_id(corp)
        union = unary_union(shapes)
        point = union.representative_point()
        name = f"Bengaluru {corp} City Corporation"
        out.entities.append(Entity("place", cid, name, point.y, point.x, _rounded(union, 0.0002),
                                   {"level": "corporation", "parent": DISTRICT, "wards": len(shapes)}))
        out.facts += [Fact("place", cid, "name", name, "measured"), Fact("place", cid, "level", "corporation", "measured"),
                      Fact("place", cid, "parent", DISTRICT, "measured"),
                      Fact("place", cid, "boundary", "Union of its GBA wards", "derived")]
        if population[cid]:
            out.facts.append(Fact("place", cid, "population", int(population[cid]), "derived", "persons"))
    return out


GBA_WARDS = Source(
    id="gba_wards", name="GBA wards and corporations", owner="Greater Bengaluru Authority, hosted by OpenCity",
    url="https://data.opencity.in/dataset/gba-wards-delimitation-2025",
    licence="Published by GBA. No licence stated on OpenCity; credit GBA and OpenCity",
    access="KML downloaded by a person (the site blocks scripts), then read from the inbox",
    levels="Corporation, ward", cycle_hours=24 * 7, status="active",
    notes="369 wards in 5 corporations, notified 19 Nov 2025, names updated 1 Dec 2025. "
          "Ward population is as given in the ward map.",
    maps=[Mapping("ward_name", "place.name", "Trimmed"), Mapping("ward_id", "place.ward_number", "As given"),
          Mapping("Corporation", "place.parent", "Ward placed in its city corporation"),
          Mapping("zone_name", "place.zone", "As given"), Mapping("Assembly", "place.assembly_constituency", "As given"),
          Mapping("TOT_P", "place.population", "Persons, as given in the ward map"),
          Mapping("Polygon", "place.boundary", "Simplified to about 4 m and rounded to 1 m")],
    fetch=_fetch, parse=_parse, check=_check, to_schema=_to_schema)
