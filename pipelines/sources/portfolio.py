"""Builder listings from the Portfolio editor (T87), read from the app's workflow database."""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

from sqlalchemy import create_engine, text

from ..runner import Fact, Mapping, Output, Source


@lru_cache(maxsize=1)
def _engine():
    url = os.environ.get("DATABASE_URL")
    if not url:
        url = f"sqlite:///{Path(__file__).resolve().parents[2] / 'data' / 'propclue_demo.db'}"
    return create_engine(url, pool_pre_ping=True)


def _fetch(_params: dict) -> tuple[bytes, str]:
    with _engine().connect() as conn:
        exists = True
        try:
            rows = [dict(row._mapping) for row in conn.execute(text(
                "SELECT id, builder_id, listing_id, name, status, data_json, updated_at "
                "FROM portfolio_listings ORDER BY id"))]
        except Exception:
            exists, rows = False, []
    return json.dumps({"table_exists": exists, "rows": rows}, default=str, sort_keys=True).encode(), "json"


FIELDS = [
    ("type", "project_type", None), ("stage", "status", None), ("rera", "rera_number", None),
    ("units_total", "units", None), ("possession", "possession_date", None), ("locality", "locality", None),
    ("land_acres", "land_area_acres", None), ("floors", "floors", None), ("towers", "towers", None),
    ("amenities", "amenities", None), ("banks", "approved_banks", None),
]


def _to_schema(rows: list[dict], _params: dict) -> Output:
    out = Output()
    for row in rows:
        if not row.get("listing_id"):
            continue
        pid = f"listing-{row['listing_id']}"
        data = row.get("data_json") or {}
        data = data if isinstance(data, dict) else json.loads(data)
        out.facts.append(Fact("project", pid, "name", data.get("name") or row.get("name"), "builder"))
        for key, field, unit in FIELDS:
            value = data.get(key)
            if value not in (None, "", []):
                out.facts.append(Fact("project", pid, field, value, "builder", unit))
        units = [u for u in data.get("units") or [] if isinstance(u, dict)]
        if units:
            out.facts.append(Fact("project", pid, "configurations",
                                  sorted({str(u.get("Configuration")) for u in units if u.get("Configuration")}),
                                  "builder"))
            prices = [float(u["Price from (\u20b9 L)"]) * 100000 for u in units
                      if isinstance(u.get("Price from (\u20b9 L)"), (int, float))]
            if prices and data.get("show_price", True):
                out.facts.append(Fact("project", pid, "price_min", min(prices), "builder", "INR"))
    return out


PORTFOLIO = Source(
    id="portfolio_listings", name="Builder portfolio editor", owner="Builders on PropClue",
    url="App database, portfolio_listings", licence="Ours, supplied by the builder",
    access="App database", levels="Project", cycle_hours=1, status="active",
    notes="Builder-supplied values. Buyers see them only after review (T93), which is not built yet.",
    maps=[Mapping("data_json.name", "project.name", "As the builder typed it"),
          Mapping("data_json.units[].Price from", "project.price_min", "Lowest unit price, lakh to rupees")]
    + [Mapping(f"data_json.{key}", f"project.{field}", "As the builder typed it") for key, field, _ in FIELDS]
    + [Mapping("data_json.units[].Configuration", "project.configurations", "Distinct unit types")],
    fetch=_fetch, parse=lambda payload, _p: json.loads(payload)["rows"],
    check=lambda row: None if row.get("listing_id") else "not linked to a catalogue project",
    to_schema=_to_schema)
