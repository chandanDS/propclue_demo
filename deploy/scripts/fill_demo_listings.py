"""Fill empty listing fields with sample values, for demos.

Real values are never changed. Every value this script writes is recorded per listing in
``listings.demo_fields`` (the field names it filled) and ``listings.demo_details`` (extra
sample details the catalogue has no columns for: configurations, carpet area, towers,
amenities and so on). The app labels both as sample data.

Prices follow the area's apartment price per sq ft from area_dna, so they are plausible for
the location. Sample RERA numbers start with "DEMO-" so nobody mistakes them for real ones.
External links (project page, brochure, floor plan) are left empty: fake links lead nowhere.

    python deploy/scripts/fill_demo_listings.py --database-url postgresql+psycopg://postgres:postgres@localhost:5433/propcluev1

Running it again changes nothing: the values come from each listing's id, and only empty
fields are filled.
"""
from __future__ import annotations

import argparse
import hashlib
import json

from sqlalchemy import create_engine, text

STATUSES = ["new_launch", "under_construction", "under_construction", "ready_to_move"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
AMENITIES = ["Clubhouse", "Swimming pool", "Gym", "Children's play area", "Jogging track", "Indoor games",
             "Multipurpose hall", "Landscaped gardens", "EV charging", "Co-working lounge", "Tennis court",
             "Senior citizen zone", "Pet park", "Rainwater harvesting", "Solar lighting", "24x7 security"]
BANKS = ["SBI", "HDFC Bank", "ICICI Bank", "Axis Bank", "Kotak Mahindra Bank", "LIC Housing Finance"]


def rng(listing_id: int, salt: str):
    """A deterministic number in [0, 1) for one listing and one field."""
    digest = hashlib.sha256(f"propclue-demo:{listing_id}:{salt}".encode()).hexdigest()
    return int(digest[:12], 16) / float(16 ** 12)


def pick(listing_id: int, salt: str, options):
    return options[int(rng(listing_id, salt) * len(options)) % len(options)]


def sample_details(row: dict, psf: float) -> dict:
    lid, kind = row["id"], (row["project_type"] or "apartment").casefold()
    r = lambda salt: rng(lid, salt)  # noqa: E731
    launch_year = 2022 + int(r("launch") * 4)
    details = {
        "launch_date": f"{pick(lid, 'launch-month', MONTHS)} {launch_year}",
        "approved_banks": sorted({pick(lid, f'bank{i}', BANKS) for i in range(3)}),
        "price_per_sqft": f"₹{round(psf, -2):,.0f}",
        "water_supply": pick(lid, "water", ["BWSSB and borewell", "Municipal supply and borewell", "Municipal supply"]),
        "power_backup": pick(lid, "power", ["Full DG backup", "Backup for common areas and lifts", "Full DG backup and solar"]),
    }
    if kind == "plot":
        lo = 1200 + int(r("plot") * 6) * 200
        details.update({"plot_sizes_sqft": f"{lo:,} to {lo + 1200 + int(r('plot2') * 4) * 300:,}",
                        "total_land_acres": round(5 + r("land") * 30, 1), "total_plots": 80 + int(r("plots") * 320),
                        "amenities": sorted({pick(lid, f'am{i}', AMENITIES) for i in range(6)})})
    elif kind == "commercial":
        lo = 600 + int(r("office") * 8) * 100
        details.update({"office_sizes_sqft": f"{lo:,} to {lo * 4:,}", "floors": f"G + {6 + int(r('floors') * 14)}",
                        "towers": 1 + int(r("towers") * 2), "parking": "Basement parking, 1 bay per 1,000 sq ft",
                        "maintenance_per_sqft": f"₹{6 + int(r('maint') * 6)} per month",
                        "amenities": sorted({pick(lid, f'am{i}', ["Food court", "Conference centre", "EV charging", "Gym",
                                                                   "24x7 security", "Rainwater harvesting"]) for i in range(4)})})
    else:
        sizes = ["2 BHK", "3 BHK"] + (["4 BHK"] if psf > 11000 and r("4bhk") > 0.4 else []) + (["1 BHK"] if psf < 7000 and r("1bhk") > 0.5 else [])
        lo = 1000 + int(r("carpet") * 4) * 50
        details.update({"configurations": sorted(sizes), "carpet_area_sqft": f"{lo:,} to {lo + 450 + 300 * (len(sizes) - 2):,}",
                        "towers": 2 + int(r("towers") * 7), "floors": f"G + {12 + int(r('floors') * 22)}",
                        "total_land_acres": round(2.5 + r("land") * 14, 1), "open_space": f"{55 + int(r('open') * 21)}%",
                        "parking": "Covered parking, 1 per 2 BHK and 2 per 3 BHK",
                        "maintenance_per_sqft": f"₹{3 + int(r('maint') * 4)} per month",
                        "facing": sorted({pick(lid, f'face{i}', ["East", "North", "North-east", "West"]) for i in range(2)}),
                        "amenities": sorted({pick(lid, f'am{i}', AMENITIES) for i in range(7)})})
    return details


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database-url", required=True)
    args = parser.parse_args()
    engine = create_engine(args.database_url)
    with engine.begin() as db:
        db.execute(text("ALTER TABLE public.listings ADD COLUMN IF NOT EXISTS demo_fields text[] NOT NULL DEFAULT '{}'"))
        db.execute(text("ALTER TABLE public.listings ADD COLUMN IF NOT EXISTS demo_details jsonb"))
        has_dna = db.execute(text("SELECT to_regclass('public.area_dna_documents') IS NOT NULL")).scalar()
        psf_by_area = {}
        if has_dna:
            psf_by_area = {r.slug: float(r.psf) for r in db.execute(text(
                "SELECT slug, (doc->'real_estate'->>'avg_sale_psf_apartment')::numeric AS psf FROM public.area_dna_documents "
                "WHERE doc->'real_estate'->>'avg_sale_psf_apartment' ~ '^[0-9.]+$'"))}
        names = {r.slug: (r.name, r.city) for r in db.execute(text(
            "SELECT l.slug, l.name, c.name AS city FROM public.localities l JOIN public.cities c ON c.id = l.city_id"))}
        rows = [dict(r._mapping) for r in db.execute(text("SELECT * FROM public.listings ORDER BY id"))]
        city_psf: dict[str, list[float]] = {}
        for slug, psf in psf_by_area.items():
            city_psf.setdefault(slug.split("-", 1)[0], []).append(psf)
        filled_count = 0
        for row in rows:
            lid = row["id"]
            area_slug = f"{row['city_slug']}-{row['locality_slug']}" if row["locality_slug"] else ""
            city_values = city_psf.get(str(row["city_slug"]), [])
            psf = psf_by_area.get(area_slug) or (sum(city_values) / len(city_values) if city_values else 9000.0)
            updates, filled = {}, list(row["demo_fields"] or [])
            def fill(field, value):
                if row[field] in (None, "") and value is not None:
                    updates[field] = value
                    if field not in filled:
                        filled.append(field)
            size = 1050 + rng(lid, "size") * 450
            base = round(psf * size / 100000) * 100000
            if row["price_min"] is None and row["price_max"] is not None:
                fill("price_min", round(float(row["price_max"]) / (1.6 + rng(lid, "spread") * 0.6) / 100000) * 100000)
            else:
                fill("price_min", base)
            fill("price_max", round(float(updates.get("price_min", row["price_min"]) or base) * (1.5 + rng(lid, "spread2") * 0.8) / 100000) * 100000)
            fill("units", 120 + int(rng(lid, "units") * 780))
            status = row["construction_status"] or pick(lid, "status", STATUSES)
            fill("construction_status", status)
            if status in ("ready_to_move", "completed"):
                fill("possession_date", "Delivered")
            else:
                fill("possession_date", f"{pick(lid, 'pmonth', MONTHS)} {2026 + int(rng(lid, 'pyear') * 5)}")
            area_name, city_name = names.get(area_slug, (str(row["locality_slug"] or "").replace("-", " ").title(), str(row["city_slug"]).title()))
            fill("address", f"{row['project_name']}, {area_name}, {city_name}")
            fill("rera_number", f"DEMO-RERA-{lid:04d}")
            details = sample_details(row, psf)
            if row["demo_details"] is None:
                updates["demo_details"] = json.dumps(details)
            if updates:
                updates["demo_fields"] = filled
                sets = ", ".join(f"{k} = CAST(:{k} AS jsonb)" if k == "demo_details" else f"{k} = :{k}" for k in updates)
                db.execute(text(f"UPDATE public.listings SET {sets} WHERE id = :id"), {**updates, "id": lid})
                filled_count += 1
    print(f"Filled sample values on {filled_count} of {len(rows)} listings.")


if __name__ == "__main__":
    main()
