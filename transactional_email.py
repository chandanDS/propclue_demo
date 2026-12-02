"""Transactional outbox and Resend transport shared by the Python request workflow.

Request handlers enqueue in their existing transaction. Only the worker sends mail.
Reset bearer tokens are derived in worker memory; only their hashes enter the DB.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import logging
import os
import secrets
import uuid
from datetime import datetime, timedelta
from email.utils import parseaddr
from urllib.parse import quote, urlsplit

import httpx
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, or_, select, update
from sqlalchemy.orm import Mapped, mapped_column

from database import AuditLog, Base, User

log = logging.getLogger("propclue.email")


class EmailPreference(Base):
    __tablename__ = "email_preferences"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    request_updates: Mapped[bool] = mapped_column(Boolean, default=True)
    unsubscribe_token: Mapped[str] = mapped_column(String(64), unique=True, default=lambda: secrets.token_urlsafe(32))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class EmailOutbox(Base):
    __tablename__ = "email_outbox"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    event_key: Mapped[str] = mapped_column(String(180), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    recipient: Mapped[str] = mapped_column(String(180))
    template: Mapped[str] = mapped_column(String(30))
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    state: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    claim_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    provider_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    last_error: Mapped[str] = mapped_column(String(100), default="")


class DeliveryError(Exception):
    def __init__(self, code, retry=True):
        self.code, self.retry = code, retry
        super().__init__(code)  # Never include provider response bodies or bearer links.


def app_url():
    value = os.getenv("PROPCLUE_EMAIL_APP_URL", "https://demo.propclue.com").rstrip("/")
    parsed = urlsplit(value)
    if (parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1"))) \
            or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path:
        raise DeliveryError("invalid_app_url", False)
    return value


def configuration():
    key = os.getenv("RESEND_API_KEY", "")
    sender = os.getenv("PROPCLUE_EMAIL_FROM", "PropClue <notifications@mail.propftx.com>")
    domain = os.getenv("PROPCLUE_EMAIL_DOMAIN", "mail.propftx.com").lower()
    secret = os.getenv("PROPCLUE_EMAIL_TOKEN_SECRET", "")
    address = parseaddr(sender)[1]
    if os.getenv("PROPCLUE_EMAIL_ENABLED") != "1" or not key or len(secret) < 32:
        raise DeliveryError("email_not_configured")
    if os.getenv("PROPCLUE_EMAIL_DOMAIN_VERIFIED") != "1":
        raise DeliveryError("domain_not_verified")
    if "\r" in sender or "\n" in sender or "@" not in address or address.rsplit("@", 1)[1].lower() != domain:
        raise DeliveryError("invalid_sender", False)
    app_url()
    return key, sender, secret


def preference(session, user_id):
    row = session.get(EmailPreference, user_id)
    if row is None:
        # Concurrent requests must not fail their business transaction when both
        # create the same account's default preference.
        if session.bind.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        else:
            from sqlalchemy.dialects.sqlite import insert
        session.execute(insert(EmailPreference).values(user_id=user_id, request_updates=True,
            unsubscribe_token=secrets.token_urlsafe(32), updated_at=datetime.utcnow()).on_conflict_do_nothing(index_elements=["user_id"]))
        row = session.get(EmailPreference, user_id)
    return row


def set_preference(session, user_id, enabled, source):
    row = preference(session, user_id)
    row.request_updates, row.updated_at = enabled, datetime.utcnow()
    session.add(AuditLog(actor_id=user_id, action="email_preference_updated",
        detail=json.dumps({"request_updates": enabled, "source": source})))
    return row


def enqueue(session, user, template, payload, event_key):
    if template not in ("reset", "new_request", "status_change"):
        raise ValueError("Unknown transactional email template")
    if not user or not user.email:
        return None
    if template != "reset" and not preference(session, user.id).request_updates:
        return None
    existing = session.scalar(select(EmailOutbox).where(EmailOutbox.event_key == event_key))
    if existing:
        return existing
    now = datetime.utcnow()
    row = EmailOutbox(event_key=event_key, user_id=user.id, recipient=user.email,
        template=template, payload_json=json.dumps({"name": user.name, **payload}),
        expires_at=now + (timedelta(minutes=30) if template == "reset" else timedelta(hours=23)))
    session.add(row)
    return row


def queue_reset(session, email):
    import auth
    auth.consume_attempt(session, "reset-account", auth.normalise_email(email))
    user = session.scalar(select(User).where(User.email == auth.normalise_email(email)).with_for_update())
    if not user or not session.get(auth.UserCredential, user.id):
        return
    # One request per account per minute, with the same public response either way.
    recent = session.scalar(select(EmailOutbox.id).where(EmailOutbox.user_id == user.id,
        EmailOutbox.template == "reset", EmailOutbox.created_at > datetime.utcnow() - timedelta(minutes=1)).limit(1))
    if not recent:
        enqueue(session, user, "reset", {}, "reset:" + str(uuid.uuid4()))
        session.add(AuditLog(actor_id=user.id, action="password_reset_requested", detail="{}"))
    session.commit()


def queue_request(session, user, request, template, event_key, note=""):
    return enqueue(session, user, template, {
        "project": request.project_name, "kind": "site visit" if request.kind == "visit" else "enquiry",
        "status": request.status, "note": note[:2000], "request_id": request.id,
        "listing_id": request.listing_id, "builder": request.builder_name,
        "when": f"{request.visit_date.isoformat()}, {request.visit_slot}" if request.visit_date else "Not scheduled",
    }, event_key)


def reset_link(session, row, secret):
    import auth
    session.scalar(select(User).where(User.id == row.user_id).with_for_update())
    credential = session.scalar(select(auth.UserCredential).where(auth.UserCredential.user_id == row.user_id)
        .execution_options(populate_existing=True))
    if not credential or credential.updated_at > row.created_at:
        raise DeliveryError("reset_superseded", False)
    raw = hmac.new(secret.encode(), ("propclue-reset:" + row.id).encode(), hashlib.sha256).hexdigest()
    digest = auth._token_digest(raw)
    if not session.scalar(select(auth.PasswordResetToken.id).where(auth.PasswordResetToken.token_hash == digest)):
        session.add(auth.PasswordResetToken(user_id=row.user_id, token_hash=digest, expires_at=row.expires_at,
            created_at=row.created_at))
        session.commit()
    return app_url() + "/reset?token=" + raw


def render(row, reset_url=None, unsubscribe_url=None):
    """Three escaped HTML templates with matching plain text and trusted app links."""
    data = json.loads(row.payload_json)
    name = data.get("name", "there")
    if row.template == "reset":
        subject, title = "Reset your PropClue password", "Reset your password"
        paragraphs = [f"Hello {name},", "Use the button below to reset your password. This link expires 30 minutes after your reset request and can be used once.",
                      "If you did not request this, you can ignore this email. Your password stays unchanged."]
        link, action = reset_url, "Reset password"
    else:
        project = data["project"]
        new = row.template == "new_request"
        title = f"New {data['kind']}: {project}" if new else f"Request update: {project}"
        subject = title.replace("\r", " ").replace("\n", " ")[:180]
        paragraphs = [f"Hello {name},", (f"A buyer sent a {data['kind']} for {project}." if new
                      else f"{data['builder']} updated your {data['kind']} for {project}."),
                      f"Status: {data['status']}", f"Visit: {data['when']}"]
        if data.get("note"):
            paragraphs.append("Builder note: " + data["note"])
        paragraphs.append("Sign in to PropClue for the request details.")
        link, action = app_url() + ("/builder" if new else "/me?tab=requests"), "View request"
    plain = "\n\n".join(paragraphs) + f"\n\n{action}: {link}"
    content = "".join("<p>" + html.escape(p).replace("\n", "<br>") + "</p>" for p in paragraphs)
    content += f'<p><a style="display:inline-block;background:#17695a;color:white;padding:12px 20px;border-radius:6px" href="{html.escape(link, quote=True)}">{html.escape(action)}</a></p>'
    if unsubscribe_url:
        plain += "\n\nStop request-update emails: " + unsubscribe_url
        content += f'<hr><p><a href="{html.escape(unsubscribe_url, quote=True)}">Unsubscribe from request updates</a>. Password reset emails remain available.</p>'
    markup = f'<!doctype html><html lang="en"><body style="font-family:Arial,sans-serif;line-height:1.6;color:#18312d"><main style="max-width:600px;margin:auto;padding:24px"><p><b>PropClue · PropFTX</b></p><h1>{html.escape(title)}</h1>{content}</main></body></html>'
    return {"subject": subject, "text": plain, "html": markup}


def send(row, message, one_click_url=None):
    key, sender, _ = configuration()
    payload = {"from": sender, "to": [row.recipient], **message}
    if one_click_url:
        payload["headers"] = {"List-Unsubscribe": f"<{one_click_url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    try:
        response = httpx.post("https://api.resend.com/emails", json=payload,
            headers={"Authorization": "Bearer " + key, "Idempotency-Key": "propclue-email-" + row.id}, timeout=20)
    except httpx.HTTPError:
        raise DeliveryError("provider_unreachable") from None
    if response.status_code >= 400:
        raise DeliveryError("provider_http_" + str(response.status_code), response.status_code in (408, 429) or response.status_code >= 500)
    try:
        provider_id = response.json()["id"]
        if not isinstance(provider_id, str) or not provider_id:
            raise ValueError()
        return provider_id[:100]
    except (ValueError, KeyError, TypeError):
        raise DeliveryError("provider_invalid_response") from None


def _still_owns_request(session, row):
    import enquiries
    data = json.loads(row.payload_json)
    return row.user_id in {u.id for u in enquiries.builder_users(session, enquiries.builder_key(data["builder"]), data["listing_id"])}


def process_one(factory, row_id):
    """CAS lease + provider idempotency make concurrent/restarted workers safe."""
    _, _, secret = configuration()  # Leave queue untouched until credentials/DNS are configured.
    now, claim = datetime.utcnow(), str(uuid.uuid4())
    with factory() as session:
        eligible = or_((EmailOutbox.state == "pending") & (EmailOutbox.next_attempt_at <= now),
                       (EmailOutbox.state == "sending") & (EmailOutbox.lease_until < now))
        changed = session.execute(update(EmailOutbox).where(EmailOutbox.id == row_id, eligible).values(
            state="sending", claim_token=claim, lease_until=now + timedelta(minutes=3), attempts=EmailOutbox.attempts + 1))
        session.commit()
        if changed.rowcount != 1:
            return False
        row = session.get(EmailOutbox, row_id)
        try:
            user = session.get(User, row.user_id)
            if row.expires_at <= now:
                state, provider_id = "expired", None
            elif not user or user.email != row.recipient:
                state, provider_id = "suppressed", None
            elif row.template != "reset" and not preference(session, row.user_id).request_updates:
                state, provider_id = "suppressed", None
            elif row.template == "new_request" and not _still_owns_request(session, row):
                state, provider_id = "suppressed", None
            else:
                one_click = unsubscribe = None
                if row.template == "reset":
                    import auth
                    if not session.get(auth.UserCredential, row.user_id):
                        raise DeliveryError("credentials_removed", False)
                    link = reset_link(session, row, secret)
                else:
                    token = preference(session, row.user_id).unsubscribe_token
                    unsubscribe = app_url() + "/email-preferences?token=" + quote(token, safe="")
                    one_click = app_url() + "/api/email/unsubscribe/" + quote(token, safe="")
                    link = None
                message = render(row, link, unsubscribe)
                session.commit()
                provider_id, state = send(row, message, one_click), "sent"
            session.execute(update(EmailOutbox).where(EmailOutbox.id == row_id, EmailOutbox.claim_token == claim).values(
                state=state, provider_id=provider_id, sent_at=datetime.utcnow() if state == "sent" else None,
                lease_until=None, claim_token=None, last_error="", payload_json="{}"))
            session.commit()
        except Exception as error:
            session.rollback()
            retry = isinstance(error, DeliveryError) and error.retry
            code = error.code if isinstance(error, DeliveryError) else "delivery_failed"
            retry = retry or not isinstance(error, DeliveryError)
            attempts = session.get(EmailOutbox, row_id).attempts
            session.execute(update(EmailOutbox).where(EmailOutbox.id == row_id, EmailOutbox.claim_token == claim).values(
                state="pending" if retry and attempts < 10 else "failed", last_error=code,
                next_attempt_at=datetime.utcnow() + timedelta(seconds=min(3600, 30 * 2 ** min(attempts, 7))),
                lease_until=None, claim_token=None))
            session.commit()
            log.warning("Email job %s: %s", row_id, code)
    return True


def deliver_batch(factory, limit=30):
    configuration()
    now = datetime.utcnow()
    with factory() as session:
        ids = session.scalars(select(EmailOutbox.id).where(or_(
            (EmailOutbox.state == "pending") & (EmailOutbox.next_attempt_at <= now),
            (EmailOutbox.state == "sending") & (EmailOutbox.lease_until < now)))
            .order_by(EmailOutbox.created_at).limit(limit)).all()
    return sum(process_one(factory, row_id) for row_id in ids)
