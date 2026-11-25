"""Home and work pins that each person drops on the map, kept with their account."""
from __future__ import annotations

from datetime import datetime
from math import asin, cos, radians, sin, sqrt

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, delete, func, select
from sqlalchemy.orm import Mapped, mapped_column

from database import Base

KINDS = ("home", "work")
MAX_PER_USER = 12


class MapPin(Base):
    __tablename__ = "map_pins"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    label: Mapped[str] = mapped_column(String(60))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


def list_pins(db, user_id: int) -> list[dict]:
    rows = db.scalars(select(MapPin).where(MapPin.user_id == user_id).order_by(MapPin.created_at, MapPin.id)).all()
    return [{"id": p.id, "kind": p.kind, "label": p.label, "lat": p.latitude, "lon": p.longitude} for p in rows]


def add_pin(db, user_id: int, kind: str, label: str, lat: float, lon: float) -> str | None:
    """Save a pin. Returns a problem to show the person, or None when it saved."""
    if kind not in KINDS:
        return "Pick home or work for this pin."
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return "That spot couldn't be read. Try dropping the pin again."
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return "That spot couldn't be read. Try dropping the pin again."
    label = " ".join(str(label or "").split())[:60] or kind.capitalize()
    if db.scalar(select(func.count(MapPin.id)).where(MapPin.user_id == user_id)) >= MAX_PER_USER:
        return f"You can keep up to {MAX_PER_USER} pins. Remove one to add another."
    db.add(MapPin(user_id=user_id, kind=kind, label=label, latitude=lat, longitude=lon))
    db.commit()
    return None


def remove_pin(db, user_id: int, pin_id: int) -> None:
    db.execute(delete(MapPin).where(MapPin.id == int(pin_id), MapPin.user_id == user_id))
    db.commit()


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Straight-line distance over the earth's surface."""
    dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * 6371.0 * asin(sqrt(a))
