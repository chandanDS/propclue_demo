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
                "SELECT p.id, p.builder_id, p.listing_id, p.name, p.status, r.data_json, r.reviewed_at AS updated_at "
                "FROM portfolio_listings p JOIN listing_publications v ON v.listing_id = p.id "
                "JOIN listing_revisions r ON r.id = v.approved_revision_id "
                "WHERE v.visible = true AND r.status = 'approved' ORDER BY r.reviewed_at, p.id"))]
            controls = {r.public_id: dict(r._mapping) for r in conn.execute(text("SELECT public_id, show_price, take_visits, take_enquiries FROM listing_buyer_controls"))}
            for row in rows:
                data = json.loads(row["data_json"])
                data.update({k: v for k, v in controls.get(row["listing_id"] if row["listing_id"] else -row["id"], {}).items() if k != "public_id"})
                if not data.get("show_price", True):
                    data["units"] = [{k: v for k, v in u.items() if k != "Price from (₹ L)"} for u in data.get("units", [])]
                row["data_json"] = json.dumps(data)
        except Exception:
            exists, rows = False, []
    rows = list({r["listing_id"] if r["listing_id"] else -r["id"]: r for r in rows}.values())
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
    notes="Only the last staff-approved revision of each visible listing is read. Draft and pending edits are excluded.",
    maps=[Mapping("data_json.name", "project.name", "As the builder typed it"),
          Mapping("data_json.units[].Price from", "project.price_min", "Lowest unit price, lakh to rupees")]
    + [Mapping(f"data_json.{key}", f"project.{field}", "As the builder typed it") for key, field, _ in FIELDS]
    + [Mapping("data_json.units[].Configuration", "project.configurations", "Distinct unit types")],
    fetch=_fetch, parse=lambda payload, _p: json.loads(payload)["rows"],
    check=lambda row: None if row.get("listing_id") else "not linked to a catalogue project",
    to_schema=_to_schema)
