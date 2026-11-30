"""Consented visit assistance: durable jobs, actual provider outcomes, no simulated fulfilment."""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, time, timedelta, timezone
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from database import AuditLog, Base, ConsentRecord, User
import transactional_email as mail

ACTION_LABELS = {"cab": "Cab booking", "loan": "Loan referral", "cancel_cab": "Cab cancellation",
                 "confirmation": "Assistance update", "location": "Site location", "reminder": "Visit reminder", "docket": "Project docket"}


class CareConsent(Base):
    __tablename__ = "request_care_consents"
    request_id: Mapped[int] = mapped_column(ForeignKey("catalog_enquiries.id"), primary_key=True)
    email: Mapped[bool] = mapped_column(Boolean, default=False)
    whatsapp: Mapped[bool] = mapped_column(Boolean, default=False)
    cab: Mapped[bool] = mapped_column(Boolean, default=False)
    loan: Mapped[bool] = mapped_column(Boolean, default=False)
    reminders: Mapped[bool] = mapped_column(Boolean, default=False)
    reminder_channel: Mapped[str] = mapped_column(String(12), default="email")
    cab_partner: Mapped[str] = mapped_column(String(64), default="")
    loan_partner: Mapped[str] = mapped_column(String(64), default="")
    pickup: Mapped[str] = mapped_column(String(300), default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())


class CareJob(Base):
    __tablename__ = "request_care_jobs"
    __table_args__ = (UniqueConstraint("request_id", "dedupe_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    request_id: Mapped[int] = mapped_column(ForeignKey("catalog_enquiries.id"), index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(20))
    channel: Mapped[str] = mapped_column(String(12), default="email")
    dedupe_key: Mapped[str] = mapped_column(String(200))
    consent_version: Mapped[int] = mapped_column(Integer)
    consent_snapshot: Mapped[str] = mapped_column(String(64), default="")
    partner_key: Mapped[str] = mapped_column(String(64), default="")
    visit_key: Mapped[str] = mapped_column(String(100), default="")
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    dispatch_json: Mapped[str] = mapped_column(Text, default="{}")
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    state: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    provider_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    due_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), index=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    claim: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())
    last_error: Mapped[str] = mapped_column(String(200), default="")


class ConsentInput(BaseModel):
    expected_version: int = Field(ge=0)
    email: StrictBool = False
    whatsapp: StrictBool = False
    cab: StrictBool = False
    loan: StrictBool = False
    reminders: StrictBool = False
    reminder_channel: str = Field("email", pattern="^(email|whatsapp)$")
    cab_partner: str = Field("", max_length=64)
    loan_partner: str = Field("", max_length=64)
    pickup: str = Field("", max_length=300)


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def partner(kind):
    prefix = "PROPCLUE_" + kind.upper() + "_PARTNER_"
    name, url, token = (os.getenv(prefix + key, "").strip() for key in ("NAME", "URL", "TOKEN"))
    parsed = urlsplit(url)
    ready = bool(name and token and parsed.scheme == "https" and parsed.netloc and not
                 (parsed.username or parsed.password or parsed.query or parsed.fragment))
    identity = hashlib.sha256((kind + "|" + name + "|" + url.rstrip("/")).encode()).hexdigest()[:32] if name and url else ""
    return {"name": name, "url": url.rstrip("/"), "token": token, "key": identity, "ready": ready}


def whatsapp_ready():
    return all(os.getenv(key) for key in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_WHATSAPP_FROM", "PROPCLUE_WHATSAPP_CARE_TEMPLATE_SID"))


def options():
    try:
        mail.configuration()
        email = True
    except mail.DeliveryError:
        email = False
    return {"email_ready": email, "whatsapp_ready": whatsapp_ready(), "timezone": "Asia/Kolkata", "reminder_hours": [24, 2],
            **{kind + "_partner": {k: v for k, v in partner(kind).items() if k in ("name", "key", "ready")} for kind in ("cab", "loan")}}


def contact_allowed(session, buyer_id):
    record = session.scalar(select(ConsentRecord).where(ConsentRecord.user_id == buyer_id,
        ConsentRecord.purpose == "builder_contact").order_by(ConsentRecord.recorded_at.desc(), ConsentRecord.id.desc()).limit(1))
    return record is None or record.granted


def visit_key(request):
    return f"{request.visit_date}|{request.visit_slot}"


def visit_at(request):
    import enquiries
    if not request.visit_date or request.visit_slot not in enquiries.SLOTS:
        raise HTTPException(400, "A valid visit date and slot are required.")
    hour = {enquiries.SLOTS[0]: 10, enquiries.SLOTS[1]: 12, enquiries.SLOTS[2]: 15}[request.visit_slot]
    return datetime.combine(request.visit_date, time(hour), ZoneInfo("Asia/Kolkata")).astimezone(timezone.utc).replace(tzinfo=None)


def consent_json(session, request):
    row = session.get(CareConsent, request.id)
    value = {key: getattr(row, key) if row else field.default for key, field in ConsentInput.model_fields.items() if key != "expected_version"}
    pref = session.get(mail.EmailPreference, request.buyer_id)
    return {**value, "version": row.version if row else 0, "updated_at": row.updated_at if row else None,
            "contact_allowed": contact_allowed(session, request.buyer_id),
            "email_updates_enabled": pref.request_updates if pref else True}


def consent_snapshot(c, action, channel):
    if not c:
        return ""
    data = ({"allowed": getattr(c, action), "partner": getattr(c, action + "_partner"),
             "pickup": c.pickup if action == "cab" else ""} if action in ("cab", "loan") else
            {"allowed": getattr(c, channel, False), "reminders": c.reminders if action == "reminder" else None,
             "reminder_channel": c.reminder_channel if action == "reminder" else None})
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def save_consent(session, request, buyer, body):
    if buyer.id != request.buyer_id or buyer.role != "buyer":
        raise HTTPException(403, "Only the buyer who made this request can change these permissions.")
    existing = session.get(CareConsent, request.id)
    if body.expected_version != (existing.version if existing else 0):
        raise HTTPException(409, "Your permissions changed in another window. Reload them before saving.")
    if (body.email or body.whatsapp or body.cab or body.loan or body.reminders) and not contact_allowed(session, buyer.id):
        raise HTTPException(403, "Contact sharing is disabled in Privacy and sign-in. Enable it before granting visit help permissions.")
    if body.email and not mail.preference(session, buyer.id).request_updates:
        raise HTTPException(400, "Enable request-update emails in Privacy and sign-in before choosing email visit help.")
    if body.reminders and not getattr(body, body.reminder_channel):
        raise HTTPException(400, "Allow the selected reminder delivery channel.")
    for kind in ("cab", "loan"):
        p = partner(kind)
        if getattr(body, kind) and (not p["ready"] or getattr(body, kind + "_partner") != p["key"]):
            raise HTTPException(400, "Choose and consent to the currently configured " + kind + " partner.")
    if body.cab and not body.pickup.strip():
        raise HTTPException(400, "Add your cab pickup address before consenting to cab sharing.")
    row = session.get(CareConsent, request.id)
    if row is None:
        row = CareConsent(request_id=request.id, version=0)
        session.add(row)
    row.version += 1
    row.updated_at = now()
    for key, value in body.model_dump(exclude={"expected_version"}).items():
        setattr(row, key, value.strip() if isinstance(value, str) else value)
    # Do not place addresses or phone numbers in the audit trail.
    session.add(AuditLog(actor_id=buyer.id, action="visit_help_consent", detail=json.dumps({
        "request_id": request.id, "version": row.version, **{k: getattr(row, k) for k in ("email", "whatsapp", "cab", "loan", "reminders")},
        "cab_partner": row.cab_partner, "loan_partner": row.loan_partner})))
    session.flush()
    cancel_stale(session, request)
    schedule_reminders(session, request)
    return row


def ensure_permission(session, request, action, channel, version=None, partner_key=""):
    import enquiries
    c = session.get(CareConsent, request.id)
    if request.status == enquiries.CLOSED and action != "confirmation" or not c or not contact_allowed(session, request.buyer_id):
        raise HTTPException(403, "The buyer has not allowed this visit assistance, or has withdrawn contact permission.")
    if action in ("cab", "reminder") and (request.status != "Confirmed" or visit_at(request) <= now()):
        raise HTTPException(409, "This assistance needs a confirmed, upcoming site visit.")
    if action in ("cab", "loan"):
        p = partner(action)
        if not getattr(c, action) or getattr(c, action + "_partner") != p["key"] or partner_key and partner_key != p["key"]:
            raise HTTPException(403, "The buyer has not consented to sharing with this partner.")
        if not p["ready"]:
            raise HTTPException(503, "The " + action + " partner is not connected yet.")
    else:
        if not getattr(c, channel, False) or action == "reminder" and not c.reminders:
            raise HTTPException(403, "The buyer has not consented to this delivery channel.")
        if channel == "email" and not mail.preference(session, request.buyer_id).request_updates:
            raise HTTPException(403, "The buyer has unsubscribed from request-update emails.")
    return c


def public_project(listing_id):
    from api import buyer_data
    project = buyer_data.listing(listing_id)
    if not project:
        raise HTTPException(409, "The project's approved buyer information is unavailable.")
    return project


def materials(request, items):
    """Only real, currently public listing material; never catalogue stand-ins for missing files."""
    p = public_project(request.listing_id)
    media, docs = p.get("media") or {}, p.get("documents") or {}
    available = {
        "Payment plan": [docs["Payment plan"]] if docs.get("Payment plan") else [],
        "Specifications": [docs["Specifications"]] if docs.get("Specifications") else [],
        "Brochure": media.get("brochure") or ([p["links"]["brochure"]] if p.get("links", {}).get("brochure") else []),
        "Floor plans": media.get("floor_plans") or ([p["links"]["floor_plan"]] if p.get("links", {}).get("floor_plan") else []),
        "RERA certificate": [docs["RERA certificate"]] if docs.get("RERA certificate") else [],
    }
    lines, links, missing = [], [], []
    for name in dict.fromkeys(items):
        if name in available and available[name]:
            for index, url in enumerate(available[name]):
                if url.startswith(("/api/listing-assets/", "/api/listing-documents/")):
                    url = mail.app_url() + url
                if not url.startswith("https://") and not url.startswith(mail.app_url() + "/"):
                    raise HTTPException(400, "This document link cannot be shared.")
                links.append({"label": name + (f" {index + 1}" if len(available[name]) > 1 else ""), "url": url})
        elif name == "Price sheet" and p.get("show_price", True):
            units = [u for u in p.get("unit_types", []) if u.get("Price from (₹ L)") is not None]
            if not units:
                missing.append(name)
            for unit in units:
                lines.append(f"{unit.get('Configuration') or 'Unit'}: price from INR {unit['Price from (₹ L)']} lakh (builder-reported).")
        elif name == "Approved bank list" and p.get("banks"):
            lines.append("Banks listed by the builder (verify approval letters): " + ", ".join(p["banks"]))
        elif name == "Location map" and p.get("address"):
            point = p.get("point")
            query = f"{point[0]},{point[1]}" if point else p["address"]
            lines.append("Site address: " + p["address"])
            links.append({"label": "Site location", "url": "https://www.google.com/maps/search/?api=1&query=" + quote(query, safe="")})
        else:
            missing.append(name)
    if missing:
        raise HTTPException(409, "No approved material is available for: " + ", ".join(missing) + ". Choose available items only.")
    return {"lines": lines, "links": links, "project": p["name"]}


def enqueue(session, request, action, channel, actor_id=None, items=None, cab_type="Sedan", key=None, due_at=None):
    import enquiries
    c = ensure_permission(session, request, action, channel)
    p = partner(action) if action in ("cab", "loan") else None
    if action in ("docket", "location"):
        content = materials(request, items if action == "docket" else ["Location map"])
    else:
        content = {}
    if action == "docket" and not items:
        raise HTTPException(400, "Choose at least one docket item.")
    if action == "cab":
        capacities = {"Hatchback": 3, "Sedan": 4, "SUV": 6}
        if cab_type not in capacities or request.visitors > capacities[cab_type]:
            raise HTTPException(400, "Choose a cab with enough seats for the visiting group.")
        if visit_at(request) - timedelta(minutes=45) <= now():
            raise HTTPException(409, "The scheduled pickup time has passed. Confirm a later visit before requesting a cab.")
    if action not in ("cab", "loan"):
        ready = options()[channel + "_ready"]
        if not ready:
            raise HTTPException(503, "The " + channel + " delivery service is not connected yet.")
    if action == "cab":
        active = session.scalar(select(CareJob).where(CareJob.request_id == request.id, CareJob.action == "cab",
            CareJob.visit_key == visit_key(request), CareJob.state.in_(["queued", "blocked", "processing", "accepted", "confirmed", "unknown"])))
        if active:
            return active
    dedupe = (action + ":" + (visit_key(request) + ":" + str(c.version) if action == "cab" else p["key"])) if p else key
    if not dedupe:
        raise HTTPException(400, "A stable action key is required.")
    old = session.scalar(select(CareJob).where(CareJob.request_id == request.id, CareJob.dedupe_key == dedupe))
    if old:
        previous = json.loads(old.payload_json)
        if old.action != action or old.channel != channel or previous.get("items", []) != (items or []):
            raise HTTPException(409, "That action key was already used for a different request. Start a new action.")
        return old
    timestamp = due_at or now()
    job = CareJob(request_id=request.id, actor_id=actor_id, action=action, channel=channel, dedupe_key=dedupe,
        consent_version=c.version, consent_snapshot=consent_snapshot(c, action, channel),
        partner_key=p["key"] if p else "", visit_key=visit_key(request), due_at=timestamp,
        scheduled_at=timestamp if action == "reminder" else None,
        expires_at=min(timestamp + timedelta(minutes=15), visit_at(request)) if action == "reminder" else
            visit_at(request) - timedelta(minutes=45) if action == "cab" else timestamp + timedelta(hours=23),
        payload_json=json.dumps({"items": items or [], "cab_type": cab_type, "content": content}, ensure_ascii=False))
    session.add(job)
    session.flush()
    session.add(enquiries.EnquiryEvent(enquiry_id=request.id, actor="builder" if actor_id else "system",
        status_after=request.status, note=f"{ACTION_LABELS[action]} queued via {channel}; awaiting provider result."))
    return job


def schedule_reminders(session, request):
    c = session.get(CareConsent, request.id)
    if not c or not c.reminders or request.status != "Confirmed":
        return []
    result = []
    for hours in (24, 2):
        due = visit_at(request) - timedelta(hours=hours)
        if due < now():
            continue
        existing = session.scalar(select(CareJob).where(CareJob.request_id == request.id, CareJob.action == "reminder",
            CareJob.visit_key == visit_key(request), CareJob.channel == c.reminder_channel,
            CareJob.scheduled_at == due, CareJob.state != "cancelled"))
        if existing:
            result.append(existing)
            continue
        try:
            result.append(enqueue(session, request, "reminder", c.reminder_channel,
                key=f"reminder:{visit_key(request)}:{hours}:{c.version}", due_at=due))
        except HTTPException:
            # Preferences persist even while a delivery channel is disconnected.
            continue
    return result


def cancel_stale(session, request):
    c = session.get(CareConsent, request.id)
    jobs = session.scalars(select(CareJob).where(CareJob.request_id == request.id,
        CareJob.state.in_(["queued", "blocked", "processing", "accepted", "confirmed"]))).all()
    for job in jobs:
        if job.action == "cancel_cab":
            continue
        cancellation_update = job.action == "confirmation" and json.loads(job.payload_json).get("confirmation_action") == "cancel_cab"
        stale = (request.status == "Closed" and not cancellation_update or not c or not contact_allowed(session, request.buyer_id)
                 or job.consent_snapshot != consent_snapshot(c, job.action, job.channel))
        if job.action in ("cab", "reminder"):
            stale = stale or request.status != "Confirmed" or job.visit_key != visit_key(request)
        if not stale:
            continue
        if job.action == "cab" and job.provider_id and job.state in ("accepted", "confirmed"):
            key = "cancel:" + job.id
            if not session.scalar(select(CareJob.id).where(CareJob.request_id == request.id, CareJob.dedupe_key == key)):
                session.add(CareJob(request_id=request.id, action="cancel_cab", channel="partner", dedupe_key=key,
                    consent_version=c.version if c else 0, partner_key=job.partner_key, visit_key=job.visit_key,
                    payload_json=json.dumps({"booking_id": job.provider_id, "original_job_id": job.id}),
                    expires_at=now() + timedelta(hours=23)))
            job.last_error = "Cancellation requested; partner confirmation is pending."
        elif job.state in ("queued", "blocked", "processing"):
            job.state, job.last_error, job.claim = "cancelled", "Visit or consent changed before fulfilment.", None


def job_json(job):
    return {"id": job.id, "action": job.action, "channel": job.channel, "state": job.state,
        "provider_id": job.provider_id, "due_at": job.due_at.isoformat() + "Z", "updated_at": job.updated_at.isoformat() + "Z",
        "scheduled_at": job.scheduled_at.isoformat() + "Z" if job.scheduled_at else None,
        "last_error": job.last_error, "result": json.loads(job.result_json or "{}"),
        "materials": (json.loads(job.payload_json or "{}").get("content") or {})}


def summary(session, request, builder_view=False):
    consent = consent_json(session, request)
    if builder_view and not consent["contact_allowed"]:
        consent["pickup"] = ""
    return {"consent": consent, "options": options(),
        "jobs": [job_json(job) for job in session.scalars(select(CareJob).where(CareJob.request_id == request.id)
            .order_by(CareJob.created_at.desc()).limit(40))]}
