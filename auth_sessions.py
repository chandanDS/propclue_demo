"""Single-use opaque refresh tokens, stored only as keyed hashes."""
from __future__ import annotations
import secrets
from datetime import datetime, timedelta
from sqlalchemy import DateTime, ForeignKey, Integer, String, select, update
from sqlalchemy.orm import Mapped, mapped_column
from database import Base, User
from auth_security import AuthError, digest

REFRESH_LIFETIME = timedelta(days=14)


class RefreshToken(Base):
    __tablename__ = "session_refresh_tokens"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("user_sessions.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    family: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


def issue(session, user, access, *, family=None, expires_at=None):
    import auth
    row = session.scalar(select(auth.UserSession).where(auth.UserSession.token_hash == digest(access)))
    raw = secrets.token_urlsafe(48)
    session.add(RefreshToken(user_id=user.id, session_id=row.id, token_hash=digest(raw, "refresh"),
        family=family or secrets.token_hex(24), expires_at=expires_at or datetime.utcnow() + REFRESH_LIFETIME))
    return raw


def revoke_all(session, user_id, now):
    session.execute(update(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now))


def _revoke_family(session, family, now):
    import auth
    ids = select(RefreshToken.session_id).where(RefreshToken.family == family)
    session.execute(update(auth.UserSession).where(auth.UserSession.id.in_(ids)).values(revoked_at=now))
    session.execute(update(RefreshToken).where(RefreshToken.family == family).values(revoked_at=now))


def rotate(session, raw, user_agent=""):
    import auth
    if not isinstance(raw, str) or not raw or len(raw) > 200:
        raise AuthError("Your session has ended. Sign in again.")
    row = session.scalar(select(RefreshToken).where(RefreshToken.token_hash == digest(raw, "refresh")))
    if row is None:
        raise AuthError("Your session has ended. Sign in again.")
    # All issuance/revocation for an account takes the same lock on PostgreSQL.
    user = session.scalar(select(User).where(User.id == row.user_id).with_for_update())
    now = datetime.utcnow()
    claimed = session.execute(update(RefreshToken).where(RefreshToken.id == row.id,
        RefreshToken.rotated_at.is_(None), RefreshToken.revoked_at.is_(None), RefreshToken.expires_at > now)
        .values(rotated_at=now).returning(RefreshToken.id)).scalar_one_or_none()
    if claimed is None:
        _revoke_family(session, row.family, now)
        session.commit()
        raise AuthError("Your session has ended. Sign in again.")
    session.execute(update(auth.UserSession).where(auth.UserSession.id == row.session_id).values(revoked_at=now))
    access = auth.start_session(session, user, user_agent, commit=False)
    access_row = session.scalar(select(auth.UserSession).where(auth.UserSession.token_hash == digest(access)))
    access_row.expires_at = min(access_row.expires_at, row.expires_at)
    refresh = issue(session, user, access, family=row.family, expires_at=row.expires_at)
    session.commit()
    return user, access, refresh


def user_for_logout(session, access, refresh):
    import auth
    # Expired access cookies can still identify the account for a revocation-only operation.
    if access:
        row = session.scalar(select(auth.UserSession).where(auth.UserSession.token_hash == digest(access)))
        if row:
            return row.user_id
    if refresh and len(refresh) <= 200:
        row = session.scalar(select(RefreshToken).where(RefreshToken.token_hash == digest(refresh, "refresh")))
        if row:
            return row.user_id
    return None
