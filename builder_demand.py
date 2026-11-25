"""Buyer demand for builders: where interest comes from, who the buyers are and what they want.

Two sources feed it. Real requests from the Enquiries board count as enquiries and site visits, with
the buyer's stated budget, size and timeline. On top sits a sample of buyer interest (searches, saved
projects, enquiries, visits) spread across areas by each area's price and scores, so the demo has
something to show. The page labels the sample as such.
"""
from __future__ import annotations

import hashlib
from collections import Counter

import pandas as pd
import streamlit as st

import enquiries as enq
import workarea as wa

BUDGETS = ["Under ₹75 L", "₹75 L to ₹1.5 Cr", "₹1.5 Cr to ₹3 Cr", "Over ₹3 Cr"]
SIZES = ["1 BHK", "2 BHK", "3 BHK", "4 BHK+"]
TIMELINES = ["Ready now", "Within 6 months", "6 to 12 months", "Just exploring"]
BUYER_TYPES = ["First home", "Upgrading", "Investor", "NRI"]
AGES = ["25 to 34", "35 to 44", "45 to 54", "55+"]
HOUSEHOLDS = ["Single", "Couple", "Family with kids", "Joint family"]
PRIORITIES = ["Near metro", "Good schools", "Gated community", "Close to office", "Green spaces", "Rental income",
              "Low maintenance", "Hospitals nearby"]
SIGNALS = {"Searched": 0.58, "Saved": 0.24, "Enquired": 0.12, "Visited": 0.06}

METRICS = {
    "interest": {"label": "Buyer interest", "field": "d_interest", "title": "Buyers interested", "agg": "sum", "fmt": "count", "ramp": "heat"},
    "enquiries": {"label": "Enquiries", "field": "d_enquiries", "title": "Enquiries and visits", "agg": "sum", "fmt": "count", "ramp": "heat"},
    "visits": {"label": "Site visits", "field": "d_visits", "title": "Site visits", "agg": "sum", "fmt": "count", "ramp": "heat"},
    "budget": {"label": "Average budget", "field": "d_budget", "title": "Average budget", "agg": "mean", "fmt": "crore", "ramp": "blue"},
}
FILTERS = [("Budget", "dm-budget", BUDGETS), ("Size", "dm-size", SIZES), ("Buyer type", "dm-type", BUYER_TYPES),
           ("Age", "dm-age", AGES), ("Household", "dm-household", HOUSEHOLDS), ("Timeline", "dm-timeline", TIMELINES)]
_BUDGET_MID = {BUDGETS[0]: 6.0e6, BUDGETS[1]: 1.1e7, BUDGETS[2]: 2.2e7, BUDGETS[3]: 4.0e7}


def _u(*parts) -> float:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def _pick(options: list[str], weights: list[float], r: float) -> str:
    total, acc = sum(weights), 0.0
    for option, weight in zip(options, weights):
        acc += weight / total
        if r <= acc:
            return option
    return options[-1]


@st.cache_data(show_spinner=False)
def sample_demand(areas: tuple[tuple[str, float | None, float | None, float | None], ...]) -> pd.DataFrame:
    """Sample buyer interest records. `areas` holds (slug, price per sq ft, livability, connectivity)."""
    rows = []
    for slug, psf, life, conn in areas:
        appeal = ((life or 6.5) + (conn or 6.5)) / 2
        afford = 1.4 - min(1.0, (psf or 9000) / 25000)
        count = int(6 + 34 * _u("n", slug) * appeal / 8 * afford + 18 * _u("hot", slug) ** 6)
        typical = (psf or 9000) * 1150
        for i in range(count):
            r = lambda tag: _u(slug, i, tag)  # noqa: E731
            budget_value = typical * (0.55 + 0.9 * r("budget"))
            budget = BUDGETS[0] if budget_value < 7.5e6 else BUDGETS[1] if budget_value < 1.5e7 else BUDGETS[2] if budget_value < 3e7 else BUDGETS[3]
            buyer = _pick(BUYER_TYPES, [40, 32, 20, 8], r("type"))
            household = _pick(HOUSEHOLDS, [14, 26, 46, 14] if buyer != "Investor" else [30, 30, 30, 10], r("home"))
            size = _pick(SIZES, [10, 45, 35, 10] if household != "Family with kids" else [2, 30, 52, 16], r("size"))
            wants = [p for p, w in zip(PRIORITIES, [
                0.55 if (conn or 0) >= 7.5 else 0.3, 0.75 if household == "Family with kids" else 0.2, 0.5, 0.45,
                0.4 if (life or 0) >= 7.5 else 0.25, 0.8 if buyer == "Investor" else 0.1, 0.3, 0.25]) if r(p) < w]
            rows.append({"slug": slug, "signal": _pick(list(SIGNALS), list(SIGNALS.values()), r("signal")),
                         "budget": budget, "budget_value": budget_value, "size": size,
                         "timeline": _pick(TIMELINES, [18, 34, 28, 20], r("time")), "buyer": buyer,
                         "age": _pick(AGES, [38, 34, 18, 10], r("age")), "household": household,
                         "wants": wants or ["Gated community"], "sample": True})
    return pd.DataFrame(rows)


def real_demand(db, listings: pd.DataFrame) -> pd.DataFrame:
    """Requests from the Enquiries board, placed in the area of the project they were about."""
    from sqlalchemy import select

    from database import User
    areas = dict(zip(listings["id"].astype(int), listings["locality_match_slug"])) if not listings.empty else {}
    rows = []
    for item in db.scalars(select(enq.CatalogEnquiry)).all():
        slug = areas.get(int(item.listing_id))
        if not isinstance(slug, str) or not slug:
            continue
        buyer = db.get(User, item.buyer_id)
        budget_value = float(((buyer.budget_min or 0) + (buyer.budget_max or 0)) / 2) if buyer else 1.2e7
        budget = BUDGETS[0] if budget_value < 7.5e6 else BUDGETS[1] if budget_value < 1.5e7 else BUDGETS[2] if budget_value < 3e7 else BUDGETS[3]
        size = buyer.configuration if buyer and buyer.configuration in SIZES else "2 BHK"
        rows.append({"slug": slug, "signal": "Visited" if item.kind == "visit" else "Enquired", "budget": budget,
                     "budget_value": budget_value, "size": size,
                     "timeline": next((t for t in TIMELINES if buyer and buyer.timeline and t.split()[0].lower() in buyer.timeline.lower()), "Within 6 months"),
                     "buyer": "Not shared", "age": "Not shared", "household": "Not shared",
                     "wants": ["Close to office"] if item.kind == "visit" else ["Good schools"], "sample": False})
    return pd.DataFrame(rows)


def sidebar_filters(side) -> None:
    side.caption("Filter the buyers behind the map.")
    for label, key, options in FILTERS:
        side.multiselect(label, options, key=key, placeholder="Everyone")


def current_filters() -> tuple:
    return tuple((key, tuple(sorted(st.session_state.get(key) or []))) for _, key, _ in FILTERS)


@st.cache_data(show_spinner=False, max_entries=64)
def demand_figures(areas: tuple, real: pd.DataFrame, filters: tuple) -> dict[str, dict]:
    """Per-area demand for one set of filters. Cached, so pills and repeat visits don't recompute it."""
    sample = sample_demand(areas)
    records = pd.concat([sample, real], ignore_index=True) if not real.empty else sample
    return figures(filtered(records, dict(filters)))


def filtered(records: pd.DataFrame, chosen_by_key: dict | None = None) -> pd.DataFrame:
    for label, key, options in FILTERS:
        chosen = list((chosen_by_key or {}).get(key, ())) if chosen_by_key is not None else (st.session_state.get(key) or [])
        if chosen and not records.empty:
            column = {"Budget": "budget", "Size": "size", "Buyer type": "buyer", "Age": "age",
                      "Household": "household", "Timeline": "timeline"}[label]
            records = records[records[column].isin(chosen)]
    return records


def figures(records: pd.DataFrame) -> dict[str, dict]:
    """Per-area demand figures for the map: counts plus the mix of who the buyers are."""
    out: dict[str, dict] = {}
    if records.empty:
        return out
    for slug, group in records.groupby("slug"):
        out[slug] = {
            "d_interest": len(group), "d_enquiries": int(group["signal"].isin(["Enquired", "Visited"]).sum()),
            "d_visits": int((group["signal"] == "Visited").sum()), "d_budget": float(group["budget_value"].mean()),
            "d_real": int((~group["sample"]).sum()),
            "d_sizes": dict(Counter(group["size"])), "d_budgets": dict(Counter(group["budget"])),
            "d_timelines": dict(Counter(group["timeline"])), "d_buyers": dict(Counter(group["buyer"])),
            "d_ages": dict(Counter(group["age"])), "d_households": dict(Counter(group["household"])),
            "d_wants": dict(Counter(w for ws in group["wants"] for w in ws)),
        }
    return out


def _mix(counts: dict, order: list[str], total: int, top: int | None = None) -> list[tuple[str, str]]:
    if not total:
        return []
    items = [(k, counts.get(k, 0)) for k in order if counts.get(k, 0)]
    if top:
        items = sorted(items, key=lambda kv: -kv[1])[:top]
    return [(k, f"{v / total:.0%} · {v:,}") for k, v in items]


def _merge(dicts: list[dict]) -> dict:
    total: Counter = Counter()
    for d in dicts:
        total.update(d or {})
    return dict(total)


def _sections(group: dict, area: dict | None = None) -> list:
    total = int(group.get("d_interest") or 0)
    if not total:
        return [("Buyer demand", [("Buyers interested", "None match your filters")])]
    budget = group.get("d_budget")
    sections = [
        ("Buyer demand", [("Buyers interested", f"{total:,}"), ("Enquiries and visits", f"{int(group.get('d_enquiries') or 0):,}"),
                          ("Site visits", f"{int(group.get('d_visits') or 0):,}"),
                          ("Average budget", f"₹{budget / 1e7:.2f} Cr" if budget else None),
                          ("Real requests on PropClue", f"{int(group.get('d_real') or 0):,}")]),
        ("What they want", _mix(group.get("d_wants") or {}, PRIORITIES, total, top=5)),
        ("Home size", _mix(group.get("d_sizes") or {}, SIZES, total)),
        ("Budget", _mix(group.get("d_budgets") or {}, BUDGETS, total)),
        ("When they'll buy", _mix(group.get("d_timelines") or {}, TIMELINES, total)),
        ("Who they are", _mix(group.get("d_buyers") or {}, BUYER_TYPES, total) + _mix(group.get("d_households") or {}, HOUSEHOLDS, total, top=2)
         + _mix(group.get("d_ages") or {}, AGES, total, top=2)),
    ]
    if area is not None:
        sections.append(("The area", [("Apartment price", f"₹{wa._number(area.get('price_psf')):,.0f} / sq ft" if wa._number(area.get("price_psf")) else None),
                                       ("Livability", f"{wa._number(area.get('lifestyle')):.1f} / 10" if wa._number(area.get("lifestyle")) else None),
                                       ("Connectivity", f"{wa._number(area.get('connectivity')):.1f} / 10" if wa._number(area.get("connectivity")) else None)]))
    return [(title, rows) for title, rows in sections if rows]


def area_sections(area: dict) -> list:
    return _sections(area, area)


def region_sections(areas: list[dict], child_label: str) -> list:
    with_demand = [a for a in areas if a.get("d_interest")]
    total = sum(int(a.get("d_interest") or 0) for a in with_demand)
    budgets = [a["d_budget"] * a["d_interest"] for a in with_demand if a.get("d_budget")]
    group = {"d_interest": total, "d_enquiries": sum(int(a.get("d_enquiries") or 0) for a in with_demand),
             "d_visits": sum(int(a.get("d_visits") or 0) for a in with_demand),
             "d_real": sum(int(a.get("d_real") or 0) for a in with_demand),
             "d_budget": (sum(budgets) / total) if total and budgets else None}
    for key in ("d_wants", "d_sizes", "d_budgets", "d_timelines", "d_buyers", "d_households", "d_ages"):
        group[key] = _merge([a.get(key) for a in with_demand])
    hottest = sorted(with_demand, key=lambda a: -int(a.get("d_interest") or 0))[:3]
    sections = _sections(group)
    if hottest:
        sections.insert(1, ("Hottest areas", [(a["name"], f"{int(a['d_interest']):,} buyers") for a in hottest]))
    return sections
