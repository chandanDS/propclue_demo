"""Catalogue data for the buyer pages, shaped from the same sources the Streamlit app reads.

Listings, photos and area DNA come from `source_data` (the read-only PropClue Postgres). Places
nearby and map ids come from the pipeline database. Every sample or generated value keeps a
label, so the React app can say so next to it.
"""
from __future__ import annotations

import re

import difflib
import json
import math
from datetime import datetime
from typing import Any

import pandas as pd
from sqlalchemy import text

import source_data
from compare_ui import SECTIONS, compare_rows, source_label
from gallery import REPRESENTATIVE_NOTE, project_photos

from .geo import cached

DETAIL_LABELS = {
    "configurations": "Configurations", "carpet_area_sqft": "Carpet area (sq ft)", "plot_sizes_sqft": "Plot sizes (sq ft)",
    "office_sizes_sqft": "Office sizes (sq ft)", "price_per_sqft": "Price per sq ft", "towers": "Towers", "floors": "Floors",
    "total_plots": "Total plots", "total_land_acres": "Land (acres)", "open_space": "Open space", "facing": "Facing",
    "launch_date": "Launched", "maintenance_per_sqft": "Maintenance per sq ft", "parking": "Parking",
    "water_supply": "Water supply", "power_backup": "Power backup", "approved_banks": "Loans from", "amenities": "Amenities",
}
STATUS_WORDS = {"under_construction": "Under construction", "new_launch": "New launch",
                "ready_to_move": "Ready to move", "completed": "Completed"}


class SourceUnavailable(Exception):
    """The PropClue catalogue database could not be read."""


def _clean(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    try:
        if pd.isna(value) is True:
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, str):
        return value.strip() or None
    return value


def _number(value: Any) -> float | None:
    value = _clean(value)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _count(value: Any) -> int | None:
    try:
        value = float(_clean(value))
        return int(value) if math.isfinite(value) and value >= 0 else None
    except (TypeError, ValueError):
        return None


def _details(value: Any) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def _words(value: Any) -> str | None:
    value = _clean(value)
    return STATUS_WORDS.get(str(value), str(value).replace("_", " ").capitalize()) if value else None


def _list(value: Any) -> list:
    if isinstance(value, (list, tuple)):
        return list(value)
    if hasattr(value, "tolist"):
        return list(value.tolist())
    return []


# ---------- pipeline: map ids and places nearby ----------

def _pipeline() -> tuple[dict[str, tuple[float, float] | None], dict[str, dict]]:
    """Project ids in the pipeline (with their point when known) and worked-out nearby places."""
    from catalogue_snapshot import configured
    from app_config import local_setting
    if configured() and not local_setting("PROPCLUE_DATA_DATABASE_URL"):
        return {}, {}  # Offline demo: no pipeline is configured; do not probe an absent Postgres.
    try:
        from pipelines import db
        with db.engine().connect() as conn:
            points = {r.entity_id: ((r.lat, r.lon) if r.lat is not None and r.lon is not None else None)
                      for r in conn.execute(text("SELECT entity_id, lat, lon FROM core.entities WHERE entity_type = 'project'"))}
            contexts = {r.project_id: {"places": r.context, "method": r.method,
                                       "computed_at": r.computed_at.isoformat() if r.computed_at else None}
                        for r in conn.execute(text("SELECT project_id, context, method, computed_at FROM mart.project_context"))}
        return points, contexts
    except Exception:
        return {}, {}


# ---------- the catalogue ----------

CITY_LABELS = {"Bangalore": "Bengaluru"}


@cached(120)
def _source_catalogue() -> tuple:
    try:
        localities, listings = source_data.load_catalog()
    except Exception as exc:  # the read-only source is down or unreachable
        raise SourceUnavailable(type(exc).__name__) from exc
    try:
        photos = source_data.load_listing_photos()
    except Exception:
        photos = {}
    points, contexts = _pipeline()
    # The catalogue spells the city "Bangalore"; the map and the official ward data say Bengaluru.
    # Only the label changes: slugs stay "bangalore", so links and joins are unaffected.
    localities = localities.assign(city=localities["city"].replace(CITY_LABELS))
    if "city" in listings:
        listings = listings.assign(city=listings["city"].replace(CITY_LABELS))
    return localities, listings, photos, points, contexts


def _catalogue() -> dict:
    from .listing_review import catalogue_rows, public_rows
    try:
        localities, listings, photos, points, contexts = _source_catalogue()
    except SourceUnavailable:
        if not any(p["data"] and p["visible"] for p in public_rows()):
            raise
        localities = pd.DataFrame(columns=["city_slug", "city", "slug", "name"])
        listings = pd.DataFrame(columns=["id", "city_slug"])
        photos, points, contexts = {}, {}, {}
    listings = catalogue_rows(listings)

    cities = {str(r.city_slug): str(r.city) for r in localities[["city_slug", "city"]].dropna().drop_duplicates().itertuples(index=False)}
    area_rows = {str(r["slug"]): r for r in localities.to_dict("records")}
    area_names = {slug: str(r["name"]) for slug, r in area_rows.items()}

    items = []
    for row in listings.to_dict("records"):
        lid = int(row["id"])
        details = _details(row.get("demo_details"))
        sample = [str(f) for f in _list(row.get("demo_fields"))]
        city_slug = str(_clean(row.get("city_slug")) or "")
        cities.setdefault(city_slug, {"bangalore": "Bengaluru", "delhi": "Delhi NCR"}.get(city_slug, city_slug.replace("-", " ").title()))
        match = _clean(row.get("locality_match_slug"))
        locality_slug = str(_clean(row.get("locality_slug")) or "")
        area_slug, area_note = _area_for(match, locality_slug, city_slug, localities)
        pid = f"listing-{lid}"  # the pipeline's id rule, pipelines/sources/catalogue.py
        point = points.get(pid)
        if _clean(row.get("builder_location_changed")):
            point = None
        lat, lon = _clean(row.get("builder_latitude")), _clean(row.get("builder_longitude"))
        builder_point = isinstance(lat, (float, int)) and isinstance(lon, (float, int))
        if builder_point:
            point = (lat, lon)
        gallery, representative = project_photos(lid, photos.get(lid, []))
        media = _details(row.get("review_media"))
        if media.get("photos"):
            gallery = [{"thumb": u, "url": u, "label": "Project photo"} for u in media["photos"]]
            representative = False
        rera = _clean(row.get("rera_number"))
        possession = _clean(row.get("possession_date"))
        configs = [str(c) for c in _list(details.get("configurations"))]
        updated = _clean(row.get("updated_at"))
        items.append({
            "id": lid,
            "slug": _clean(row.get("slug")),
            "name": str(row["project_name"]).strip(),
            "builder": _clean(row.get("builder_name")),
            "type": _clean(row.get("project_type")),
            "type_label": _words(row.get("project_type")),
            "status": _clean(row.get("construction_status")),
            "status_label": _words(row.get("construction_status")),
            "price_min": _number(row.get("price_min")),
            "price_max": _number(row.get("price_max")),
            "show_price": bool(row.get("show_price", True)),
            "take_visits": bool(row.get("take_visits", True)),
            "take_enquiries": bool(row.get("take_enquiries", True)),
            "units": _count(row.get("units")),
            "possession": possession,
            "ready": possession == "Delivered" or _clean(row.get("construction_status")) in ("ready_to_move", "completed"),
            "rera_number": rera,
            "rera_registered": bool(rera) and "rera_number" not in sample,
            "address": _clean(row.get("address")),
            "city_slug": city_slug,
            "city": cities.get(city_slug, city_slug.replace("-", " ").title()),
            "locality_slug": locality_slug,
            "locality": area_names.get(str(match)) if match else locality_slug.replace("-", " ").title() or None,
            "area_slug": area_slug,
            "area_note": area_note,
            "configurations": configs,
            "area_sqft": _clean(details.get("carpet_area_sqft") or details.get("plot_sizes_sqft") or details.get("office_sizes_sqft")),
            "details": details,
            "amenities": _list(details.get("amenities")),
            "banks": _list(details.get("approved_banks")),
            "sample_fields": sample,
            "has_sample": bool(sample) or (bool(details) and not _clean(row.get("review_approved_at"))),
            "approved_at": str(_clean(row.get("review_approved_at")) or "") or None,
            "documents": _details(row.get("review_documents")),
            "description": _clean(row.get("description")),
            "unit_types": _list(row.get("unit_types")),
            "listing_source": str(_clean(row.get("listing_source")) or "catalogue"),
            "builder_claimed": bool(_clean(row.get("builder_claimed"))),
            "is_top_builder": bool(row.get("is_top_builder")) if _clean(row.get("is_top_builder")) is not None else None,
            "links": {k: v for k, v in (("project", _clean(row.get("project_url"))), ("brochure", _clean(row.get("brochure_url"))),
                                         ("floor_plan", _clean(row.get("floor_plan_url"))))
                      if isinstance(v, str) and v.startswith("https://")},
            "media": media,
            "media_files": _details(row.get("review_media_files")),
            "photos": gallery,
            "representative_photos": representative,
            "updated_at": updated.isoformat() if isinstance(updated, (datetime, pd.Timestamp)) else None,
            "pipeline_id": pid if point is not None else None,
            "location_source": "builder" if builder_point else "existing_map" if point else None,
            "on_map": point is not None,
            "point": list(point) if point else None,
            "nearby": contexts.get(pid) if point is not None and point == points.get(pid) else None,
            "nearby_location_current": point is not None and point == points.get(pid),
        })
    return {"items": items, "cities": cities, "areas": area_rows, "area_names": area_names, "localities": localities,
            "listings": listings}


def _area_for(match: Any, locality_slug: str, city_slug: str, localities: pd.DataFrame) -> tuple[str | None, str | None]:
    """The PropClue area a listing belongs to. When it isn't linked, try a contained or close name
    in the same city, as the Streamlit details dialog and compare page do, and say so."""
    if match:
        return str(match), None
    wanted = locality_slug.replace("-", " ").casefold().strip()
    if not wanted:
        return None, None
    city = localities[localities["city_slug"] == city_slug]
    by_name = {str(n).casefold(): str(s) for s, n in zip(city["slug"], city["name"])}
    contained = sorted((n for n in by_name if len(n) > 3 and n in wanted), key=len, reverse=True)
    close = contained[:1] or difflib.get_close_matches(wanted, list(by_name), n=1, cutoff=0.75)
    if not close:
        return None, None
    name = close[0]
    return by_name[name], f"This project isn't linked to a PropClue area yet. Showing {name.title()}, the closest area name."


def catalogue() -> dict:
    return _catalogue()


def listing(listing_id: int) -> dict | None:
    return next((i for i in catalogue()["items"] if i["id"] == listing_id), None)


def raw_listing(listing_id: int) -> dict | None:
    rows = catalogue()["listings"]
    found = rows[rows["id"].astype(int) == listing_id]
    return found.iloc[0].to_dict() if not found.empty else None


def cities() -> list[dict]:
    data = catalogue()
    used = {i["city_slug"] for i in data["items"]}
    return [{"slug": s, "name": n, "projects": sum(1 for i in data["items"] if i["city_slug"] == s)}
            for s, n in sorted(data["cities"].items(), key=lambda kv: kv[1]) if s in used]


def areas(city_slug: str | None = None) -> list[dict]:
    data = catalogue()
    counts: dict[str, int] = {}
    for item in data["items"]:
        if item["area_slug"]:
            counts[item["area_slug"]] = counts.get(item["area_slug"], 0) + 1
    out = []
    for slug, row in data["areas"].items():
        if city_slug and str(row.get("city_slug")) != city_slug:
            continue
        out.append({"slug": slug, "name": str(row["name"]), "city_slug": str(row.get("city_slug")), "city": str(row.get("city")),
                    "projects": counts.get(slug, 0)})
    return sorted(out, key=lambda a: (a["city"], a["name"].casefold()))


# ---------- filters, ported from app.show_source_catalog ----------

# The map and the first-visit questions use today's city names; the catalogue uses its own slugs.
CITY_ALIASES = {"bengaluru": "bangalore", "delhi-ncr": "delhi", "new-delhi": "delhi", "gurugram": "delhi",
                "noida": "delhi", "bombay": "mumbai", "abu-dhabi": "abu-dhabi"}


def city_slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "").casefold()).strip("-")
    return CITY_ALIASES.get(slug, slug)


def search(items: list[dict], *, q: str = "", city: str = "", areas_: list[str] | None = None, budget_min: float | None = None,
           budget_max: float | None = None, types: list[str] | None = None, statuses: list[str] | None = None,
           builders: list[str] | None = None, documents: list[str] | None = None, include_unpriced: bool = True,
           size: str = "", possession: str = "", favourites: set[int] | None = None, sort: str = "updated") -> list[dict]:
    city = city_slug(city)
    out = [i for i in items if not city or i["city_slug"] == city]
    if q.strip():
        needle = q.strip().casefold()
        out = [i for i in out if any(needle in str(i.get(k) or "").casefold()
                                     for k in ("name", "builder", "locality_slug", "locality", "address"))]
    if areas_:
        out = [i for i in out if i["locality_slug"] in areas_ or (i["area_slug"] and i["area_slug"] in areas_)]
    if types:
        out = [i for i in out if i["type"] in types]
    if statuses:
        out = [i for i in out if i["status"] in statuses]
    if builders:
        out = [i for i in out if i["builder"] in builders]
    if size:
        out = [i for i in out if _size_match(i, size)]
    if possession:
        out = [i for i in out if _possession_match(i, possession)]

    def in_budget(i: dict) -> bool:
        low = i["price_min"] or i["price_max"]
        high = i["price_max"] or low
        if low is None:
            return include_unpriced
        if budget_min and high < budget_min:
            return False
        if budget_max and low > budget_max:
            return False
        return True
    out = [i for i in out if in_budget(i)]
    fields = {"rera": "rera_number", "brochure": "brochure", "floor_plan": "floor_plan"}
    for doc in documents or []:
        if doc == "rera":
            out = [i for i in out if i["rera_number"]]
        elif doc in fields:
            out = [i for i in out if fields[doc] in i["links"]]
    if favourites is not None:
        out = [i for i in out if i["id"] in favourites]
    if sort == "name":
        out.sort(key=lambda i: i["name"].casefold())
    elif sort in ("price_low", "price_high"):
        priced = [i for i in out if (i["price_min"] or i["price_max"])]
        unpriced = [i for i in out if not (i["price_min"] or i["price_max"])]
        priced.sort(key=lambda i: i["price_min"] or i["price_max"], reverse=sort == "price_high")
        out = priced + unpriced
    else:
        out.sort(key=lambda i: i["updated_at"] or "", reverse=True)
    return out


def _size_match(item: dict, size: str) -> bool:
    if size == "Plot":
        return item["type"] == "plot"
    if size.startswith("4 BHK"):
        return any(c.split()[0].isdigit() and int(c.split()[0]) >= 4 for c in item["configurations"])
    return size in item["configurations"]


def possession_year(item: dict) -> int | None:
    """0 for ready to move, else the year in 'Dec 2026'. None when no date is given."""
    if item["ready"]:
        return 0
    text = str(item.get("possession") or "").split()
    return int(text[-1]) if text and text[-1].isdigit() else None


def _possession_match(item: dict, wanted: str) -> bool:
    """'ready' keeps homes you can move into now; a year keeps homes ready by the end of it."""
    year = possession_year(item)
    if year is None:
        return False
    if wanted == "ready":
        return year == 0
    return wanted.isdigit() and year <= int(wanted)


def facets(items: list[dict], city: str = "") -> dict:
    city = city_slug(city)
    scoped = [i for i in items if not city or i["city_slug"] == city]

    def options(key: str, label_key: str | None = None) -> list[list[str]]:
        seen: dict[str, str] = {}
        for i in scoped:
            if i.get(key):
                seen.setdefault(str(i[key]), str(i.get(label_key or key) or i[key]))
        return sorted(([k, v] for k, v in seen.items()), key=lambda kv: kv[1].casefold())
    sizes = sorted({c for i in scoped for c in i["configurations"]})
    years = sorted({y for i in scoped if (y := possession_year(i))})
    return {"areas": options("locality_slug", "locality"), "types": options("type", "type_label"),
            "statuses": options("status", "status_label"), "builders": options("builder"), "sizes": sizes,
            "possession": [str(y) for y in years]}


def card(item: dict) -> dict:
    """What a search card needs. Leaves out the long details."""
    keep = ("id", "name", "builder", "type", "type_label", "status", "status_label", "price_min", "price_max", "units",
            "possession", "ready", "rera_registered", "city_slug", "city", "locality", "area_slug", "configurations",
            "area_sqft", "sample_fields", "has_sample", "representative_photos", "pipeline_id", "on_map", "point", "nearby",
            "updated_at")
    keep += ("listing_source", "builder_claimed", "approved_at", "unit_types", "amenities", "banks", "show_price", "take_visits", "take_enquiries")
    out = {k: item[k] for k in keep}
    out["photos"] = item["photos"][:6]
    out["photo_count"] = len(item["photos"])
    return out


def detail(item: dict) -> dict:
    """Everything the project page shows, with sample labels kept on each fact."""
    sample = set(item["sample_fields"])
    facts = [
        {"label": "Price", "key": "price", "sample": bool({"price_min", "price_max"} & sample)},
        {"label": "Units", "value": f"{item['units']:,}" if item["units"] is not None else None, "sample": "units" in sample},
        {"label": "Construction", "value": item["status_label"], "sample": "construction_status" in sample},
        {"label": "Possession", "value": item["possession"], "sample": "possession_date" in sample},
        {"label": "RERA registration", "value": item["rera_number"], "sample": "rera_number" in sample},
        {"label": "Address", "value": item["address"], "sample": "address" in sample},
    ]
    if not item["show_price"]:
        facts = [f for f in facts if f.get("key") != "price"]
    details = []
    for key, value in item["details"].items():
        if key not in DETAIL_LABELS or value in (None, "", []):
            continue
        details.append({"key": key, "label": DETAIL_LABELS[key],
                        "value": ", ".join(map(str, value)) if isinstance(value, list) else str(value),
                        "list": [str(v) for v in value] if isinstance(value, list) else None})
    return {**item, "facts": facts, "detail_rows": details, "photo_note": REPRESENTATIVE_NOTE if item["representative_photos"] else None}


# ---------- area DNA ----------

def area_doc(slug: str) -> dict:
    row = catalogue()["areas"].get(slug)
    if row is None:
        return {}
    try:
        return source_data.load_area_dna(slug, str(_clean(row.get("mongodb_id")) or "")) or {}
    except Exception:
        return {}


def is_generated(doc: dict) -> bool:
    sources = (doc.get("meta") or {}).get("data_sources") or [] if isinstance(doc, dict) else []
    return "ai_generated" in sources


def area_summary(slug: str) -> dict | None:
    """One area's DNA in the six compare groups, plus the buyer insight, each labelled with its source."""
    data = catalogue()
    row = data["areas"].get(slug)
    if row is None:
        return None
    doc = area_doc(slug)
    count = sum(1 for i in data["items"] if i["area_slug"] == slug)
    sections = compare_rows([{"slug": slug, "name": str(row["name"]), "locality": row, "doc": doc, "listing_count": count}], SECTIONS)
    gap = doc.get("gap_analysis") if isinstance(doc.get("gap_analysis"), dict) else {}
    return {
        "slug": slug, "name": str(row["name"]), "city": str(row.get("city")), "city_slug": str(row.get("city_slug")),
        "generated": is_generated(doc), "source": source_label(doc) if doc else "Source not recorded",
        "has_dna": bool(doc), "projects": count,
        "sections": [{"title": title, "rows": [{"label": r["label"], "hint": r["hint"], "value": r["cells"][0]["text"],
                                                "missing": r["cells"][0]["missing"]} for r in rows]} for title, rows in sections],
        "insight": gap.get("b2c_recommendation"),
        "lat": _number(row.get("latitude")), "lon": _number(row.get("longitude")),
    }
