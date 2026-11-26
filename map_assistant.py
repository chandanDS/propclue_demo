"""Answers for the map's "Ask PropClue" box.

The answers come from rules over PropClue's area figures, not a language model. The box takes
typed or spoken questions such as "cheapest areas near my office" or "tell me about Whitefield",
and returns a short reply plus what the map should do: switch the colouring, open an area, or
number the areas it names.
"""
from __future__ import annotations

import difflib
import re

from map_pins import distance_km

METRICS = {
    "price": {"label": "Price", "field": "price_psf", "title": "Apartment price per sq ft"},
    "livability": {"label": "Livability", "field": "lifestyle", "title": "Livability score, out of 10"},
    "connectivity": {"label": "Connectivity", "field": "connectivity", "title": "Connectivity score, out of 10"},
}

_PRICE = ("cheap", "afford", "budget", "price", "cost", "expensive", "premium", "luxury", "psf", "per sq", "rate", "under", "below")
_LIVE = ("livab", "lifestyle", "family", "families", "kids", "school", "park", "live", "peaceful", "green")
_CONNECT = ("connect", "metro", "commute", "transport", "traffic", "travel", "airport", "station")
_SAFE = ("safe", "safety", "crime", "secure")
_WORK = ("work", "office", "job", "workplace")
_HOME = ("my home", "near home", "from home", "home pin", "my house", "my place", "parents")
_NEAR = ("near", "close", "closest", "around", "nearby", "within", "commute")
# Words that ask for a list of areas. Without them, a question that names an area is about it.
_RANKING = ("best", "top", "cheapest", "cheaper", "most", "least", "which", "where", "areas", "rank", "list",
            "affordable", "safest", "under", "below")

EXAMPLES = "Try \"cheapest areas here\", \"best connected areas near my office\" or \"tell me about Whitefield\"."


def _num(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number


def _has(text: str, words) -> bool:
    return any(w in text for w in words)


def _rupees(value: float) -> str:
    return f"₹{value:,.0f}"


def _spoken(text: str) -> str:
    """Text for the speech engine, which reads "₹6,200" badly."""
    return re.sub(r"₹([\d,]+)", lambda m: m.group(1) + " rupees", text).replace("/ 10", "out of 10")


def _figure(area: dict, metric: str) -> str:
    value = _num(area.get(METRICS[metric]["field"]))
    if value is None:
        return "not available"
    return f"{_rupees(value)} per sq ft" if metric == "price" else f"{value:.1f} / 10"


def _named_area(text: str, areas: list[dict]) -> dict | None:
    names = {a["name"].casefold(): a for a in areas}
    contained = sorted((n for n in names if len(n) > 3 and re.search(r"\b" + re.escape(n) + r"\b", text)), key=len, reverse=True)
    if contained:
        return names[contained[0]]
    about = re.search(r"(?:about|in|at|of)\s+([a-z][a-z .'-]{2,40})$", text)
    if about:
        close = difflib.get_close_matches(about.group(1).strip(), list(names), n=1, cutoff=0.8)
        if close:
            return names[close[0]]
    return None


def _budget(text: str) -> float | None:
    match = re.search(r"(?:under|below|less than|max(?:imum)?|upto|up to|within)\s*₹?\s*([\d,]+(?:\.\d+)?)\s*(k)?", text)
    if not match:
        return None
    value = float(match.group(1).replace(",", ""))
    if match.group(2):
        value *= 1000
    return value if value >= 1000 else None  # A per-sq-ft figure, not a crore amount.


def answer(question: str, areas: list[dict], pins: list[dict], metric: str, scope_name: str) -> dict:
    """Return {"text", "speech", "metric", "focus", "ranked"} for one question.

    `areas` are the areas in the active work area, each with name, slug, lat, lon and figures.
    `focus` is an area slug to open. `ranked` lists area slugs to number on the map, best first.
    """
    text = " ".join(str(question or "").casefold().split())
    reply = {"metric": None, "focus": None, "ranked": []}
    if not text:
        return {**reply, "text": EXAMPLES, "speech": _spoken(EXAMPLES)}

    wants = "price" if _has(text, _PRICE) else "livability" if _has(text, _LIVE) else \
        "connectivity" if _has(text, _CONNECT) else None
    safety = _has(text, _SAFE)
    anchor = None
    if _has(text, _WORK) or _has(text, _HOME):
        kind = "work" if _has(text, _WORK) else "home"
        anchor = next((p for p in pins if p["kind"] == kind), None)
        if anchor is None:
            msg = (f"You haven't dropped a {kind} pin yet. Use the {kind.capitalize()} pin button on the map, "
                   "then ask again.")
            return {**reply, "text": msg, "speech": _spoken(msg)}

    named = _named_area(text, areas)
    if named and not anchor and not ((wants or safety) and _has(text, _RANKING)):
        # "How is Whitefield for families?" is about Whitefield: open it, lead with what was asked.
        parts = [f"livability {_figure(named, 'livability')}", f"connectivity {_figure(named, 'connectivity')}",
                 f"apartments {_figure(named, 'price')}"]
        lead = {"livability": 0, "connectivity": 1, "price": 2}.get(wants or "")
        if lead:
            parts.insert(0, parts.pop(lead))
        safe = _num(named.get("safety"))
        if safe is not None:
            parts.append(f"safety {safe:.1f} / 10")
        for pin in pins[:2]:
            if _num(named.get("lat")) is not None:
                parts.append(f"{distance_km(pin['lat'], pin['lon'], named['lat'], named['lon']):.1f} km from {pin['label']}")
        msg = f"{named['name']}: " + ", ".join(parts) + ". I've opened it on the map."
        return {**reply, "focus": named["slug"], "text": msg, "speech": _spoken(msg)}

    if not (wants or safety or anchor):
        msg = "I can rank areas by price, livability, connectivity or safety, near your pins too. " + EXAMPLES
        return {**reply, "text": msg, "speech": _spoken(msg)}

    metric_used = wants or metric
    field = "safety" if safety and not wants else METRICS[metric_used]["field"]
    pool = [a for a in areas if _num(a.get(field)) is not None]
    cap = _budget(text) if field == "price_psf" else None
    if cap:
        pool = [a for a in pool if _num(a["price_psf"]) <= cap]
    near_note = ""
    if anchor:
        located = [a for a in pool if _num(a.get("lat")) is not None]
        for a in located:
            a["_km"] = distance_km(anchor["lat"], anchor["lon"], a["lat"], a["lon"])
        located.sort(key=lambda a: a["_km"])
        pool = located[:8]
        near_note = f" within reach of {anchor['label']}"
    if not pool:
        msg = f"No areas in {scope_name} have that figure yet" + (" under that budget" if cap else "") + ". Try another measure."
        return {**reply, "metric": wants, "text": msg, "speech": _spoken(msg)}

    descending = not (field == "price_psf" and not _has(text, ("expensive", "premium", "luxury", "highest")))
    pool.sort(key=lambda a: _num(a[field]), reverse=descending)
    top = pool[:3]

    def describe(a):
        value = _num(a[field])
        figure = f"{_rupees(value)} per sq ft" if field == "price_psf" else f"{value:.1f} / 10"
        far = f", {a['_km']:.1f} km away" if anchor else ""
        return f"{a['name']} ({figure}{far})"

    what = {"price_psf": "Most expensive" if descending else "Most affordable", "lifestyle": "Best for livability",
            "connectivity": "Best connected", "safety": "Safest"}[field]
    msg = f"{what} areas{near_note} in {scope_name}: " + "; ".join(describe(a) for a in top) + ". They're numbered on the map."
    if cap:
        msg = msg.replace(" areas", f" areas under {_rupees(cap)} per sq ft", 1)
    return {**reply, "metric": wants, "ranked": [a["slug"] for a in top], "text": msg, "speech": _spoken(msg)}
