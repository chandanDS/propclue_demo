"""Site insights for builders (T125): where buyers are looking for a size and budget, what is
already offered there, what sits around it and what homes cost. Two areas side by side, and a
shortlist of areas where demand runs ahead of supply, with the working shown.

Honesty rules, because most inputs are thin or generated today:
- Demand counts real PropClue requests and the demo's sample interest separately, every time.
- Listing sizes and unit counts marked as demo values in the catalogue say so.
- Area prices carry the method the pipelines recorded (most are generated estimates).
- What we don't have (land parcels, guidance values, registered sale prices) is Not available.
"""
from __future__ import annotations

import math

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

import builder_demand as bd
from database import User

from . import geo
from .builder_common import catalog, city_labels
from .deps import db, role

router = APIRouter()
BUILDER = role("builder")

BUDGET_RANGE = {bd.BUDGETS[0]: (0, 7.5e6), bd.BUDGETS[1]: (7.5e6, 1.5e7), bd.BUDGETS[2]: (1.5e7, 3e7),
                bd.BUDGETS[3]: (3e7, math.inf)}
PRICE_FIELDS = [("price_psf", "Apartment price per sq ft"), ("rental_yield", "Rental yield"),
                ("price_trend_6m", "Price change, last 6 months")]
NOT_HELD = [("Land parcels and survey numbers", "Needs the KSRSAC parcel licence (T32)"),
            ("Guidance value", "Needs Kaveri access or a licensed provider (T37)"),
            ("Registered sale prices", "Needs a licensed transaction source")]
COMPARE_MAX = 3
SHORTLIST = 8


def _num(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def _area_key(row) -> str:
    match = row.get("locality_match_slug")
    if isinstance(match, str) and match:
        return match
    return f"{row.get('city_slug')}-{row.get('locality_slug')}"


def _supply(listings: pd.DataFrame, size: str, budget: str) -> dict[str, dict]:
    """Projects per area, and which of them offer the size within the budget."""
    low, high = BUDGET_RANGE.get(budget, (0, math.inf))
    out: dict[str, dict] = {}
    for row in listings.to_dict("records"):
        details = row.get("demo_details") if isinstance(row.get("demo_details"), dict) else {}
        demo = set(row.get("demo_fields") or [])
        configs = [str(c) for c in details.get("configurations") or []]
        price_min, price_max = _num(row.get("price_min")), _num(row.get("price_max"))
        in_budget = None if price_min is None or price_max is None else (price_min <= high and price_max >= low)
        offers = (not size or size in configs or (size == "4 BHK+" and any(c[:1].isdigit() and int(c[0]) >= 4 for c in configs)))
        project = {
            "id": f"listing-{row['id']}", "name": row.get("project_name"), "builder": row.get("builder_name"),
            "status": row.get("construction_status"), "units": _num(row.get("units")),
            "units_method": "sample" if "units" in demo else "unverified",
            "sizes": configs, "sizes_method": "sample",  # configurations come from the catalogue's demo details
            "price_min": price_min, "price_max": price_max,
            "price_method": "sample" if {"price_min", "price_max"} & demo else "unverified",
            "matches": bool(offers and in_budget),
        }
        area = out.setdefault(_area_key(row), {"projects": [], "matching": 0, "units": 0.0})
        area["projects"].append(project)
        area["matching"] += int(project["matches"])
        area["units"] += project["units"] or 0
    return out


def _demand(records: pd.DataFrame, size: str, budget: str) -> dict[str, dict]:
    """Matching buyer interest per area, with real and sample apart."""
    chosen = records
    if size:
        chosen = chosen[chosen["size"] == size]
    if budget:
        chosen = chosen[chosen["budget"] == budget]
    out: dict[str, dict] = {}
    for slug, group in chosen.groupby("slug"):
        real = int((~group["sample"]).sum())
        out[str(slug)] = {"matching": len(group), "real": real, "sample": len(group) - real,
                          "enquiries": int(group["signal"].isin(["Enquired", "Visited"]).sum()),
                          "visits": int((group["signal"] == "Visited").sum())}
    for slug, group in records.groupby("slug"):
        entry = out.setdefault(str(slug), {"matching": 0, "real": 0, "sample": 0, "enquiries": 0, "visits": 0})
        entry["all"] = len(group)
        entry["sizes"] = {k: int(v) for k, v in group["size"].value_counts().items()}
        entry["budgets"] = {k: int(v) for k, v in group["budget"].value_counts().items()}
    return out


def _prices(locality_id: str) -> list[dict]:
    detail = geo.locality(locality_id)
    found = {f["key"]: f for f in (detail or {}).get("fields", [])}
    out = []
    for key, label in PRICE_FIELDS:
        field = found.get(key) or {}
        out.append({"key": key, "label": label, "value": field.get("value"), "method": field.get("method"),
                    "source": field.get("source")})
    return out


def _gap(demand: int, supply: int) -> float:
    """Matching buyers per project already offering that size in budget, plus one so an area
    with no matching project doesn't divide by zero."""
    return demand / (supply + 1)


@router.get("/builder/site-insights")
def site_insights(market: str = Query("", max_length=60), size: str = Query("", max_length=20),
                  budget: str = Query("", max_length=40), areas: str = Query("", max_length=400),
                  user: User = Depends(BUILDER), session: Session = Depends(db)) -> dict:
    localities, listings, ok = catalog()
    if not ok:
        raise HTTPException(503, "Area data isn't available right now. Try again in a minute.")
    size = size if size in bd.SIZES else ""
    budget = budget if budget in bd.BUDGETS else ""
    labels = city_labels(localities, listings)
    markets = sorted(labels, key=lambda s: labels[s].casefold())
    market = market if market in labels else ("bangalore" if "bangalore" in labels else (markets[0] if markets else ""))
    local = localities[(localities["city_slug"] == market) & localities["latitude"].notna() & localities["longitude"].notna()]
    names = {str(r["slug"]): str(r["name"]) for r in local.to_dict("records")}
    where = {str(r["slug"]): (float(r["latitude"]), float(r["longitude"])) for r in local.to_dict("records")}

    # Seed the sample exactly as the Buyer demand page does, so both pages show the same buyers.
    try:
        from source_data import load_area_highlights
        base = load_area_highlights(tuple(names)) or {}
    except Exception:
        base = {}
    keyed = tuple((slug, _num(base.get(slug, {}).get("price_psf")), _num(base.get(slug, {}).get("lifestyle")),
                   _num(base.get(slug, {}).get("connectivity"))) for slug in names)
    sample = bd.sample_demand(keyed)
    real = bd.real_demand(session, listings)
    records = pd.concat([sample, real], ignore_index=True) if not real.empty else sample
    records = records[records["slug"].isin(names)]
    demand = _demand(records, size, budget)
    supply = _supply(listings[listings["city_slug"] == market], size, budget)

    def summary(slug: str) -> dict:
        d = demand.get(slug, {"matching": 0, "real": 0, "sample": 0, "enquiries": 0, "visits": 0})
        s = supply.get(slug, {"projects": [], "matching": 0, "units": 0.0})
        return {"slug": slug, "name": names[slug], "demand": d, "supply_matching": s["matching"],
                "projects": len(s["projects"]), "gap": round(_gap(d["matching"], s["matching"]), 2)}

    ranked = sorted((summary(s) for s in names), key=lambda a: (-a["gap"], -a["demand"]["matching"], a["name"]))
    shortlist = [a for a in ranked if a["demand"]["matching"] > 0][:SHORTLIST]

    picked = [s for s in dict.fromkeys(x for x in areas.split(",") if x) if s in names][:COMPARE_MAX]
    if not picked:
        picked = [a["slug"] for a in shortlist[:2]]
    compare = []
    for slug in picked:
        lat, lon = where[slug]
        s = supply.get(slug, {"projects": [], "matching": 0, "units": 0.0})
        compare.append({**summary(slug), "lat": lat, "lon": lon, "supply": s,
                        "surroundings": geo.surroundings(lat, lon),
                        "prices": _prices(slug),
                        "not_available": [{"label": label, "why": why} for label, why in NOT_HELD]})

    total = sum(d.get("matching", 0) for d in demand.values())
    real_total = sum(d.get("real", 0) for d in demand.values())
    return {
        "markets": [{"slug": s, "label": labels[s]} for s in markets], "market": market,
        "sizes": bd.SIZES, "budgets": bd.BUDGETS, "size": size, "budget": budget,
        "areas": sorted(({"slug": s, "name": n} for s, n in names.items()), key=lambda a: a["name"].casefold()),
        "compare": compare, "shortlist": shortlist,
        "totals": {"matching": total, "real": real_total, "sample": total - real_total,
                   "areas_with_demand": sum(1 for d in demand.values() if d.get("matching"))},
        "method": ("Gap = matching buyers / (projects already offering that size in that budget + 1). "
                   "Higher means more buyers per matching project."),
        "note": ("Demand mixes real PropClue requests with a sample of buyer interest made up for this demo; each "
                 "count shows both. Listing sizes come from demo details in the catalogue."),
    }
