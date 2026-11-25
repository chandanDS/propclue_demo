"""PropClue's own catalogue: projects, localities and builders, read from the catalogue Postgres.

Read-only. Locally that is propcluev1 on localhost:5433; on the server it is the catalogue copy
named by PROPCLUE_SOURCE_DATABASE_URL.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache

from sqlalchemy import create_engine, text

from ..runner import Entity, Fact, Mapping, Output, Source

CATALOGUE_URL = "postgresql+psycopg://postgres:postgres@localhost:5433/propcluev1"


@lru_cache(maxsize=1)
def _engine():
    return create_engine(os.environ.get("PROPCLUE_SOURCE_DATABASE_URL", CATALOGUE_URL), pool_pre_ping=True)


def _query(sql: str) -> tuple[bytes, str]:
    with _engine().connect() as conn:
        rows = [dict(row._mapping) for row in conn.execute(text(sql))]
    return json.dumps(rows, default=str, sort_keys=True).encode(), "json"


def _parse(payload: bytes, _params: dict) -> list[dict]:
    return json.loads(payload)


def _num(value):
    try:
        return None if value in (None, "") else float(value)
    except (TypeError, ValueError):
        return None


# ---------- Projects ----------

PROJECT_SQL = """
SELECT l.id, l.project_name, l.builder_name, l.project_type, l.construction_status, l.rera_number,
       l.price_min, l.price_max, l.units, l.possession_date, l.brochure_url, l.floor_plan_url,
       l.locality_slug, l.city_slug, l.demo_fields, l.demo_details, l.updated_at,
       loc.slug AS locality_match, loc.name AS locality_name, loc.centroid_lat, loc.centroid_lng,
       c.name AS city_name
FROM public.listings l
LEFT JOIN public.cities c ON c.slug = l.city_slug
-- Listings use a short locality slug; localities are city-prefixed. Same rule as the app:
-- the city-scoped slug first, then the same name with punctuation removed.
LEFT JOIN LATERAL (
    SELECT x.slug, x.name, x.centroid_lat, x.centroid_lng FROM public.localities x
    WHERE x.city_id = c.id
      AND (x.slug = l.city_slug || '-' || l.locality_slug
           OR regexp_replace(lower(x.name), '[^a-z0-9]', '', 'g') = regexp_replace(lower(l.locality_slug), '[^a-z0-9]', '', 'g'))
    ORDER BY (x.slug = l.city_slug || '-' || l.locality_slug) DESC, x.id
    LIMIT 1) loc ON true
ORDER BY l.id
"""

PROJECT_MAPS = [
    Mapping("listings.project_name", "project.name", "Trimmed"),
    Mapping("listings.builder_name", "project.builder", "Trimmed"),
    Mapping("listings.project_type", "project.project_type", "As given"),
    Mapping("listings.construction_status", "project.status", "As given"),
    Mapping("listings.rera_number", "project.rera_number", "Upper case, spaces removed"),
    Mapping("listings.price_min", "project.price_min", "Rupees as a number"),
    Mapping("listings.price_max", "project.price_max", "Rupees as a number"),
    Mapping("listings.units", "project.units", "As a number"),
    Mapping("listings.possession_date", "project.possession_date", "As given"),
    Mapping("localities.name via locality_slug", "project.locality", "City-scoped slug, then name, as the app joins them"),
    Mapping("cities.name via city_slug", "project.city", "Joined on the city slug"),
    Mapping("localities.centroid", "project.location", "Locality centre; listings carry no coordinates (T34)"),
    Mapping("listings.brochure_url", "project.brochure", "Link as given"),
    Mapping("listings.floor_plan_url", "project.floor_plans", "Link as given"),
    Mapping("demo_details.price_per_sqft", "project.price_psf", "Sample value, labelled sample"),
    Mapping("demo_details.total_land_acres", "project.land_area_acres", "Sample value, labelled sample"),
    Mapping("demo_details.floors", "project.floors", "Sample value, labelled sample"),
    Mapping("demo_details.towers", "project.towers", "Sample value, labelled sample"),
    Mapping("demo_details.configurations", "project.configurations", "Sample value, labelled sample"),
    Mapping("demo_details.amenities", "project.amenities", "Sample value, labelled sample"),
    Mapping("demo_details.open_space", "project.open_space", "Sample value, labelled sample"),
    Mapping("demo_details.approved_banks", "project.approved_banks", "Sample value, labelled sample"),
]

SAMPLE_FIELDS = {"price_per_sqft": "price_psf", "total_land_acres": "land_area_acres", "floors": "floors",
                 "towers": "towers", "configurations": "configurations", "amenities": "amenities",
                 "open_space": "open_space", "approved_banks": "approved_banks"}


def _check_project(row: dict) -> str | None:
    if not (row.get("project_name") or "").strip():
        return "without a project name"
    return None  # a project with no matched locality is kept; it just has no location yet


def _projects(rows: list[dict], _params: dict) -> Output:
    out = Output()
    for row in rows:
        pid = f"listing-{row['id']}"
        lat, lon = _num(row.get("centroid_lat")), _num(row.get("centroid_lng"))
        out.entities.append(Entity("project", pid, row["project_name"].strip(), lat, lon,
                                   attrs={"city_slug": row.get("city_slug"), "locality_slug": row.get("locality_match")}))
        sample = set(row.get("demo_fields") or [])

        def add(field, value, method="unverified", unit=None):
            out.facts.append(Fact("project", pid, field, value, method, unit))

        add("name", row["project_name"].strip())
        add("builder", (row.get("builder_name") or "").strip())
        add("project_type", row.get("project_type"))
        add("status", row.get("construction_status"), "sample" if "construction_status" in sample else "unverified")
        rera = (row.get("rera_number") or "").replace(" ", "").upper()
        add("rera_number", rera, "sample" if "rera_number" in sample else "unverified")
        add("price_min", _num(row.get("price_min")), "sample" if "price_min" in sample else "unverified", "INR")
        add("price_max", _num(row.get("price_max")), "sample" if "price_max" in sample else "unverified", "INR")
        add("units", _num(row.get("units")), "sample" if "units" in sample else "unverified")
        add("possession_date", row.get("possession_date"), "sample" if "possession_date" in sample else "unverified")
        add("locality", row.get("locality_name"))
        add("city", row.get("city_name"))
        if lat is not None and lon is not None:
            add("location", {"lat": lat, "lon": lon}, "estimated")
        add("brochure", row.get("brochure_url"))
        add("floor_plans", row.get("floor_plan_url"))
        details = row.get("demo_details") or {}
        for key, field in SAMPLE_FIELDS.items():
            if details.get(key) not in (None, "", []):
                add(field, details[key], "sample")
    return out


PROJECTS = Source(
    id="catalogue_projects", name="PropClue catalogue: projects", owner="PropClue",
    url="Catalogue Postgres, public.listings", licence="Ours", access="Read-only database role",
    levels="Project", cycle_hours=24, status="active",
    notes="Listings carry no coordinates, so a project sits at its locality's centre until T34 fixes it.",
    maps=PROJECT_MAPS, fetch=lambda _p: _query(PROJECT_SQL), parse=_parse, check=_check_project,
    to_schema=_projects)


# ---------- Localities ----------

LOCALITY_SQL = """
SELECT l.id, l.slug, l.name, l.centroid_lat, l.centroid_lng, l.composite_score, l.connectivity_score,
       l.lifestyle_score, c.name AS city_name, c.country
FROM public.localities l LEFT JOIN public.cities c ON c.id = l.city_id
ORDER BY l.id
"""


def _check_locality(row: dict) -> str | None:
    if not row.get("name"):
        return "without a name"
    return None


def _localities(rows: list[dict], _params: dict) -> Output:
    out = Output()
    for row in rows:
        lid = row["slug"]
        lat, lon = _num(row.get("centroid_lat")), _num(row.get("centroid_lng"))
        out.entities.append(Entity("locality", lid, row["name"], lat, lon, attrs={"country": row.get("country")}))
        out.facts += [Fact("locality", lid, "name", row["name"], "unverified"),
                      Fact("locality", lid, "city", row.get("city_name"), "unverified")]
        if lat is not None and lon is not None:
            out.facts.append(Fact("locality", lid, "location", {"lat": lat, "lon": lon}, "unverified"))
        # The old pipeline produced these scores partly from generated data, so they say so.
        for column, field in (("composite_score", "score_composite"), ("connectivity_score", "score_connectivity"),
                              ("lifestyle_score", "score_lifestyle")):
            out.facts.append(Fact("locality", lid, field, _num(row.get(column)), "generated"))
    return out


LOCALITIES = Source(
    id="catalogue_localities", name="PropClue catalogue: localities", owner="PropClue",
    url="Catalogue Postgres, public.localities", licence="Ours", access="Read-only database role",
    levels="Locality", cycle_hours=24, status="active",
    notes="Scores came from the old pipeline, which mixed in generated values. They are labelled generated.",
    maps=[Mapping("localities.name", "locality.name", "As given"),
          Mapping("cities.name via city_id", "locality.city", "Joined on the city id"),
          Mapping("localities.centroid_lat, centroid_lng", "locality.location", "As a point"),
          Mapping("localities.composite_score", "locality.score_composite", "Labelled generated"),
          Mapping("localities.connectivity_score", "locality.score_connectivity", "Labelled generated"),
          Mapping("localities.lifestyle_score", "locality.score_lifestyle", "Labelled generated")],
    fetch=lambda _p: _query(LOCALITY_SQL), parse=_parse, check=_check_locality, to_schema=_localities)


# ---------- Builders ----------

BUILDER_SQL = """
SELECT slug, builder_name, founded_year, hq_address, segment, website, notable_projects, data_confidence
FROM public.top_builders ORDER BY slug
"""


def _builders(rows: list[dict], _params: dict) -> Output:
    out = Output()
    for row in rows:
        bid = row["slug"]
        out.entities.append(Entity("builder", bid, row["builder_name"]))
        for field, value in (("name", row["builder_name"]), ("founded_year", _num(row.get("founded_year"))),
                             ("headquarters", row.get("hq_address")), ("segment", row.get("segment")),
                             ("website", row.get("website")), ("notable_projects", row.get("notable_projects"))):
            out.facts.append(Fact("builder", bid, field, value, "unverified"))
    return out


BUILDERS = Source(
    id="catalogue_builders", name="PropClue catalogue: builders", owner="PropClue",
    url="Catalogue Postgres, public.top_builders", licence="Ours", access="Read-only database role",
    levels="Builder", cycle_hours=24, status="active",
    notes="Entered by the old team without a named source per value, so every value is labelled unverified.",
    maps=[Mapping("top_builders.builder_name", "builder.name", "As given"),
          Mapping("top_builders.founded_year", "builder.founded_year", "As a number"),
          Mapping("top_builders.hq_address", "builder.headquarters", "As given"),
          Mapping("top_builders.segment", "builder.segment", "As given"),
          Mapping("top_builders.website", "builder.website", "As given"),
          Mapping("top_builders.notable_projects", "builder.notable_projects", "As given")],
    fetch=lambda _p: _query(BUILDER_SQL), parse=_parse,
    check=lambda row: None if row.get("builder_name") else "without a name", to_schema=_builders)


# ---------- Area DNA ----------

AREA_DNA_SQL = "SELECT slug, doc FROM public.area_dna_documents ORDER BY slug"

AREA_FIELDS = [
    ("real_estate", "avg_sale_psf_apartment", "price_psf", "INR"),
    ("real_estate", "rental_yield", "rental_yield", "%"),
    ("real_estate", "price_trend_pct_6m", "price_trend_6m", "%"),
    ("real_estate", "avg_rent_2bhk_inr", "rent_2bhk", "INR"),
    ("real_estate", "active_rera_projects", "active_rera_projects", None),
    ("demography", "estimated_population", "population", None),
    ("demography", "avg_monthly_household_income_inr", "household_income", "INR"),
    ("connectivity", "nearest_metro_distance_km", "nearest_metro_km", "km"),
    ("connectivity", "airport_distance_km", "airport_km", "km"),
]


def _area_dna(rows: list[dict], _params: dict) -> Output:
    out = Output()
    for row in rows:
        doc = row["doc"] if isinstance(row["doc"], dict) else json.loads(row["doc"])
        sources = (doc.get("meta") or {}).get("data_sources") or []
        method = "generated" if "ai_generated" in sources or not sources else "unverified"
        for section, key, field, unit in AREA_FIELDS:
            value = _num((doc.get(section) or {}).get(key))
            if value is not None:
                out.facts.append(Fact("locality", row["slug"], field, value, method, unit))
    return out


AREA_DNA = Source(
    id="area_dna", name="Area DNA documents", owner="PropClue",
    url="Catalogue Postgres, public.area_dna_documents", licence="Ours", access="Read-only database role",
    levels="Locality", cycle_hours=24 * 7, status="active",
    notes="Every document says its data source is ai_generated, so every value is labelled generated (T33).",
    maps=[Mapping(f"{section}.{key}", f"locality.{field}", "Labelled generated") for section, key, field, _ in AREA_FIELDS],
    fetch=lambda _p: _query(AREA_DNA_SQL), parse=_parse,
    check=lambda row: None if row.get("slug") else "without a slug", to_schema=_area_dna)
