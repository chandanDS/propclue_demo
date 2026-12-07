"""Read the bundled catalogue snapshot for an explicitly configured offline demo.

Only public catalogue tables are read. No SQL from the archive is executed and no
accounts, credentials, enquiries or other user data are imported.
"""
from __future__ import annotations

import gzip
import csv
import json
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd

TABLES = {"cities", "localities", "listings", "listing_images", "top_builders", "area_dna_documents"}
NUMBERS = {"id", "city_id", "listing_id", "rank", "sort_order", "founded_year", "price_min", "price_max", "units",
           "centroid_lat", "centroid_lng", "composite_score", "connectivity_score", "lifestyle_score", "realestate_score",
           "future_score", "economics_score", "social_score"}
BOOLS = {"is_published", "is_top_builder", "is_cover"}


def configured():
    from app_config import demo_mode, local_setting
    value = local_setting("PROPCLUE_SOURCE_SNAPSHOT")
    if not value or not demo_mode():
        return None
    path = Path(value)
    if not path.is_absolute():
        path = Path(__file__).resolve().parent / path
    return Snapshot(_read(str(path.resolve()), path.stat().st_mtime_ns))


def _value(raw):
    if raw == r"\N":
        return None
    escapes = {"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v", "\\": "\\"}
    return re.sub(r"\\([0-7]{1,3}|.)", lambda m: chr(int(m[1], 8)) if m[1][0].isdigit() else escapes.get(m[1], m[1]), raw)


@lru_cache(maxsize=2)
def _read(filename, modified):
    tables = {name: [] for name in TABLES}
    columns, table = [], None
    opener = gzip.open if filename.endswith(".gz") else open
    with opener(filename, "rt", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("COPY "):
                match = re.fullmatch(r"COPY public\.(\w+) \(([^)]+)\) FROM stdin;\n?", line)
                table = match[1] if match and match[1] in TABLES else None
                columns = match[2].split(", ") if table else []
            elif line.rstrip("\r\n") == r"\.":
                table = None
            elif table:
                values = [_value(value) for value in line.rstrip("\r\n").split("\t")]
                if len(values) != len(columns):
                    raise ValueError(f"Invalid catalogue snapshot row in {table}")
                row = dict(zip(columns, values))
                for key, value in row.items():
                    if value is None:
                        continue
                    if key in NUMBERS:
                        row[key] = float(value) if any(c in value for c in ".eE") else int(value)
                    elif key in BOOLS:
                        row[key] = value == "t"
                    elif key == "demo_fields":
                        row[key] = json.loads(value) if value.startswith("[") else next(csv.reader([value[1:-1]], escapechar="\\")) if value != "{}" else []
                    elif key in {"doc", "demo_details"}:
                        row[key] = json.loads(value)
                tables[table].append(row)
    return tables


class Snapshot:
    def __init__(self, tables):
        self.tables = tables

    def catalogue(self):
        cities = {row["id"]: row for row in self.tables["cities"]}
        areas = pd.DataFrame([{**row, "city_slug": cities[row["city_id"]]["slug"],
                               "city": cities[row["city_id"]]["name"],
                               "latitude": row["centroid_lat"], "longitude": row["centroid_lng"]}
                              for row in self.tables["localities"] if row["is_published"]])
        listings = pd.DataFrame([dict(row) for row in self.tables["listings"] if row["listing_status"] == "active"])
        for key in ("created_at", "updated_at"):
            if key in listings:
                listings[key] = pd.to_datetime(listings[key], utc=True)
        return areas.sort_values(["city", "name"]), listings.sort_values(["city_slug", "locality_slug", "project_name"])

    def photos(self):
        result = {}
        for row in sorted(self.tables["listing_images"], key=lambda r: (r["listing_id"], not r["is_cover"], r["sort_order"], r["id"])):
            if row["image_url"]:
                result.setdefault(row["listing_id"], []).append(row["image_url"])
        return result

    def locality_facts(self, ids=None):
        ids = ids if ids is not None else [r["slug"] for r in self.tables["localities"] if r["is_published"]]
        return {slug: {field: {"value": row.get(key), "source": "bundled PropClue catalogue snapshot",
                               "method": "generated" if "ai_generated" in (row.get("data_sources") or []) else "unverified",
                               "as_of": row.get("last_updated")}
                       for field, key in (("price_psf", "price_psf"), ("rental_yield", "rental_yield"),
                                          ("score_composite", "overall"), ("score_connectivity", "connectivity"),
                                          ("score_lifestyle", "lifestyle"), ("price_trend_6m", "trend_6m"))}
                for slug, row in self.highlights(ids).items()}

    def locality_features(self):
        import math
        areas, _ = self.catalogue()
        facts = self.locality_facts()
        result = []
        for row in areas.to_dict("records"):
            lat, lon = row["latitude"], row["longitude"]
            if lat is None or lon is None or not math.isfinite(lat) or not math.isfinite(lon):
                continue
            values = facts.get(row["slug"], {})
            result.append({"type": "Feature", "id": row["slug"], "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {"id": row["slug"], "name": row["name"], "city": "Bengaluru" if row["city"] == "Bangalore" else row["city"],
                    "place": None, "country": None, "has_area": False, "in_ward": False,
                    "generated": any(f["method"] == "generated" for f in values.values()),
                    **{key: fact["value"] for key, fact in values.items()}}})
        return result

    def dna(self, slug, mongo_id=""):
        rows = self.tables["area_dna_documents"]
        row = next((r for r in rows if mongo_id and r["mongo_id"] == mongo_id), None)
        row = row or next((r for r in rows if r["slug"] == slug), None)
        return row["doc"] if row else None

    def highlights(self, slugs):
        paths = {"overall": ("composite_scores", "overall"), "lifestyle": ("composite_scores", "lifestyle"),
                 "connectivity": ("composite_scores", "connectivity"), "price_psf": ("real_estate", "avg_sale_psf_apartment"),
                 "trend_6m": ("real_estate", "price_trend_pct_6m"), "safety": ("social_signals", "safety_score"),
                 "rental_yield": ("real_estate", "rental_yield"), "rent_2bhk": ("real_estate", "avg_rent_2bhk_inr"),
                 "metro_station": ("connectivity", "nearest_metro_station"), "metro_km": ("connectivity", "nearest_metro_distance_km"),
                 "flood_risk": ("infrastructure", "flood_risk"), "growth_3yr": ("future_potential", "appreciation_forecast_pct_3yr"),
                 "grade": ("gap_analysis", "overall_investment_grade"), "data_sources": ("meta", "data_sources"),
                 "last_updated": ("meta", "last_updated")}
        return {slug: {"slug": slug, **{key: (doc.get(section) or {}).get(field) for key, (section, field) in paths.items()}}
                for slug in slugs if (doc := self.dna(slug))}
