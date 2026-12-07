"""Authentication configuration and shared rolling-minute attempt limits (T14)."""
from __future__ import annotations
import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from sqlalchemy import DateTime, Integer, String, Text, select, delete
from sqlalchemy.orm import Mapped, mapped_column
from database import Base


class AuthError(ValueError):
    """A safe, user-facing authentication error."""


class RateLimitExceeded(AuthError):
    retry_after = 60


class AuthAttemptBucket(Base):
    __tablename__ = "auth_attempt_buckets"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    attempts: Mapped[str] = mapped_column(Text, default="[]")
    version: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, index=True)


def local_secret():
    from dotenv import dotenv_values
    return dotenv_values(Path(__file__).resolve().parent / ".env.local").get("PROPCLUE_AUTH_SECRET", "")


def t14_enabled():
    """T14 stays enabled unless the local developer explicitly defers it.

    The API blocks non-loopback clients/hosts while deferred. The local launcher
    sets this process environment switch explicitly.
    """
    return os.environ.get("PROPCLUE_LOCAL_DEFER_T14") != "1"


def signing_secret():
    value = os.environ.get("PROPCLUE_AUTH_SECRET")
    if value is None:
        value = local_secret()
    if not isinstance(value, str) or len(value.encode("utf-8")) < 32 or not value.strip():
        raise RuntimeError("PROPCLUE_AUTH_SECRET must be configured with at least 32 random bytes before PropClue starts.")
    return value.encode("utf-8")


def digest(value, purpose="session"):
    if not t14_enabled():
        # Match the pre-T14 opaque-session hash for the local Phase J demo.
        message = value if purpose == "session" else purpose + ":" + value
        return hashlib.sha256(message.encode("utf-8")).hexdigest()
    return hmac.new(signing_secret(), (purpose + ":" + value).encode("utf-8"), hashlib.sha256).hexdigest()


def consume_attempt(session, purpose, identity, *, now=None):
    """Ten attempts in any rolling 60 seconds. An upsert serializes workers on this key."""
    if not t14_enabled():
        return
    now = now or datetime.utcnow()
    key = digest(str(identity).strip().casefold(), "attempt:" + purpose)
    table = AuthAttemptBucket.__table__
    if session.get_bind().dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    elif session.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        raise RuntimeError("Authentication throttling requires SQLite or PostgreSQL")
    session.execute(insert(table).values(key=key, attempts="[]", version=0, updated_at=now)
        .on_conflict_do_update(index_elements=["key"], set_={"version": table.c.version + 1}))
    row = session.scalar(select(AuthAttemptBucket).where(AuthAttemptBucket.key == key)
        .execution_options(populate_existing=True))
    recent = [stamp for stamp in json.loads(row.attempts) if stamp > (now - timedelta(seconds=60)).replace(tzinfo=timezone.utc).timestamp()]
    row.updated_at = now
    if len(recent) >= 10:
        session.commit()
        raise RateLimitExceeded("Too many attempts. Wait one minute and try again.")
    row.attempts = json.dumps(recent + [now.replace(tzinfo=timezone.utc).timestamp()])
    session.execute(delete(AuthAttemptBucket).where(AuthAttemptBucket.updated_at < now - timedelta(days=1)))
    session.commit()
