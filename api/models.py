"""Tables only the React app writes. Registered on the shared Base, so `init_db` creates them."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class BuyerProfile(Base):
    """A buyer's answers to the first-visit questions, as JSON. One row per account."""
    __tablename__ = "buyer_profiles"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    answers: Mapped[str] = mapped_column(Text, default="{}")
    version: Mapped[str] = mapped_column(String(20), default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
