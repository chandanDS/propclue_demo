"""T100: consented, distinct-buyer demand. No personal data in public aggregates.

Only API actions are recorded, not demo seeds or historical inferred preferences.
A fixed daily window, per-cell suppression and bands reduce differencing risk.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, delete, func
from database import BuyerAreaActivity, ConsentRecord, User
from project_access import demo_mode

KINDS = ("searches", "saves", "enquiries", "visits")


def minimum():
    try:
        return max(5, int(os.getenv("PROPCLUE_DEMAND_MIN_BUYERS", "10")))
    except ValueError:
        return 10


def eligible(session, user):
    if not user or user.role != "buyer" or user.email.casefold().endswith("@propclue.test"):
        return False
    consent = session.scalar(select(ConsentRecord).where(
        ConsentRecord.user_id == user.id, ConsentRecord.purpose == "analytics"
    ).order_by(ConsentRecord.recorded_at.desc(), ConsentRecord.id.desc()).limit(1))
    return bool(consent and consent.granted)


def record(session, user, city, area, kind, *, now=None):
    """Flush within caller's transaction, deduplicated even across concurrent requests."""
    if demo_mode() or not city or not area or kind not in KINDS or not eligible(session, user):
        return False
    day = (now or datetime.now(timezone.utc)).date()
    values = dict(user_id=user.id, city_slug=city, area_slug=area, kind=kind, day=day)
    # Native upsert prevents concurrent tabs from breaking the business transaction.
    dialect = session.get_bind().dialect.name
    if dialect in {"sqlite", "postgresql"}:
        if dialect == "sqlite":
            from sqlalchemy.dialects.sqlite import insert
        else:
            from sqlalchemy.dialects.postgresql import insert
        session.execute(insert(BuyerAreaActivity).values(**values).on_conflict_do_nothing())
    else:
        raise RuntimeError("Demand activity requires SQLite or PostgreSQL")
    session.execute(delete(BuyerAreaActivity).where(BuyerAreaActivity.day < day - timedelta(days=90)))
    return True


def record_listing(session, user, item, kind):
    # buyer_data flags approximate area matches; those must not become measured locations.
    if not item.get("area_note"):
        return record(session, user, item.get("city_slug"), item.get("area_slug"), kind)
    return False


def search_areas(data, city, areas, query):
    """Use explicit filters or exact area/project names, never broad result impressions."""
    selected = set()
    needle = query.strip().casefold()
    for slug, area in data["areas"].items():
        if city and area.get("city_slug") != city:
            continue
        if slug in areas or (needle and needle == str(area.get("name", "")).casefold()):
            selected.add((area.get("city_slug"), slug))
    for item in data["items"]:
        if city and item.get("city_slug") != city:
            continue
        if item.get("locality_slug") in areas or (needle and needle == item["name"].casefold()):
            if item.get("area_slug") and not item.get("area_note"):
                selected.add((item["city_slug"], item["area_slug"]))
    return selected


def band(count, k):
    if count < k:
        return None
    low = count // k * k
    return {"min": low, "max": low + k - 1, "label": f"{low}–{low + k - 1}"}


def aggregate(session, market, slugs, *, today=None):
    end = today or datetime.now(timezone.utc).date()
    start = end - timedelta(days=30)
    k = minimum()
    groups = {}
    latest = select(ConsentRecord.user_id.label("uid"), ConsentRecord.granted.label("granted"),
        func.row_number().over(partition_by=ConsentRecord.user_id,
            order_by=(ConsentRecord.recorded_at.desc(), ConsentRecord.id.desc())).label("rank")
    ).where(ConsentRecord.purpose == "analytics").subquery()
    rows = session.scalars(select(BuyerAreaActivity).join(User, User.id == BuyerAreaActivity.user_id)
        .join(latest, latest.c.uid == User.id).where(
        latest.c.rank == 1, latest.c.granted.is_(True), User.role == "buyer",
        ~func.lower(User.email).like("%@propclue.test"),
        BuyerAreaActivity.city_slug == market, BuyerAreaActivity.day >= start,
        BuyerAreaActivity.day < end, BuyerAreaActivity.area_slug.in_(list(slugs))
    )).all()
    for event in rows:
        if event.kind not in KINDS:
            continue
        cell = groups.setdefault(event.area_slug, {key: set() for key in ("interest", *KINDS)})
        cell["interest"].add(event.user_id)
        cell[event.kind].add(event.user_id)
    published = {slug: cell for slug, cell in groups.items() if len(cell["interest"]) >= k}
    totals = {key: set() for key in ("interest", *KINDS)}
    result = {}
    for slug, cell in published.items():
        result[slug] = {key: band(len(ids), k) for key, ids in cell.items()}
        # Totals cover published cells only; hidden cells cannot be recovered by subtraction.
        for key, ids in cell.items():
            if len(ids) >= k:
                totals[key].update(ids)
    return {"figures": result, "totals": {key: band(len(ids), k) for key, ids in totals.items()},
            "minimum_buyers": k, "period": {"start": start.isoformat(), "end_exclusive": end.isoformat(), "timezone": "UTC"}}
