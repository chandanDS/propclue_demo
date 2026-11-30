"""Availability controls are applied to every public read, outside content-review caches."""
from datetime import datetime

from sqlalchemy import select

from .models import ListingBuyerControls

FLAGS = ("show_price", "take_visits", "take_enquiries")


def values(record):
    return {key: bool(getattr(record, key)) for key in FLAGS}


def all_controls(session):
    return {row.public_id: values(row) for row in session.scalars(select(ListingBuyerControls))}


def save(session, item, data, actor):
    from database import AuditLog
    public_id = item.listing_id if item.listing_id is not None else -item.id
    record = session.get(ListingBuyerControls, public_id)
    changed = record is None or any(getattr(record, key) != data.get(key, True) for key in FLAGS)
    if record is None:
        record = ListingBuyerControls(public_id=public_id, updated_by=actor.id)
        session.add(record)
    for key in FLAGS:
        setattr(record, key, data.get(key, True))
    record.updated_by, record.updated_at = actor.id, datetime.utcnow()
    if changed:
        session.add(AuditLog(actor_id=actor.id, action="listing_buyer_controls_updated", detail=f"listing={public_id}; " +
            "; ".join(f"{key}={data.get(key, True)}" for key in FLAGS)))


def redact_row(row, preferences):
    row.update({key: preferences.get(key, True) for key in FLAGS})
    if row["show_price"]:
        return row
    row["price_min"], row["price_max"] = None, None
    units = row.get("unit_types")
    if isinstance(units, list):
        row["unit_types"] = [{k: v for k, v in u.items() if k != "Price from (₹ L)"} for u in units]
    details = row.get("demo_details")
    if isinstance(details, str):
        import json
        try: details = json.loads(details)
        except ValueError: details = {}
    if isinstance(details, dict):
        row["demo_details"] = {k: v for k, v in details.items() if k != "price_per_sqft"}
    return row
