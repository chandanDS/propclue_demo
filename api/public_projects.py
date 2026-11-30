"""Map views of the same resolved listings used by Search and Compare.

The pipeline supplies geography and nearby context, never a competing set of listing details.
"""
import re
from copy import deepcopy

from fastapi import HTTPException

from . import buyer_data


def catalogue():
    try:
        return buyer_data.catalogue()
    except buyer_data.SourceUnavailable:
        raise HTTPException(503, "Project details are unavailable right now. Try again shortly.")


def listing_id(project_id):
    match = re.fullmatch(r"listing-(-?\d+)", project_id)
    return int(match[1]) if match else None


def features(base):
    items = catalogue()["items"]
    previous = {f["properties"]["id"]: f for f in base["features"]}
    result = [deepcopy(f) for f in base["features"] if listing_id(f["properties"]["id"]) is None]
    for item in items:
        if item["point"] is None:
            continue
        pid = f"listing-{item['id']}"
        props = deepcopy(previous.get(pid, {}).get("properties", {}))
        nearby = (item["nearby"] or {}).get("places", {})
        props.update(id=pid, name=item["name"], builder=item["builder"], status=item["status_label"],
            locality=item["locality"], city=item["city"], price_min=item["price_min"], price_max=item["price_max"],
            units=item["units"], unit_types=item["unit_types"], amenities=item["details"].get("amenities", []),
            approved_banks=item["details"].get("approved_banks", []), listing_source=item["listing_source"],
            approved_at=item["approved_at"], location_source=item["location_source"],
            show_price=item["show_price"], take_visits=item["take_visits"], take_enquiries=item["take_enquiries"],
            nearest={k: {"km": v.get("km"), "name": v.get("name")} for k, v in nearby.items()
                     if isinstance(v, dict) and v.get("km") is not None})
        lat, lon = item["point"]
        result.append({"type": "Feature", "id": pid, "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": props})
    return {"type": "FeatureCollection", "features": result}


def detail(project_id):
    lid = listing_id(project_id)
    item = next((i for i in catalogue()["items"] if i["id"] == lid), None)
    if item is None:
        return None
    from .geo import fields
    values = {"name": item["name"], "builder": item["builder"], "project_type": item["type_label"],
        "status": item["status_label"], "rera_number": item["rera_number"], "price_min": item["price_min"],
        "price_max": item["price_max"], "units": item["units"], "possession_date": item["possession"],
        "locality": item["locality"], "city": item["city"], "configurations": item["configurations"],
        "location": {"lat": item["point"][0], "lon": item["point"][1]} if item["point"] else None,
        "brochure": item["links"].get("brochure"), "floor_plans": item["links"].get("floor_plan")}
    values.update({field: item["details"].get(key) for field, key in (("land_area_acres", "total_land_acres"),
        ("towers", "towers"), ("floors", "floors"), ("amenities", "amenities"), ("approved_banks", "approved_banks"),
        ("price_psf", "price_per_sqft"), ("open_space", "open_space"))})
    origin = "portfolio_listings" if item["listing_source"] == "builder" else "catalogue_projects"
    method = "builder" if item["listing_source"] == "builder" else "unverified"
    facts = {k: {"value": v, "method": "sample" if k in item["sample_fields"] else method,
                 "source": origin, "as_of": item["updated_at"]} for k, v in values.items()}
    for key in ("brochure", "floor_plans"):
        facts[key].update(method="unverified", source="catalogue_projects")
    result_fields = fields("project", facts)
    if not item["show_price"]:
        result_fields = [f for f in result_fields if f["key"] not in {"price_min", "price_max", "price_psf"}]
    for key, label, value in (("description", "About the project", item["description"]),
                              ("maintenance", "Maintenance per sq ft", item["details"].get("maintenance_per_sqft"))):
        result_fields.append({"key": key, "label": label, "type": "text", "required": False, "value": value,
                              "source": origin, "method": method, "as_of": item["updated_at"]})
    chain = []
    if item["location_source"] == "existing_map":
        from .geo import _projects, place_chain
        try:
            place = next((f["properties"].get("place") for f in _projects()["features"] if f["properties"]["id"] == project_id), None)
            chain = place_chain(place) if place else []
        except Exception:
            pass
    return {"id": project_id, "name": item["name"], "lat": item["point"][0] if item["point"] else None,
        "lon": item["point"][1] if item["point"] else None, "chain": chain, "fields": result_fields, "nearby": item["nearby"],
        "listing_source": item["listing_source"], "builder_claimed": item["builder_claimed"], "approved_at": item["approved_at"],
        "unit_types": item["unit_types"], "show_price": item["show_price"],
        "take_visits": item["take_visits"], "take_enquiries": item["take_enquiries"]}
