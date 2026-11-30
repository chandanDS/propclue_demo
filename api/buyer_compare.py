"""Compare projects and areas, and score projects against a family's needs.

The rows, the best and weakest marks, and the needs scoring are the Streamlit app's own
(compare_ui.py, comparison_logic.py), so both apps give the same answer.
"""
from __future__ import annotations

from compare_ui import MAX_AREAS, MAX_PROJECTS, PROJECT_SECTIONS, SECTIONS, compare_rows, project_record, source_label
from comparison_logic import assess_property

import source_data

from . import buyer_data

# Distances from the pipeline's nearby places replace "buyer-entered" evidence for these factors.
# The source text is rewritten so nobody reads an OpenStreetMap distance as a figure they typed.
OSM_EVIDENCE = {"school": "school", "hospital": "hospital", "mall": "mall", "transit": "metro"}
OSM_FACTOR = {"School": "school", "Hospital": "hospital", "Mall": "mall", "Public transit": "transit"}
OSM_SOURCE = "OpenStreetMap straight-line distance from the project's map point; facilities unverified"
OSM_MISSING = "Not worked out for this project yet; open its Nearby tab to find places close by"


def _matrix(sections) -> list[dict]:
    return [{"title": title, "rows": rows} for title, rows in sections]


def projects(ids: list[int]) -> dict:
    data = buyer_data.catalogue()
    ids = list(dict.fromkeys(ids))[:MAX_PROJECTS]
    by_id = {i["id"]: i for i in data["items"]}
    items = [by_id[i] for i in ids if i in by_id]
    raws = []
    for item in items:
        raw = data["listings"][data["listings"]["id"].astype(int) == item["id"]].iloc[0].to_dict()
        raw["locality_match_slug"] = item["area_slug"]  # includes the close-name fallback
        raws.append(raw)
    slugs = tuple(sorted({i["area_slug"] for i in items if i["area_slug"]}))
    try:
        highlights = source_data.load_area_highlights(slugs) if slugs else {}
    except Exception:
        highlights = {}
    records = [project_record(r, data["area_names"], highlights) for r in raws]
    # As in Streamlit, projects only mark the stronger figure: which one suits you depends on what you need.
    matrix = _matrix(compare_rows(records, PROJECT_SECTIONS, mark_worst=False))
    for section in matrix:
        section["generated"] = section["title"] == "The area"
        if section["title"] == "Price":
            for entry in section["rows"]:
                for index, item in enumerate(items):
                    if not item["show_price"]:
                        entry["cells"][index].update(text="Hidden by builder", mark=None, missing=True)
    def row(label, texts):
        return {"label": label, "hint": "", "tag": "", "cells": [
            {"text": text or "Not available", "mark": None, "missing": not bool(text)} for text in texts]}
    def unit_text(item):
        parts = []
        for unit in item["unit_types"]:
            facts = [str(unit.get("Configuration") or "Unit")]
            if unit.get("Carpet area (sq ft)") is not None: facts.append(f"{unit['Carpet area (sq ft)']} sq ft")
            if unit.get("Price from (₹ L)") is not None: facts.append(f"from ₹{unit['Price from (₹ L)']} L")
            if unit.get("Units available") is not None: facts.append(f"{unit['Units available']} available")
            parts.append(" · ".join(facts))
        return "\n".join(parts)
    matrix.append({"title": "Units, amenities and banks", "generated": False, "rows": [
        row("Unit options and prices", [unit_text(i) for i in items]),
        row("Amenities listed", [", ".join(i["amenities"]) for i in items]),
        row("Banks listed", [", ".join(i["banks"]) for i in items]),
        row("About the project", [i["description"] or "" for i in items])]})
    heads = [{"id": i["id"], "name": i["name"], "area": i["locality"] or "Area not linked", "city": i["city"],
              "builder": i["builder"], "photo": (i["photos"][0]["thumb"] if i["photos"] else None),
              "representative_photo": i["representative_photos"], "pipeline_id": i["pipeline_id"],
              "has_sample": i["has_sample"], "city_slug": i["city_slug"],
              "listing_source": i["listing_source"], "builder_claimed": i["builder_claimed"], "approved_at": i["approved_at"]} for i in items]
    for head, item in zip(heads, items):
        head.update(show_price=item["show_price"], take_visits=item["take_visits"], take_enquiries=item["take_enquiries"])
    return {"projects": heads, "sections": matrix, "max": MAX_PROJECTS,
            "has_sample": any(h["has_sample"] for h in heads)}


def areas(slugs: list[str]) -> dict:
    data = buyer_data.catalogue()
    slugs = [s for s in dict.fromkeys(slugs) if s in data["areas"]][:MAX_AREAS]
    counts: dict[str, int] = {}
    for item in data["items"]:
        if item["area_slug"]:
            counts[item["area_slug"]] = counts.get(item["area_slug"], 0) + 1
    areas_ = []
    for slug in slugs:
        row = data["areas"][slug]
        doc = buyer_data.area_doc(slug)
        areas_.append({"slug": slug, "name": str(row["name"]), "locality": row, "doc": doc, "listing_count": counts.get(slug, 0)})
    matrix = _matrix(compare_rows(areas_, SECTIONS, mark_worst=True))
    heads = [{"slug": a["slug"], "name": a["name"], "city": str(a["locality"].get("city")), "city_slug": str(a["locality"].get("city_slug")),
              "source": source_label(a["doc"]) if a["doc"] else "Source not recorded",
              "generated": buyer_data.is_generated(a["doc"])} for a in areas_]
    return {"areas": heads, "sections": matrix, "max": MAX_AREAS}


def needs(ids: list[int], criteria: dict, workplace: dict | None) -> dict:
    """The Streamlit 'Score against my family's needs' snapshot for these projects."""
    data = buyer_data.catalogue()
    work = {"latitude": workplace["lat"], "longitude": workplace["lon"]} if workplace else {}
    results, facts, evidence_all = [], {}, {}
    for lid in list(dict.fromkeys(ids))[:MAX_PROJECTS]:
        item = buyer_data.listing(lid)
        raw = buyer_data.raw_listing(lid)
        if not item or raw is None:
            continue
        area = dict(data["areas"].get(item["area_slug"] or "", {}))
        doc = buyer_data.area_doc(item["area_slug"]) if item["area_slug"] else {}
        connectivity = doc.get("connectivity", {}) if isinstance(doc, dict) else {}
        transit = connectivity.get("nearest_metro_distance_km") if isinstance(connectivity, dict) else None
        places = (item.get("nearby") or {}).get("places") or {}
        evidence = {key: places[kind]["km"] for key, kind in OSM_EVIDENCE.items() if isinstance(places.get(kind), dict)}
        result = assess_property(raw, area, work, criteria, evidence, transit)
        for factor in result["factors"]:
            if factor["factor"] in OSM_FACTOR and factor["source"].startswith("Buyer-entered"):
                factor["source"] = OSM_SOURCE if OSM_FACTOR[factor["factor"]] in evidence else OSM_MISSING
        results.append(result)
        evidence_all[str(lid)] = evidence
        facts[str(lid)] = {"builder": item["builder"] or "Not provided", "locality": item["locality"] or "Not provided",
                           "construction": item["status_label"] or "Not provided", "rera": item["rera_number"] or "Not provided"}
    city = buyer_data.listing(ids[0])["city_slug"] if ids and buyer_data.listing(ids[0]) else ""
    return {"version": 1, "city_slug": city, "listing_ids": [r["id"] for r in results], "criteria": criteria,
            "evidence": evidence_all, "results": results, "facts": facts}
