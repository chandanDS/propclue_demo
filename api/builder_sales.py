"""Builder routes for buyer demand, leads, inventory and campaign previews, plus the channel
partner workspace. Ported from app.py (show_builder_demand, show_leads, show_builder_inventory,
show_channel_partner) and builder_demand.py.

Nothing here sends a message. The live Twilio test in Streamlit is deliberately not ported.
"""
from __future__ import annotations

import csv
import io
import random
import re
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

import builder_demand as bd
from builder_workflow import campaign_audience
from database import (AuditLog, Builder, Campaign, ChannelPartnerProfile, ConsentRecord, Lead, LeadActivity, Project,
                      ProjectInventory, User)

from .builder_common import builder_leads, catalog, city_labels, followup_due, iso, public_lead, request_leads, the_builder
from .deps import db, role
from project_access import demo_mode, owns_workflow, workflow_ids
from .models import BuilderCampaignOwner

router = APIRouter()
BUILDER = role("builder")
PARTNER = role("channel_partner")

LEAD_STATUSES = ["New", "Contact pending", "Contact attempted", "Contacted", "Interested", "Qualified",
                 "Site visit requested", "Site visit scheduled", "Site visit completed", "Negotiation", "Booked",
                 "Closed - lost", "Closed - cancelled"]
LEAD_ACTIONS = ["Contact attempted", "Contacted", "Qualified", "Site visit scheduled", "Site visit completed",
                "Negotiation", "Booking confirmed", "Closed - lost", "Closed - cancelled", "Document request handled",
                "Follow-up scheduled"]
CHANNELS = ["SMS", "WhatsApp", "Voice bot"]
RECENCY = {"Any time": None, "Last 7 days": 7, "Last 30 days": 30, "Last 90 days": 90}
# ---------- Buyer demand ----------

def _num(value) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


@router.get("/builder/demand")
def demand(market: str = Query("", max_length=60), source: str = "",
           user: User = Depends(BUILDER), session: Session = Depends(db)) -> dict:
    import demand_measurement as dm
    import demand_validation as validation
    # Demo workspaces open with a populated, explicitly labelled preview. Production
    # always opens measured demand, including when there are no publishable groups.
    source = source or ("sample" if demo_mode() else "measured")
    localities, listings, ok = catalog()
    if not ok:
        raise HTTPException(503, "Map data isn't available right now. Try again in a minute.")
    if source not in {"measured", "sample", "validation"}:
        raise HTTPException(400, "Choose measured or sample demand.")
    if source in {"sample", "validation"} and not demo_mode():
        raise HTTPException(403, "Sample demand is available only in explicit demo mode.")
    labels = city_labels(localities, listings)
    markets = sorted(labels, key=lambda s: labels[s].casefold())
    market = market if market in labels else ("bangalore" if "bangalore" in labels else (markets[0] if markets else ""))
    areas = localities[(localities["city_slug"] == market) & localities["latitude"].notna() & localities["longitude"].notna()]
    fixture = source == "validation"
    try:
        measured = validation.aggregate_fixture(market, tuple(str(s) for s in areas["slug"])) if fixture else dm.aggregate(session, market, tuple(str(s) for s in areas["slug"]))
    except ValueError as error:
        raise HTTPException(503, str(error)) from None
    figures = measured.pop("figures")
    if source == "sample":
        generated = bd.sample_demand(tuple((str(s), None, None, None) for s in areas["slug"]))
        signals = {"Searched": "searches", "Saved": "saves", "Enquired": "enquiries", "Visited": "visits"}
        figures, combined = {}, {key: 0 for key in ("interest", *dm.KINDS)}
        for slug, records in generated.groupby("slug") if not generated.empty else []:
            counts = {"interest": len(records), **{key: int((records["signal"] == label).sum()) for label, key in signals.items()}}
            figures[str(slug)] = {key: {"min": n, "max": n, "label": str(n)} for key, n in counts.items()}
            for key, n in counts.items():
                combined[key] += n
        measured["totals"] = {key: {"min": n, "max": n, "label": str(n)} for key, n in combined.items()}
    if fixture:
        source = "sample"
    rows = []
    for area in areas.to_dict("records"):
        slug = str(area["slug"])
        if slug in figures:
            rows.append({"slug": slug, "name": str(area["name"]), "lat": float(area["latitude"]),
                         "lon": float(area["longitude"]), "counts": figures[slug]})
    rows.sort(key=lambda r: (-r["counts"]["interest"]["min"], r["name"]))
    return {**measured, "markets": [{"slug": s, "label": labels[s]} for s in markets], "market": market,
            "source": source, "sample_available": demo_mode(), "areas": rows,
            "validation_available": demo_mode() and validation.fixture_path().is_file(), "validation_fixture": fixture,
            "note": ("T100 synthetic validation dataset. These are not real buyers. The same privacy and aggregation rules as measured demand are applied to separate test data." if fixture else "Generated sample signals for demonstration. These are not real buyers." if source == "sample" else
                     "Measured from consenting, signed-in buyers since activity recording was enabled. Each buyer counts once "
                     "per area and signal in the last 30 completed UTC days. Saves include projects and areas; visits mean visit requests. "
                     "Searches use selected areas or exact area/project names, not broad result impressions. "
                     "Small groups are not published; other counts are shown as ranges. Totals deduplicate buyers across published "
                     "cells only. Areas overlap, so their counts must not be added. Today's activity appears from tomorrow; "
                     "no sample data or inferred buyer preferences are included.")}


# ---------- Leads ----------

def _lead_cities(session: Session, builder: Builder) -> list[str]:
    return sorted({r["city"] for r in builder_leads(session, builder.id)})


def _pick_city(session: Session, builder: Builder, user: User, city: str) -> tuple[list[str], str]:
    cities = _lead_cities(session, builder)
    if city in cities:
        return cities, city
    return cities, user.city if user.city in cities else (cities[0] if cities else "")


@router.get("/builder/leads")
def leads(city: str = Query("", max_length=40), builder_id: int | None = None, user: User = Depends(BUILDER),
          session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    requests = request_leads(session, builder)
    cities = sorted(set(_lead_cities(session, builder)) | {r["city"] for r in requests})
    city = city if city in cities else user.city if user.city in cities else cities[0] if cities else ""
    requests = [r for r in requests if r["city"] == city]
    now = datetime.utcnow()
    records = builder_leads(session, builder.id, city) if city else []
    workflow = [r for r in records if not r["sample"]]
    hours = []
    for r in workflow:
        start = next((a for a in r["Activities"] if a.action in {"Buyer enquiry submitted", "Partner referral submitted"}), None)
        reply = next((a for a in r["Activities"] if a.action in {"Contact attempted", "Contacted"}), None)
        if start and reply:
            hours.append(max(0, (reply.created_at - start.created_at).total_seconds() / 3600))
    contacted = [r for r in workflow if any(a.action in {"Contact attempted", "Contacted"} for a in r["Activities"])]
    visited = [r for r in workflow if any(a.action in {"Site visit scheduled", "Site visit completed"} for a in r["Activities"])]
    request_contacted = [r for r in requests if any(h["action"] in {"Contact attempted", "Contacted"} for h in r["history"])]
    request_visited = [r for r in requests if any(h["status"] in {"Site visit scheduled", "Site visit completed"} for h in r["history"])]
    for record in request_contacted:
        start = record["history"][0]
        reply = next(h for h in record["history"] if h["action"] in {"Contact attempted", "Contacted"})
        hours.append(max(0, (datetime.fromisoformat(reply["at"]) - datetime.fromisoformat(start["at"])).total_seconds() / 3600))
    return {
        "builder": {"id": builder.id, "name": builder.name}, "cities": cities, "city": city,
        "items": sorted([public_lead(r, now) for r in records] + requests, key=lambda r: r["last_activity"] or "", reverse=True),
        "metrics": {
            "workflow": len(workflow) + len(requests), "first_response_hours": round(sum(hours) / len(hours), 1) if hours else None,
            "visits": sum(r["status"] in {"Site visit scheduled", "Site visit completed"} for r in workflow + requests),
            "bookings": sum(r["status"] == "Booked" for r in workflow + requests),
            "closed": sum(r["status"] in {"Closed - lost", "Closed - cancelled"} for r in workflow + requests),
            "contacted": len(contacted) + len(request_contacted), "contacted_to_visit": sum(r in visited for r in contacted) + sum(r in request_visited for r in request_contacted),
            "visited": len(visited) + len(request_visited), "visit_to_booking": sum(r["status"] == "Booked" for r in visited + request_visited),
        },
        "options": {"statuses": LEAD_STATUSES, "actions": LEAD_ACTIONS},
    }


class LeadUpdate(BaseModel):
    status: str
    owner: str = Field("", max_length=80)
    action: str
    due_at: datetime | None = None
    visit_at: datetime | None = None
    note: str = Field("", max_length=500)


@router.post("/builder/leads/{lead_id}")
def lead_update(lead_id: int, body: LeadUpdate, builder_id: int | None = None, user: User = Depends(BUILDER),
                session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    lead = session.get(Lead, lead_id)
    if lead is None or lead.builder_id != builder.id or not owns_workflow(session, builder.id, session.get(Project, lead.project_id)):
        raise HTTPException(404, "We couldn't find that lead in your pipeline.")
    if body.status not in LEAD_STATUSES or body.action not in LEAD_ACTIONS:
        raise HTTPException(400, "Pick a status and an activity from the lists.")
    now = datetime.utcnow()
    lead.status, lead.assigned_to, lead.last_activity = body.status, body.owner.strip() or "Unassigned", now
    strip = lambda d: d.replace(tzinfo=None) if d else None  # noqa: E731  stored as naive, like Streamlit
    session.add(LeadActivity(lead_id=lead.id, actor_id=user.id, action=body.action, status_after=body.status,
                             note=body.note.strip(), due_at=strip(body.due_at), appointment_at=strip(body.visit_at),
                             created_at=now))
    session.add(AuditLog(actor_id=user.id, action="lead_workflow_updated",
                         detail=f"lead={lead.id}; status={body.status}; action={body.action}"))
    session.commit()
    record = next((r for r in builder_leads(session, builder.id) if r["id"] == lead.id), None)
    return public_lead(record) if record else {"id": lead.id}


@router.get("/builder/leads.csv")
def eligible_csv(city: str = Query("", max_length=40), locality: str = "", status: str = "", queue: str = "",
                 builder_id: int | None = None, user: User = Depends(BUILDER), session: Session = Depends(db)) -> Response:
    """Leads in the current view whose buyers gave builder-marketing consent."""
    builder = the_builder(session, user, builder_id)
    _, city = _pick_city(session, builder, user, city)
    now = datetime.utcnow()
    rows = []
    for r in builder_leads(session, builder.id, city) if city else []:
        if locality and r["locality"] != locality or status and r["status"] != status:
            continue
        if queue == "due" and not followup_due(r, now) or queue == "week" and (now - r["Lead"].last_activity).days > 7 \
                or queue == "visit" and r["status"] not in {"Site visit scheduled", "Negotiation"}:
            continue
        if r["marketing_eligible"]:
            rows.append([r["buyer_name"], r["city"], r["locality"], r["budget"], r["configuration"], r["timeline"],
                         r["project"], r["status"]])
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Buyer name", "City", "Locality", "Budget", "Configuration", "Timeline", "Project", "Status"])
    writer.writerows(rows)
    session.add(AuditLog(actor_id=user.id, action="eligible_leads_exported", detail=f"builder={builder.id}; rows={len(rows)}"))
    session.commit()
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="propclue-eligible-demo-leads.csv"'})


# ---------- Inventory ----------

@router.get("/builder/inventory")
def inventory(city: str = Query("", max_length=40), builder_id: int | None = None, user: User = Depends(BUILDER),
              session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    owned = workflow_ids(session, builder.id)
    cities = sorted(set(session.scalars(select(Project.city).where(Project.builder_id == builder.id, Project.id.in_(owned))).all()))
    city = city if city in cities else (user.city if user.city in cities else (cities[0] if cities else ""))
    projects = session.scalars(select(Project).where(Project.builder_id == builder.id, Project.city == city, Project.id.in_(owned))
                               .order_by(Project.name)).all()
    units = session.scalars(select(ProjectInventory).where(ProjectInventory.project_id.in_([p.id for p in projects]))
                            .order_by(ProjectInventory.unit_label)).all() if projects else []
    by_project: dict[int, list] = {}
    for u in units:
        by_project.setdefault(u.project_id, []).append({
            "id": u.id, "unit": u.unit_label, "availability": u.availability, "asking_price": u.asking_price,
            "source": u.source_name, "verification": u.verification_status, "updated_at": iso(u.updated_at)})
    return {"cities": cities, "city": city, "states": ["Available", "Reserved", "Sold"],
            "projects": [{"id": p.id, "name": p.name, "locality": p.locality.name if p.locality else "",
                          "units": by_project.get(p.id, [])} for p in projects]}


class UnitUpdate(BaseModel):
    availability: str = Field(pattern="^(Available|Reserved|Sold)$")


@router.post("/builder/inventory/{unit_id}")
def inventory_update(unit_id: int, body: UnitUpdate, builder_id: int | None = None, user: User = Depends(BUILDER),
                     session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    unit = session.get(ProjectInventory, unit_id)
    project = session.get(Project, unit.project_id) if unit else None
    if unit is None or not owns_workflow(session, builder.id, project):
        raise HTTPException(404, "We couldn't find that unit in your projects.")
    unit.availability, unit.source_name = body.availability, "Builder demo workflow"
    unit.verification_status, unit.updated_at = "Demo entry · not externally verified", datetime.utcnow()
    session.add(AuditLog(actor_id=user.id, action="demo_inventory_updated",
                         detail=f"project={project.id}; unit={unit.unit_label}; state={body.availability}"))
    session.commit()
    return {"id": unit.id, "availability": unit.availability, "source": unit.source_name,
            "verification": unit.verification_status, "updated_at": iso(unit.updated_at)}


# ---------- Campaign preview from leads (no message is sent) ----------

def _segment(session: Session, builder: Builder, city: str, locality: str, project: str, recency: str) -> tuple[list, list]:
    workflow = [r for r in builder_leads(session, builder.id, city) if not r["sample"]] if city else []
    segment = campaign_audience(workflow, locality or "Any locality", project or "Any project", days=RECENCY.get(recency))
    return workflow, segment


@router.get("/builder/audience")
def audience(city: str = Query("", max_length=40), locality: str = "", project: str = "", recency: str = "Last 30 days",
             builder_id: int | None = None, user: User = Depends(BUILDER), session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    _, city = _pick_city(session, builder, user, city)
    workflow, segment = _segment(session, builder, city, locality, project, recency)
    previews_query = select(Campaign).where(Campaign.builder_id == builder.id)
    if not demo_mode() and user.role != "admin":
        previews_query = previews_query.join(BuilderCampaignOwner, BuilderCampaignOwner.campaign_id == Campaign.id).where(BuilderCampaignOwner.user_id == user.id)
    previews = session.scalars(previews_query.order_by(Campaign.created_at.desc()).limit(10)).all()
    return {"city": city, "submitted": len(workflow), "eligible": len(segment),
            "localities": sorted({r["locality"] for r in workflow}), "projects": sorted({r["project"] for r in workflow}),
            "recency": list(RECENCY), "channels": CHANNELS,
            "segment": [{k: r[k] for k in ("ref", "buyer_name", "project", "locality", "budget", "configuration", "source", "status")}
                        for r in segment],
            "previews": [{"id": c.id, "name": c.name, "segment": c.segment, "audience": c.audience_size,
                          "eligible": c.eligible_count, "simulated_responses": c.simulated_clicks, "status": c.status,
                          "created_at": iso(c.created_at)} for c in previews]}


class Preview(BaseModel):
    city: str = Field("", max_length=40)
    name: str = Field("", max_length=140)
    channel: str
    locality: str = Field("", max_length=100)
    project: str = Field("", max_length=140)
    recency: str = "Last 30 days"
    message: str = Field("", max_length=1000)


@router.post("/builder/campaign-preview")
def campaign_preview(body: Preview, builder_id: int | None = None, user: User = Depends(BUILDER),
                     session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    if body.channel not in CHANNELS or body.recency not in RECENCY:
        raise HTTPException(400, "Pick a channel and a time window from the lists.")
    _, city = _pick_city(session, builder, user, body.city)
    workflow, segment = _segment(session, builder, city, body.locality, body.project, body.recency)
    if not segment:
        raise HTTPException(400, "No buyers with marketing consent match these filters. Widen the filters and try again.")
    name = body.name.strip() or "Untitled demo campaign"
    # Simulated response count, seeded the way Streamlit seeds it. Labelled as simulated in the UI.
    clicks = int(round(len(segment) * random.Random(len(segment) + len(name) + len(body.channel)).uniform(.12, .38)))
    c = Campaign(builder_id=builder.id, name=name[:140],
                 segment=f"{body.channel} · {body.locality or 'Any locality'} · {body.project or 'Any project'} · "
                         f"activity {body.recency} · consent eligible"[:120],
                 audience_size=len(workflow), eligible_count=len(segment), simulated_clicks=clicks, status="Simulated")
    session.add(c)
    session.flush()
    session.add(BuilderCampaignOwner(campaign_id=c.id, user_id=user.id))
    session.add(AuditLog(actor_id=user.id, action="campaign_simulated", detail=c.name))
    session.commit()
    return {"id": c.id, "name": c.name, "audience": len(workflow), "eligible": len(segment), "simulated_responses": clicks,
            "channel": body.channel}


# ---------- Channel partner ----------

APPROVED = {"Approved", "Approved · demo", "Approved · local demo"}
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _profile(session: Session, user: User) -> ChannelPartnerProfile | None:
    return session.scalar(select(ChannelPartnerProfile).where(ChannelPartnerProfile.user_id == user.id))


def _referrals(session: Session, user: User, builder_id: int) -> list[dict]:
    rows = session.scalars(select(LeadActivity).where(LeadActivity.actor_id == user.id,
                                                      LeadActivity.action == "Partner referral submitted")
                           .order_by(LeadActivity.created_at.desc())).all()
    out = []
    for a in rows:
        lead = session.get(Lead, a.lead_id)
        if lead and lead.builder_id == builder_id and owns_workflow(session, builder_id, session.get(Project, lead.project_id)):
            buyer, project = session.get(User, lead.buyer_id), session.get(Project, lead.project_id)
            out.append({"ref": f"PC-{lead.id:06d}", "buyer": buyer.name if buyer else "", "project": project.name if project else "",
                        "status": lead.status, "submitted": iso(a.created_at), "updated": iso(lead.last_activity),
                        "visit_at": iso(a.appointment_at)})
    return out


@router.get("/partner")
def partner(user: User = Depends(PARTNER), session: Session = Depends(db)) -> dict:
    profile = _profile(session, user)
    if not profile or not profile.builder_id or profile.status not in APPROVED:
        return {"approved": False, "status": profile.status if profile else "No partner profile"}
    builder = session.get(Builder, profile.builder_id)
    projects = session.scalars(select(Project).where(Project.builder_id == profile.builder_id,
        Project.id.in_(workflow_ids(session, profile.builder_id))).order_by(Project.name)).all()
    return {"approved": True, "status": profile.status, "company": profile.company_name,
            "builder": {"id": builder.id, "name": builder.name} if builder else None,
            "projects": [{"id": p.id, "name": p.name, "locality": p.locality.name if p.locality else "", "city": p.city}
                         for p in projects],
            "referrals": _referrals(session, user, profile.builder_id)}


class Referral(BaseModel):
    project_id: int
    buyer_name: str = Field(max_length=100)
    buyer_email: str = Field(max_length=180)
    visit_at: datetime | None = None
    note: str = Field("", max_length=500)
    consent: bool = False


@router.post("/partner/referrals")
def referral(body: Referral, user: User = Depends(PARTNER), session: Session = Depends(db)) -> dict:
    profile = _profile(session, user)
    if not profile or not profile.builder_id or profile.status not in APPROVED:
        raise HTTPException(403, "Referrals open once an admin approves your partner account.")
    email = body.buyer_email.strip().lower()
    if not body.buyer_name.strip() or not EMAIL.match(email):
        raise HTTPException(400, "Enter the buyer's name and a valid email.")
    if not body.consent:
        raise HTTPException(400, "Confirm the buyer agreed to share their details with this builder.")
    project = session.get(Project, body.project_id)
    if not owns_workflow(session, profile.builder_id, project):
        raise HTTPException(404, "Pick one of your builder's projects.")
    buyer = session.scalar(select(User).where(User.email == email))
    if buyer and buyer.role != "buyer":
        raise HTTPException(400, "That email belongs to a different kind of account. Ask the buyer for the email they use as a buyer.")
    if not buyer:
        buyer = User(role="buyer", name=body.buyer_name.strip(), email=email, city=project.city,
                     locality=project.locality.name if project.locality else project.city)
        session.add(buyer)
        session.flush()
    now = datetime.utcnow()
    lead = Lead(builder_id=project.builder_id, buyer_id=buyer.id, project_id=project.id, status="New", intent_score=0,
                intent_category="Low", last_activity=now, assigned_to="Unassigned")
    session.add(lead)
    session.flush()
    session.add(LeadActivity(lead_id=lead.id, actor_id=user.id, action="Partner referral submitted", status_after="New",
                             note=body.note.strip(), contact_channel="Email", share_contact=True,
                             due_at=now + timedelta(hours=24),
                             appointment_at=body.visit_at.replace(tzinfo=None) if body.visit_at else None, created_at=now))
    session.add(ConsentRecord(user_id=buyer.id, purpose="builder_contact", granted=True, recorded_at=now,
                              source="Channel partner referral consent"))
    session.add(AuditLog(actor_id=user.id, action="partner_referral_submitted",
                         detail=f"lead={lead.id}; project={project.id}; partner={user.id}"))
    session.commit()
    builder = session.get(Builder, profile.builder_id)
    return {"ref": f"PC-{lead.id:06d}", "builder": builder.name if builder else "",
            "referrals": _referrals(session, user, profile.builder_id)}
