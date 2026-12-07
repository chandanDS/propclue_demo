"""Email and password accounts for PropClue.

Passwords are hashed with bcrypt, the same scheme the earlier PropClue backend used, so
accounts can move between the two later. Credentials and reset tokens live in their own
tables, which keeps the existing ``users`` table unchanged and lets ``create_all`` add
them to an existing database.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

import bcrypt
from sqlalchemy.exc import IntegrityError
from sqlalchemy import DateTime, ForeignKey, Integer, String, select, update
from sqlalchemy.orm import Mapped, mapped_column

from database import AuditLog, Base, Builder, ChannelPartnerProfile, ConsentRecord, User
from auth_security import AuthError, RateLimitExceeded, consume_attempt, digest as session_digest, t14_enabled

_DUMMY_HASH = bcrypt.hashpw(b"not-a-real-account-password", bcrypt.gensalt()).decode("ascii")
MIN_PASSWORD_LENGTH = 8
RESET_TOKEN_LIFETIME = timedelta(minutes=30)
# How long "keep me signed in" lasts on a device, and how often a visit is recorded.
SESSION_LIFETIME = timedelta(hours=1)
SESSION_TOUCH_EVERY = timedelta(minutes=10)


def session_lifetime():
    return SESSION_LIFETIME if t14_enabled() else timedelta(days=14)

SIGNUP_ROLES = {"Buyer": "buyer", "Builder": "builder", "Channel partner": "channel_partner"}
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Reserved test domains (RFC 2606 and 6761) and common throwaway inboxes. Favourites and search
# history belong to the account, so it has to be an inbox the person can use.
BLOCKED_EMAIL_DOMAINS = {"example.com", "example.org", "example.net", "mailinator.com", "yopmail.com",
                         "guerrillamail.com", "10minutemail.com", "tempmail.com", "temp-mail.org", "trashmail.com"}
BLOCKED_EMAIL_SUFFIXES = (".test", ".invalid", ".localhost", ".example", ".local")
DEMO_ACCOUNT_EMAILS = ("demo.buyer@propclue.test", "demo.builder@propclue.test", "demo.admin@propclue.test",
                       "builder.godrej@propclue.test")


class UserCredential(Base):
    __tablename__ = "user_credentials"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class UserSession(Base):
    """One signed-in device. The browser keeps the raw token in a cookie; only its hash is stored."""
    __tablename__ = "user_sessions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(200), nullable=True)


@dataclass
class SignupDetails:
    role_label: str
    name: str
    email: str
    password: str
    builder_id: int | None = None
    partner_company: str = ""
    builder_company: str = ""


def normalise_email(email: str) -> str:
    return email.strip().lower()


def email_problem(email: str) -> str | None:
    if not EMAIL_PATTERN.match(email):
        return "Enter a valid email address, like name@gmail.com."
    domain = email.rsplit("@", 1)[1]
    if domain in BLOCKED_EMAIL_DOMAINS or domain.endswith(BLOCKED_EMAIL_SUFFIXES) or domain == "localhost":
        return "Use your own email address. It's how you sign in and get your saved favourites and searches back."
    return None


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        return False


def password_problem(password: str) -> str | None:
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Use at least {MIN_PASSWORD_LENGTH} characters for your password."
    if len(password.encode("utf-8")) > 72:
        return "Use a password of 72 characters or fewer."
    return None


def authenticate(db, email: str, password: str, *, commit: bool = True) -> User:
    """Return the user for a correct email and password, or raise AuthError."""
    email = normalise_email(email)
    consume_attempt(db, "signin-account", email)
    if not email or not password:
        raise AuthError("Enter your email and password.")
    user = db.scalar(select(User).where(User.email == email).with_for_update())
    credential = db.get(UserCredential, user.id) if user else None
    valid = verify_password(password, credential.password_hash) if credential else verify_password(password, _DUMMY_HASH)
    if not credential or not valid:
        raise AuthError("That email and password don't match. Check them and try again.")
    credential.last_login_at = datetime.utcnow()
    db.add(AuditLog(actor_id=user.id, action="sign_in", detail=json.dumps({"role": user.role})))
    if commit:
        db.commit()
    return user


def create_account(db, details: SignupDetails) -> User:
    """Create a user with a hashed password, or raise AuthError."""
    # Registration never grants catalogue ownership or admin access.
    role = SIGNUP_ROLES.get(details.role_label, details.role_label if details.role_label in SIGNUP_ROLES.values() else "buyer")
    name = details.name.strip()
    email = normalise_email(details.email)
    if not name:
        raise AuthError("Enter your name.")
    problem = email_problem(email)
    if problem:
        raise AuthError(problem)
    problem = password_problem(details.password)
    if problem:
        raise AuthError(problem)
    if db.scalar(select(User.id).where(User.email == email)):
        raise AuthError("An account with this email already exists. Sign in instead.")

    company = details.builder_company.strip()[:100]
    if role == "builder" and not company:
        raise AuthError("Enter your builder company name.")
    try:
        workspace = None
        if role == "builder":
            label, suffix = company, 1
            while db.scalar(select(Builder.id).where(Builder.name == label)):
                suffix += 1
                label = f"{company} ({suffix})"
            workspace = Builder(name=label, city="Bengaluru", segment="Registered workspace")
            db.add(workspace)
            db.flush()
        user = User(role=role, name=name[:100], email=email, city="Bengaluru",
                    builder_id=workspace.id if workspace else None)
        db.add(user)
        db.flush()
        if role == "channel_partner":
            db.add(ChannelPartnerProfile(user_id=user.id, company_name=details.partner_company.strip()[:120] or "Independent partner",
                                         status="Pending approval"))
        db.add(UserCredential(user_id=user.id, password_hash=hash_password(details.password)))
        db.add(AuditLog(actor_id=user.id, action="sign_up", detail=json.dumps({"role": role})))
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.scalar(select(User.id).where(User.email == email)):
            raise AuthError("An account with this email already exists. Sign in instead.") from None
        raise AuthError("We couldn't create your account. Please try again.") from None
    return user


def record_onboarding(db, user: User, city: str, analytics_consent: bool) -> None:
    user.city = city
    db.add(ConsentRecord(user_id=user.id, purpose="analytics", granted=analytics_consent,
                         source="Sign-up preferences"))
    db.add(AuditLog(actor_id=user.id, action="onboarding_complete", detail=json.dumps({"city": city})))
    db.commit()


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def start_password_reset(db, email: str) -> str | None:
    """Create a reset token if the email has an account. Returns the raw token, or None.

    Callers must show the same message either way, so the page never reveals
    which emails are registered.
    """
    consume_attempt(db, "reset-account", normalise_email(email))
    user = db.scalar(select(User).where(User.email == normalise_email(email)))
    if not user or not db.get(UserCredential, user.id):
        return None
    token = secrets.token_urlsafe(32)
    db.add(PasswordResetToken(user_id=user.id, token_hash=_token_digest(token),
                              expires_at=datetime.utcnow() + RESET_TOKEN_LIFETIME))
    db.add(AuditLog(actor_id=user.id, action="password_reset_requested", detail="{}"))
    db.commit()
    return token


def _usable_token(db, token: str) -> PasswordResetToken | None:
    row = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == _token_digest(token)))
    if not row or row.used_at or row.expires_at <= datetime.utcnow():
        return None
    credential = db.get(UserCredential, row.user_id)
    if not credential or row.created_at < credential.updated_at:
        return None
    return row


def reset_token_is_valid(db, token: str) -> bool:
    return bool(token) and _usable_token(db, token) is not None


def complete_password_reset(db, token: str, new_password: str) -> User:
    consume_attempt(db, "reset-token", _token_digest(token))
    row = _usable_token(db, token)
    if not row:
        raise AuthError("This reset link has expired or was already used. Request a new one.")
    problem = password_problem(new_password)
    if problem:
        raise AuthError(problem)
    user = db.scalar(select(User).where(User.id == row.user_id).with_for_update())
    now = datetime.utcnow()
    claimed = db.execute(update(PasswordResetToken).where(PasswordResetToken.id == row.id,
        PasswordResetToken.used_at.is_(None), PasswordResetToken.expires_at > now).values(used_at=now)
        .returning(PasswordResetToken.id)).scalar_one_or_none()
    if claimed is None:
        db.rollback()
        raise AuthError("This reset link has expired or was already used. Request a new one.")
    credential = db.get(UserCredential, user.id)
    credential.password_hash = hash_password(new_password)
    credential.updated_at = now
    db.execute(update(PasswordResetToken).where(PasswordResetToken.user_id == user.id,
        PasswordResetToken.used_at.is_(None)).values(used_at=now))
    end_all_sessions(db, user.id, reason="password_reset", commit=False)
    db.add(AuditLog(actor_id=user.id, action="password_reset_completed", detail="{}"))
    db.commit()
    return user


def start_session(db, user: User, user_agent: str = "", *, commit: bool = True) -> str:
    """A non-sliding access session. Creation and global revocation share an account lock."""
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    token = secrets.token_urlsafe(32)
    now = datetime.utcnow()
    db.add(UserSession(user_id=user.id, token_hash=session_digest(token), created_at=now, last_seen_at=now,
                       expires_at=now + session_lifetime(), user_agent=(user_agent or "")[:200] or None))
    db.flush()
    if commit:
        db.commit()
    return token


def session_user(db, token: str) -> User | None:
    if not isinstance(token, str) or not token or len(token) > 200:
        return None
    row = db.scalar(select(UserSession).where(UserSession.token_hash == session_digest(token)))
    now = datetime.utcnow()
    if not row or row.revoked_at or min(row.expires_at, row.created_at + session_lifetime()) <= now:
        return None
    if now - row.last_seen_at > SESSION_TOUCH_EVERY:
        row.last_seen_at = now
        db.commit()
    user = db.get(User, row.user_id)
    if user:
        user._session_expires_at = min(row.expires_at, row.created_at + session_lifetime()).isoformat() + "Z"
    return user


def end_session(db, token: str) -> None:
    if not token:
        return
    row = db.scalar(select(UserSession).where(UserSession.token_hash == session_digest(token)))
    if row:
        if t14_enabled():
            end_all_sessions(db, row.user_id)
        else:
            row.revoked_at = datetime.utcnow()
            db.commit()


def end_all_sessions(db, user_id: int, reason: str = "signed_out_everywhere", *, commit: bool = True) -> int:
    from auth_sessions import revoke_all
    db.scalar(select(User).where(User.id == user_id).with_for_update())
    now = datetime.utcnow()
    rows = db.scalars(select(UserSession).where(UserSession.user_id == user_id,
        UserSession.revoked_at.is_(None))).all()
    count = sum(row.expires_at > now for row in rows)
    for row in rows:
        row.revoked_at = now
    revoke_all(db, user_id, now)
    db.add(AuditLog(actor_id=user_id, action="sessions_ended", detail=json.dumps({"reason": reason, "count": count})))
    if commit:
        db.commit()
    return count


def ensure_demo_credentials(db, password: str, only: str = "") -> None:
    """Give the seeded demo accounts a password from configuration, if one is set.

    `only` is an optional comma-separated list of those emails, so a public deployment can
    switch on the buyer and builder accounts without the admin one.
    """
    from app_config import demo_mode
    if not password or not demo_mode():
        return
    wanted = {e.strip().casefold() for e in only.split(",") if e.strip()}
    for email in DEMO_ACCOUNT_EMAILS:
        if wanted and email not in wanted:
            continue
        user = db.scalar(select(User).where(User.email == email))
        if user and not db.get(UserCredential, user.id):
            db.add(UserCredential(user_id=user.id, password_hash=hash_password(password)))
            try:
                db.commit()
            except IntegrityError:
                db.rollback()  # Another session set it up at the same moment.

# Register refresh-token metadata before database.init_db/create_all.
import auth_sessions  # noqa: E402,F401
