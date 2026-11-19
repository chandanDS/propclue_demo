"""Compare up to three areas side by side.

The layout follows the old PropClue compare page: a matrix with one column per area and
"Add area" slots. The data goes further. Rows come from the area_dna documents and the
listing catalogue, grouped into sections, and each row marks the best and weakest value
for a buyer in colour.
"""
from __future__ import annotations

import html
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pandas as pd
import streamlit as st

MAX_AREAS = 3
GRADE_ORDER = {"A+": 6, "A": 5, "A-": 4, "B+": 3, "B": 2, "B-": 1, "C": 0}
LEVEL_ORDER = {"very low": 0, "low": 1, "moderate": 2, "medium": 2, "high": 3, "very high": 4}


def _get(doc: dict, path: str) -> Any:
    value: Any = doc
    for part in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(number) else number


def _level(value: Any) -> float | None:
    """Turn 'low', 'Moderate to High (Road noise)' and similar into an order for flood or crime risk."""
    if not isinstance(value, str):
        return None
    text = value.strip().casefold()
    for label, rank in sorted(LEVEL_ORDER.items(), key=lambda item: -len(item[0])):
        if text.startswith(label):
            return float(rank)
    return None


@dataclass(frozen=True)
class Row:
    label: str
    read: Callable[[dict], Any]
    fmt: Callable[[Any], str]
    better: str | None = None  # "high", "low" or None when neither direction is better
    rank: Callable[[Any], float | None] = _number
    hint: str = ""


def _score(value: Any) -> str:
    number = _number(value)
    return f"{number:.1f}" if number is not None else ""


def _money(value: Any) -> str:
    number = _number(value)
    return f"₹{number:,.0f}" if number is not None else ""


def _pct(value: Any, signed: bool = False) -> str:
    number = _number(value)
    if number is None:
        return ""
    return f"{number:+.1f}%" if signed else f"{number:.1f}%"


def _km(value: Any) -> str:
    number = _number(value)
    return f"{number:.1f} km" if number is not None else ""


def _count(value: Any) -> str:
    number = _number(value)
    return f"{number:,.0f}" if number is not None else ""


def _text(value: Any) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return ", ".join(str(item) for item in value[:3])
    return str(value)


def _score_row(label: str, dna_key: str, locality_key: str) -> Row:
    def read(area: dict) -> Any:
        value = _get(area["doc"], f"composite_scores.{dna_key}")
        return value if _number(value) is not None else area["locality"].get(locality_key)
    return Row(label, read, _score, "high")


SECTIONS: list[tuple[str, list[Row]]] = [
    ("PropClue scores, out of 10", [
        _score_row("Overall", "overall", "composite_score"),
        _score_row("Connectivity", "connectivity", "connectivity_score"),
        _score_row("Amenities", "amenities", "amenities_score"),
        _score_row("Lifestyle", "lifestyle", "lifestyle_score"),
        _score_row("Economy and jobs", "economics", "economics_score"),
        _score_row("Social", "social", "social_score"),
        _score_row("Future potential", "future_potential", "future_score"),
    ]),
    ("Prices and rent", [
        Row("Apartment price per sq ft", lambda a: _get(a["doc"], "real_estate.avg_sale_psf_apartment"), _money, "low",
            hint="Lower is better value"),
        Row("Price change, last 6 months", lambda a: _get(a["doc"], "real_estate.price_trend_pct_6m"),
            lambda v: _pct(v, signed=True), "high"),
        Row("Rental yield", lambda a: _get(a["doc"], "real_estate.rental_yield"), _pct, "high"),
        Row("2 BHK monthly rent", lambda a: _get(a["doc"], "real_estate.avg_rent_2bhk_inr"), _money),
        Row("Projects listed on PropClue", lambda a: a["listing_count"], _count, "high"),
        Row("Active RERA projects", lambda a: _get(a["doc"], "real_estate.active_rera_projects"), _count),
    ]),
    ("Getting around", [
        Row("Nearest metro", lambda a: _get(a["doc"], "connectivity.nearest_metro_station"), _text),
        Row("Distance to metro", lambda a: _get(a["doc"], "connectivity.nearest_metro_distance_km"), _km, "low"),
        Row("Distance to airport", lambda a: _get(a["doc"], "connectivity.airport_distance_km"), _km, "low"),
        Row("Peak-hour road speed", lambda a: _get(a["doc"], "connectivity.avg_peak_speed_kmph"),
            lambda v: f"{_count(v)} km/h" if _count(v) else "", "high"),
        Row("Road quality, out of 10", lambda a: _get(a["doc"], "connectivity.road_quality_score"), _score, "high"),
    ]),
    ("Living here", [
        Row("Safety, out of 10", lambda a: _get(a["doc"], "social_signals.safety_score"), _score, "high"),
        Row("Walkability, out of 10", lambda a: _get(a["doc"], "social_signals.walkability_score"), _score, "high"),
        Row("Air quality index", lambda a: _get(a["doc"], "social_signals.air_quality_index_avg"), _count, "low",
            hint="Lower is cleaner air"),
        Row("Green cover", lambda a: _get(a["doc"], "social_signals.green_cover_pct"), _pct, "high"),
        Row("Flood risk", lambda a: _get(a["doc"], "infrastructure.flood_risk"), lambda v: _text(v).capitalize(), "low",
            rank=_level),
        Row("Water supply", lambda a: _get(a["doc"], "infrastructure.water_reliability"), _text),
        Row("Gated communities", lambda a: _get(a["doc"], "social_signals.gated_communities_count"), _count),
    ]),
    ("Who lives here", [
        Row("Income level", lambda a: _get(a["doc"], "demography.income_tier"), _text),
        Row("Most common age group", lambda a: _get(a["doc"], "demography.dominant_age_group"), _text),
        Row("Households renting", lambda a: _get(a["doc"], "demography.renter_ratio_pct"), _pct),
    ]),
    ("Future", [
        Row("Expected price growth, 3 years", lambda a: _get(a["doc"], "future_potential.appreciation_forecast_pct_3yr"),
            _pct, "high"),
        Row("Investment grade", lambda a: _get(a["doc"], "gap_analysis.overall_investment_grade"), _text, "high",
            rank=lambda v: float(GRADE_ORDER[v]) if v in GRADE_ORDER else None),
        Row("Upcoming IT parks", lambda a: _get(a["doc"], "future_potential.upcoming_it_parks_count"), _count, "high"),
        Row("Metro planned", lambda a: _get(a["doc"], "future_potential.metro_planned"), _text),
        Row("New launches, last 12 months", lambda a: _get(a["doc"], "future_potential.new_project_launches_last_12m"), _count),
    ]),
]


def compare_rows(areas: list[dict]) -> list[tuple[str, list[dict]]]:
    """Return each section's rows as {label, hint, cells: [{text, mark}]}, mark in best/worst/None."""
    sections = []
    for title, rows in SECTIONS:
        built = []
        for row in rows:
            raw = [row.read(area) for area in areas]
            texts = [row.fmt(value) for value in raw]
            if not any(texts):
                continue
            marks: list[str | None] = [None] * len(areas)
            ranks = [row.rank(value) for value in raw]
            known = [rank for rank in ranks if rank is not None]
            if row.better and len(known) >= 2 and max(known) != min(known):
                best = max(known) if row.better == "high" else min(known)
                worst = min(known) if row.better == "high" else max(known)
                marks = ["best" if rank == best else "worst" if rank == worst else None for rank in ranks]
            built.append({"label": row.label, "hint": row.hint,
                          "cells": [{"text": text or "Not available", "mark": mark, "missing": not text}
                                    for text, mark in zip(texts, marks)]})
        if built:
            sections.append((title, built))
    return sections


def source_label(doc: dict) -> str:
    sources = _get(doc, "meta.data_sources") or []
    updated = _get(doc, "meta.last_updated")
    label = "AI-generated estimate" if "ai_generated" in sources else (", ".join(sources) or "Source not recorded")
    return f"{label} · {updated}" if updated else label


COMPARE_CSS = """
<style>
.pc-compare-wrap{overflow-x:auto;border:1px solid #eef0f3;border-radius:24px;background:#fff;box-shadow:0 20px 40px #e5e7eb66}
.pc-compare{width:100%;border-collapse:separate;border-spacing:0;min-width:640px;table-layout:fixed}
.pc-compare th,.pc-compare td{padding:.85rem 1rem;text-align:center;border-left:1px solid #f1f3f5;vertical-align:middle}
.pc-compare th:first-child,.pc-compare td:first-child{position:sticky;left:0;z-index:1;background:#fff;text-align:left;border-left:0;
  width:28%;min-width:170px}
.pc-compare thead th{padding:1.4rem 1rem;border-bottom:1px solid #f1f3f5}
.pc-compare thead th:first-child span{font-size:10px;font-weight:900;letter-spacing:.14em;color:#9ca3af;text-transform:uppercase}
.pc-area-pin{display:flex;align-items:center;justify-content:center;width:44px;height:44px;margin:0 auto .6rem;border-radius:16px;
  background:#f9fafb;border:1px solid #f1f3f5;font-size:1.2rem}
.pc-area-name{font-size:1.05rem;font-weight:900;letter-spacing:-.02em;color:#111827}
.pc-area-source{font-size:.68rem;color:#9ca3af;margin-top:.2rem}
.pc-area-empty{opacity:.45}.pc-area-empty .pc-area-pin{border:2px dashed #9ca3af;background:none;color:#9ca3af;font-weight:300}
.pc-area-empty .pc-area-name{font-size:10px;font-weight:900;letter-spacing:.14em;text-transform:uppercase;color:#9ca3af}
.pc-compare tr.pc-section td{background:#f9fafb;font-size:10px;font-weight:900;letter-spacing:.14em;text-transform:uppercase;
  color:#1D9E75;padding:.6rem 1rem;text-align:left;border-left:0;border-top:1px solid #f1f3f5}
.pc-compare tr.pc-section td:first-child{background:#f9fafb}
.pc-compare tbody tr:not(.pc-section):hover td{background:#f4fbf8}
.pc-row-label{font-size:.82rem;font-weight:800;color:#374151}
.pc-row-hint{display:block;font-size:.68rem;font-weight:500;color:#9ca3af;margin-top:.1rem}
.pc-cell{display:inline-flex;align-items:center;gap:.35rem;padding:.3rem .6rem;border-radius:10px;font-size:.92rem;font-weight:800;color:#111827}
.pc-cell.best{background:#e7f7f0;color:#0f7a5c}.pc-cell.worst{background:#fdf1ef;color:#b4413c}
.pc-cell.missing{font-size:.75rem;font-weight:600;color:#c4c9d0}
.pc-cell.best::after{content:"Best";font-size:9px;font-weight:900;letter-spacing:.08em;text-transform:uppercase;
  background:#1D9E75;color:#fff;border-radius:6px;padding:.1rem .3rem}
.pc-compare-legend{display:flex;flex-wrap:wrap;gap:1rem;font-size:.78rem;color:#6b7280;margin:.75rem .25rem 0}
.pc-compare-legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:.35rem;vertical-align:-1px}
@media (max-width:720px){
  .pc-compare{min-width:0}.pc-compare-wrap{border-radius:18px}
  .pc-compare th,.pc-compare td{padding:.5rem .25rem}
  .pc-compare th:first-child,.pc-compare td:first-child{width:31%;min-width:0;position:static;padding-left:.6rem}
  .pc-area-pin,.pc-area-source,.pc-row-hint{display:none}
  .pc-area-name{font-size:.78rem;letter-spacing:-.01em}.pc-compare thead th{padding:.8rem .25rem}
  .pc-compare thead th:first-child span{font-size:8px;letter-spacing:.1em}
  .pc-row-label{font-size:.72rem}.pc-cell{font-size:.76rem;padding:.2rem .35rem;gap:.2rem}
  .pc-cell.best::after{content:"";width:6px;height:6px;padding:0;border-radius:50%}
  .pc-cell.missing{font-size:.62rem}
  .pc-compare tr.pc-section td{padding:.5rem .6rem}
}
</style>
"""


def compare_table_html(areas: list[dict]) -> str:
    head = ["<th><span>Comparison matrix</span></th>"]
    for index in range(MAX_AREAS):
        if index < len(areas):
            area = areas[index]
            head.append(f"<th><div class='pc-area-pin'>📍</div><div class='pc-area-name'>{html.escape(area['name'])}</div>"
                        f"<div class='pc-area-source'>{html.escape(source_label(area['doc']))}</div></th>")
        else:
            head.append("<th class='pc-area-empty'><div class='pc-area-pin'>+</div><div class='pc-area-name'>Add area</div></th>")
    body = []
    columns = MAX_AREAS + 1
    for title, rows in compare_rows(areas):
        body.append(f"<tr class='pc-section'><td colspan='{columns}'>{html.escape(title)}</td></tr>")
        for row in rows:
            hint = f"<span class='pc-row-hint'>{html.escape(row['hint'])}</span>" if row["hint"] else ""
            cells = [f"<td><span class='pc-row-label'>{html.escape(row['label'])}</span>{hint}</td>"]
            for cell in row["cells"]:
                classes = " ".join(filter(None, ["pc-cell", cell["mark"], "missing" if cell["missing"] else None]))
                cells.append(f"<td><span class='{classes}'>{html.escape(cell['text'])}</span></td>")
            cells += ["<td></td>"] * (MAX_AREAS - len(row["cells"]))
            body.append("<tr>" + "".join(cells) + "</tr>")
    return (COMPARE_CSS + "<div class='pc-compare-wrap'><table class='pc-compare'><thead><tr>" + "".join(head)
            + "</tr></thead><tbody>" + "".join(body) + "</tbody></table></div>"
            + "<div class='pc-compare-legend'><span><i style='background:#e7f7f0;border:1px solid #1D9E75'></i>Better for a buyer</span>"
            + "<span><i style='background:#fdf1ef;border:1px solid #e8a49c'></i>Weakest of the areas</span>"
            + "<span>Grey means the value isn't available.</span></div>")


def render_compare(localities: pd.DataFrame, listings: pd.DataFrame, load_doc: Callable[[str, str], dict | None],
                   on_save: Callable[[list[str]], None] | None = None) -> None:
    """Draw the compare page for one market."""
    names = dict(zip(localities["slug"].astype(str), localities["name"].astype(str)))
    options = sorted(names, key=lambda slug: names[slug].casefold())
    state_key = "compare-areas"
    st.session_state[state_key] = [slug for slug in st.session_state.get(state_key, []) if slug in names]
    for slug in st.session_state.pop("compare_add_areas", []):
        if slug in names and slug not in st.session_state[state_key] and len(st.session_state[state_key]) < MAX_AREAS:
            st.session_state[state_key].append(slug)

    selected = st.multiselect("Areas to compare", options, key=state_key, max_selections=MAX_AREAS,
                              format_func=lambda slug: names[slug], placeholder="Add an area, e.g. Whitefield",
                              label_visibility="collapsed")
    if not selected:
        with st.container(border=True, key="compare-empty"):
            st.html("<div style='text-align:center;padding:2.5rem 1rem 1rem'><div style='font-size:2.2rem'>⚖️</div>"
                    "<h3 style='margin:.6rem 0 .3rem;font-weight:900;letter-spacing:-.02em;color:#111827'>No areas to compare yet</h3>"
                    "<p style='color:#6b7280;max-width:440px;margin:0 auto'>Add up to three areas above to see them side by side. "
                    "Or try three popular areas.</p></div>")
            popular = [slug for slug in options if names[slug] in {"Whitefield", "HSR Layout", "Koramangala"}][:3]
            if len(popular) >= 2:
                with st.container(horizontal=True, horizontal_alignment="center"):
                    if st.button("Try " + ", ".join(names[slug] for slug in popular[:-1]) + " and " + names[popular[-1]], type="primary"):
                        st.session_state["compare_add_areas"] = popular
                        st.rerun()
        return

    counts = listings["locality_match_slug"].dropna().astype(str).value_counts().to_dict() if "locality_match_slug" in listings else {}
    areas = []
    for slug in selected:
        locality = localities.loc[localities["slug"].astype(str) == slug].iloc[0].to_dict()
        try:
            doc = load_doc(slug, str(locality.get("mongodb_id") or "")) or {}
        except Exception:
            doc = {}
        areas.append({"slug": slug, "name": names[slug], "locality": locality, "doc": doc,
                      "listing_count": counts.get(slug, 0)})
    st.html(compare_table_html(areas))
    if on_save and len(selected) >= 2:
        with st.container(horizontal=True, horizontal_alignment="right"):
            if st.button("Save this comparison", icon=":material/bookmark_add:", key="compare-save"):
                on_save(selected)
                st.toast("Saved. Find it in your profile.", icon=":material/check:")
    st.caption("Most area figures are AI-generated estimates from PropClue's research data. "
               "Check prices, approvals and risks with official sources before you decide.")

