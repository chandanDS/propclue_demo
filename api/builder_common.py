"""Shared pieces for the builder, channel partner and admin routes.

The Streamlit pages read the PropClue catalogue (source_data.load_catalog) and seed a builder's
portfolio, sample requests and sample campaigns the first time a page opens. These helpers do the
same for the React app, with the same modules, so both apps show the same rows.
"""
from __future__ import annotations

import hashlib
import json
import logging
import random
from datetime import date, datetime, timedelta

import pandas as pd
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

import enquiries as enq
from database import Builder, ConsentRecord, Lead, LeadActivity, Project, User
from project_access import demo_mode, workflow_ids

log = logging.getLogger("propclue.api.builder")
EMPTY_LISTINGS = pd.DataFrame(columns=["id", "project_name", "builder_name", "city_slug", "locality_slug",
                                       "locality_match_slug", "price_min", "price_max"])
EMPTY_LOCALITIES = pd.DataFrame(columns=["id", "name", "slug", "city_slug", "city", "latitude", "longitude"])


def catalog() -> tuple[pd.DataFrame, pd.DataFrame, bool]:
    """(localities, listings, ok). Read-only. Empty frames when the catalogue can't be reached."""
    try:
        from source_data import load_catalog
        localities, listings = load_catalog()
        return localities, listings, True
    except Exception as exc:  # the source database is optional for most builder pages
        log.warning("Catalogue unavailable: %s", type(exc).__name__)
        return EMPTY_LOCALITIES, EMPTY_LISTINGS, False


def photos_by_listing() -> dict[int, list[str]]:
    try:
        from source_data import load_listing_photos
        return load_listing_photos()
    except Exception:
        return {}


def city_labels(localities: pd.DataFrame, listings: pd.DataFrame) -> dict[str, str]:
    labels = {str(r.city_slug): str(r.city) for r in localities[["city_slug", "city"]].dropna().drop_duplicates()
              .itertuples(index=False)} if not localities.empty else {}
    for slug in listings["city_slug"].dropna().astype(str).unique() if not listings.empty else []:
        labels.setdefault(slug, slug.replace("-", " ").title())
    if "bangalore" in labels:
        labels["bangalore"] = "Bengaluru"
    return labels


def the_builder(session: Session, user: User, builder_id: int | None = None) -> Builder:
    """The builder company this account works for. Admins may pass builder_id to look at one."""
    if user.role == "admin" and builder_id:
        builder = session.get(Builder, builder_id)
    else:
        builder = session.get(Builder, user.builder_id) if user.builder_id else None
    if builder is None:
        raise HTTPException(400, "Your account isn't linked to a builder company yet. Ask an admin to link it.")
    account_id = user.id if user.role == "builder" else None
    session.info["project_account_id"] = account_id
    builder._project_account_id = account_id
    return builder


def seed_workspace(session: Session, builder: Builder) -> None:
    """What Streamlit's portfolio page does on open: portfolio projects, sample requests, sample campaigns."""
    if not demo_mode():
        return
    import builder_ui
    from campaign_studio import ensure_sample_campaigns
    localities, listings, ok = catalog()
    if not ok:
        return
    labels = city_labels(localities, listings)
    try:
        builder_ui.ensure_portfolio(session, builder, listings, localities,
                                    lambda slug: "Bengaluru" if slug == "bangalore" else labels.get(slug, slug.title()))
        builder_ui.ensure_sample_requests(session, builder, listings)
        ensure_sample_campaigns(session, builder, listings, photos_by_listing())
    except Exception as exc:
        session.rollback()  # the page still shows whatever is already saved
        log.warning("Seeding the builder workspace failed: %s", exc)


def iso(value) -> str | None:
    if value is None:
        return None
    return value.isoformat()


# ---------- Sample figures the Streamlit portfolio shows (deterministic, labelled as sample) ----------

def booking_history(projects: list[Project]) -> dict[int, list[date]]:
    """Illustrative booking dates. No booking system is connected."""
    today = date.today()
    result = {}
    for project in projects:
        seed = int(hashlib.sha256(f"{today.isoformat()}:{project.id}:booking-demo".encode()).hexdigest()[:8], 16)
        rng = random.Random(seed)
        result[project.id] = [today - timedelta(days=rng.randint(0, 89)) for _ in range(rng.randint(1, 18))]
    return result


def completion(project: Project) -> int:
    if project.status.lower() == "ready to move":
        return 100
    seed = int(hashlib.sha256(f"completion:{project.id}".encode()).hexdigest()[:8], 16)
    return 18 + seed % 69


# ---------- Leads, as app.py builder_leads builds them ----------

def latest_consents(session: Session, user_ids: list[int]) -> dict[tuple[int, str], bool]:
    if not user_ids:
        return {}
    rows = session.scalars(select(ConsentRecord).where(ConsentRecord.user_id.in_(user_ids))
                           .order_by(ConsentRecord.recorded_at.desc(), ConsentRecord.id.desc())).all()
    out: dict[tuple[int, str], bool] = {}
    for r in rows:
        out.setdefault((r.user_id, r.purpose), r.granted)
    return out


def _lakhs(value: int | None) -> str:
    value = value or 0
    return f"₹{value / 1e7:.2f} Cr" if value >= 1e7 else f"₹{value / 1e5:.0f} L"


def builder_leads(session: Session, builder_id: int, city: str | None = None) -> list[dict]:
    rows = session.execute(select(Lead, User, Project).join(User, Lead.buyer_id == User.id)
                           .join(Project, Lead.project_id == Project.id).where(Lead.builder_id == builder_id,
                                Project.builder_id == builder_id, Project.id.in_(workflow_ids(session, builder_id)))).all()
    consent = latest_consents(session, [buyer.id for _, buyer, _ in rows])
    records = []
    for lead, buyer, project in rows:
        if city and buyer.city != city:
            continue
        activities = session.scalars(select(LeadActivity).where(LeadActivity.lead_id == lead.id)
                                     .order_by(LeadActivity.created_at)).all()
        initial = next((a for a in activities if a.action in {"Buyer enquiry submitted", "Partner referral submitted"}), None)
        if initial is None and not demo_mode():
            continue
        source = ("Channel partner referral" if initial and initial.action == "Partner referral submitted"
                  else "Buyer-submitted request") if initial else "Sample lead"
        shared = initial and initial.share_contact and consent.get((buyer.id, "builder_contact"), False)
        records.append({
            "Lead": lead, "Buyer": buyer, "Project record": project, "Activities": activities,
            "id": lead.id, "ref": f"PC-{lead.id:06d}", "buyer_name": buyer.name, "city": buyer.city,
            "locality": buyer.locality, "budget": f"{_lakhs(buyer.budget_min)} to {_lakhs(buyer.budget_max)}",
            "configuration": buyer.configuration, "timeline": buyer.timeline, "project": project.name,
            "project_id": project.id, "intent_score": lead.intent_score, "intent": lead.intent_category,
            "last_activity": iso(lead.last_activity), "marketing_eligible": consent.get((buyer.id, "builder_marketing"), False),
            "status": lead.status, "owner": lead.assigned_to,
            "next_action": "Confirm visit" if lead.status == "Site visit requested"
            else ("Offer a site visit" if lead.intent_category == "High" else "Share project details"),
            "source": source, "sample": initial is None,
            "contact_preference": initial.contact_channel if initial and initial.contact_channel else "Not given",
            "contact_email": buyer.email if shared else "Not shared",
            "requested_documents": ", ".join(json.loads(initial.requested_documents_json or "[]")) if initial else "",
            # The keys app.py and builder_workflow.campaign_audience read.
            "Source": "Seed sample lead" if initial is None else source, "Marketing eligible": consent.get((buyer.id, "builder_marketing"), False),
            "Status": lead.status, "Locality": buyer.locality, "Project": project.name,
        })
    return records


def followup_due(record: dict, now: datetime | None = None) -> bool:
    now = now or datetime.utcnow()
    lead = record["Lead"]
    if lead.status in {"Booked", "Closed - lost", "Closed - cancelled", "Site visit completed"}:
        return False
    deadlines = [a.due_at for a in record["Activities"] if a.due_at]
    if not record["sample"]:
        return bool(deadlines and max(deadlines) <= now)
    return lead.status in {"New", "Contact pending"} or (now - lead.last_activity).days > 7


def public_lead(record: dict, now: datetime | None = None) -> dict:
    out = {k: v for k, v in record.items() if k[0].islower()}
    out["followup_due"] = followup_due(record, now)
    out["history"] = [{"at": iso(a.created_at), "action": a.action, "status": a.status_after, "note": a.note,
                        "visit_at": iso(a.appointment_at), "due_at": iso(a.due_at)} for a in record["Activities"]]
    return out


def request_leads(session: Session, builder: Builder) -> list[dict]:
    """Project-page requests are leads too; keep their existing enquiry workflow authoritative."""
    import care_services
    from builder_ui import REPLY_WITHIN
    from portfolio_editor import PortfolioListing
    statuses = {"Requested": "Site visit requested", "Confirmed": "Site visit scheduled",
                "Visit done": "Site visit completed", "Details shared": "Qualified", enq.CLOSED: "Closed - lost"}
    result = []
    for request in enq.builder_requests(session, builder):
        if "(sample)" in request.contact_name:
            continue
        listing = session.get(PortfolioListing, -request.listing_id) if request.listing_id < 0 else None
        data = json.loads(listing.data_json or "{}") if listing and listing.builder_id == builder.id else {}
        status = statuses.get(request.status, request.status)
        history = [{"at": iso(event.created_at), "action": "Buyer enquiry submitted" if event.actor == "buyer" else statuses.get(event.status_after, event.status_after),
                    "status": statuses.get(event.status_after, event.status_after), "note": event.note,
                    "visit_at": None, "due_at": None} for event in enq.events(session, request.id)]
        contact = care_services.contact_allowed(session, request.buyer_id)
        step = enq.next_step(request)
        result.append({"id": -request.id, "request_id": request.id, "request_url": f"/builder?request={request.id}",
            "ref": f"REQ-{request.id:06d}", "buyer_name": request.contact_name,
            "city": {"Bangalore": "Bengaluru", "bangalore": "Bengaluru", "bengaluru": "Bengaluru"}.get(data.get("city") or builder.city, data.get("city") or builder.city), "locality": request.locality, "budget": "Not provided",
            "configuration": "Not provided", "timeline": "Not provided", "project": request.project_name,
            "intent": "Not scored", "last_activity": iso(request.updated_at), "marketing_eligible": False,
            "status": status, "owner": "Your team", "next_action": step.action if step else "Review request history",
            "source": "Buyer site visit request" if request.kind == "visit" else "Buyer enquiry",
            "sample": False, "contact_preference": "Request contact details" if contact else "Contact paused",
            "contact_email": request.email if contact else "Not shared", "requested_documents": "",
            "followup_due": request.status in {"New", "Requested"} and datetime.utcnow() - request.created_at > REPLY_WITHIN, "history": history,
            "visit_when": enq.when_text(request) if request.visit_date else None})
    return result


def own_catalog_rows(builder: Builder) -> tuple[pd.DataFrame, bool]:
    _, listings, _ = catalog()
    own, stand_in = enq.own_listings(listings, builder)
    return (own if own is not None else EMPTY_LISTINGS), stand_in
