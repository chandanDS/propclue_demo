"""Each person's recent property searches, so they can repeat one with a tap."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, delete, select
from sqlalchemy.orm import Mapped, mapped_column

from database import Base

KEEP_PER_USER = 20


class RecentSearch(Base):
    __tablename__ = "recent_searches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    city_slug: Mapped[str] = mapped_column(String(100), index=True)
    query: Mapped[str] = mapped_column(String(200))
    searched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


def record_search(db, user_id: int, city_slug: str, query: str) -> None:
    query = " ".join(query.split())[:200]
    if not query:
        return
    latest = db.scalar(select(RecentSearch).where(RecentSearch.user_id == user_id, RecentSearch.city_slug == city_slug)
                       .order_by(RecentSearch.searched_at.desc(), RecentSearch.id.desc()).limit(1))
    if latest and latest.query.casefold() == query.casefold():
        return
    db.add(RecentSearch(user_id=user_id, city_slug=city_slug, query=query))
    db.flush()
    old_ids = db.scalars(select(RecentSearch.id).where(RecentSearch.user_id == user_id)
                         .order_by(RecentSearch.searched_at.desc(), RecentSearch.id.desc()).offset(KEEP_PER_USER)).all()
    if old_ids:
        db.execute(delete(RecentSearch).where(RecentSearch.id.in_(old_ids)))
    db.commit()


def recent_searches(db, user_id: int, city_slug: str, limit: int = 5) -> list[str]:
    rows = db.scalars(select(RecentSearch.query).where(RecentSearch.user_id == user_id, RecentSearch.city_slug == city_slug)
                      .order_by(RecentSearch.searched_at.desc(), RecentSearch.id.desc())).all()
    seen: dict[str, str] = {}
    for query in rows:
        seen.setdefault(query.casefold(), query)
        if len(seen) == limit:
            break
    return list(seen.values())


def clear_searches(db, user_id: int) -> None:
    db.execute(delete(RecentSearch).where(RecentSearch.user_id == user_id))
    db.commit()
