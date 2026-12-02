"""Builder routes: enquiries board, portfolio and listings, social campaigns.

Ported from builder_ui.py, portfolio_editor.py, campaign_studio.py and app.py
(show_portfolio_page). The workflow rules stay in those modules. This file only shapes JSON.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import builder_ui
import campaign_studio as cs
import enquiries as enq
import portfolio_editor as pe
from database import AuditLog, Builder, MarketObservation, Project, User
from gallery import project_photos

from .builder_common import (booking_history, builder_leads, catalog, completion, followup_due, iso,
                             own_catalog_rows, photos_by_listing, seed_workspace, the_builder)
from .deps import db, role

router = APIRouter()
BUILDER = role("builder")


# ---------- Enquiries ----------

def _column(status: str) -> str:
    return next((title for title, statuses, _, _ in builder_ui.COLUMNS if status in statuses), "Working")


def _enquiry(session: Session, item: enq.CatalogEnquiry, now: datetime) -> dict:
    flow = enq.FLOWS[item.kind]
    statuses = [s.status for s in flow]
    status = {"Visit offered": "Details shared"}.get(item.status, item.status)
    reached = statuses.index(status) + 1 if status in statuses else len(statuses)
    step = enq.next_step(item) if item.status != enq.CLOSED else None
    return {
        "id": item.id, "kind": item.kind, "kind_label": enq.ACTIVE_LABEL[item.kind], "status": item.status,
        "status_label": "Lost" if item.status == enq.CLOSED else item.status, "column": _column(item.status),
        "contact_name": item.contact_name, "sample": "(sample)" in item.contact_name, "phone": item.phone,
        "email": item.email, "project_name": item.project_name, "locality": item.locality, "message": item.message,
        "visit_date": iso(item.visit_date), "visit_slot": item.visit_slot, "visitors": item.visitors,
        "when": enq.when_text(item) if item.visit_date else None, "pickup_time": enq.pickup_time(item),
        "created_at": iso(item.created_at), "updated_at": iso(item.updated_at), "age": enq.age_text(item.created_at, now),
        "overdue": item.status == flow[0].status and now - item.created_at > builder_ui.REPLY_WITHIN,
        "steps_total": len(statuses), "steps_done": reached,
        "next": {"status": step.status, "action": step.action, "books_visit": step.status == "Confirmed" and item.kind == "enquiry"}
        if step else None,
        "can_close": item.status not in {enq.CLOSED, "Booked"},
        "events": [{"at": iso(e.created_at), "who": "Buyer" if e.actor == "buyer" else "Your team",
                    "status": "Lost" if e.status_after == enq.CLOSED else e.status_after, "note": e.note,
                    "age": enq.age_text(e.created_at, now)} for e in enq.events(session, item.id)],
    }


def _own_enquiry(session: Session, builder: Builder, enquiry_id: int) -> enq.CatalogEnquiry:
    item = session.get(enq.CatalogEnquiry, enquiry_id)
    if item is None or item.builder_key != enq.builder_key(builder.name):
        raise HTTPException(404, "We couldn't find that request on your board.")
    return item


@router.get("/builder/enquiries")
def enquiries_board(builder_id: int | None = None, user: User = Depends(BUILDER), session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    _, listings, _ = catalog()
    try:
        builder_ui.ensure_sample_requests(session, builder, listings)
    except Exception:
        session.rollback()
    now = datetime.utcnow()
    items = enq.builder_requests(session, builder)
    upcoming = [i for i in items if i.status == "Confirmed" and i.visit_date and i.visit_date >= date.today()]
    won = sum(i.status == "Booked" for i in items)
    decided = sum(i.status in {"Booked", enq.CLOSED} for i in items)
    _, stand_in = own_catalog_rows(builder)
    return {
        "builder": {"id": builder.id, "name": builder.name}, "stand_in_note": enq.STAND_IN_NOTE if stand_in else None,
        "columns": [title for title, *_ in builder_ui.COLUMNS],
        "metrics": {"waiting": sum(i.status in {"New", "Requested"} for i in items), "upcoming": len(upcoming),
                    "in_progress": sum(i.status in builder_ui.COLUMNS[1][1] for i in items), "won": won,
                    "win_rate": round(won / decided, 3) if decided else None},
        "items": [_enquiry(session, i, now) for i in items],
        "options": {"slots": list(enq.SLOTS), "close_reasons": builder_ui.CLOSE_REASONS, "docket_items": enq.DOCKET_ITEMS,
                    "cab_types": enq.CAB_TYPES, "loan_partners": enq.LOAN_PARTNERS,
                    "earliest_visit": iso(enq.earliest_visit_date())},
    }


class Advance(BaseModel):
    visit_date: date | None = None
    visit_slot: str = Field("", max_length=40)
    note: str = Field("", max_length=500)


@router.post("/builder/enquiries/{enquiry_id}/advance")
def enquiry_advance(enquiry_id: int, body: Advance, builder_id: int | None = None, user: User = Depends(BUILDER),
                    session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    item = _own_enquiry(session, builder, enquiry_id)
    if item.status == enq.CLOSED or enq.next_step(item) is None:
        raise HTTPException(400, "This request has no next step. It's already won or closed.")
    if body.visit_date and body.visit_date < enq.earliest_visit_date():
        raise HTTPException(400, "Pick a visit date from tomorrow onwards.")
    if body.visit_slot and body.visit_slot not in enq.SLOTS:
        raise HTTPException(400, "Pick one of the visit times on the list.")
    step = enq.advance(session, item, note=body.note.strip(), visit_date=body.visit_date, visit_slot=body.visit_slot)
    fill = {"builder": item.builder_name, "project": item.project_name, "phone": item.phone, "when": enq.when_text(item)}
    return {"item": _enquiry(session, item, datetime.utcnow()), "told": step.buyer_title.format(**fill) if step else ""}


class Close(BaseModel):
    reason: str = Field(max_length=120)


@router.post("/builder/enquiries/{enquiry_id}/close")
def enquiry_close(enquiry_id: int, body: Close, builder_id: int | None = None, user: User = Depends(BUILDER),
                  session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    item = _own_enquiry(session, builder, enquiry_id)
    if item.status in {enq.CLOSED, "Booked"}:
        raise HTTPException(400, "This request is already decided.")
    if body.reason not in builder_ui.CLOSE_REASONS:
        raise HTTPException(400, "Pick a reason from the list.")
    enq.close(session, item, body.reason)
    return {"item": _enquiry(session, item, datetime.utcnow())}


class Care(BaseModel):
    action: str = Field(pattern="^(docket|cab|reminder|location|loan)$")
    items: list[str] = []
    pickup: str = Field("", max_length=120)
    cab_type: str = Field("Sedan", max_length=20)
    partner: str = Field("", max_length=60)


@router.post("/builder/enquiries/{enquiry_id}/care")
def enquiry_care(enquiry_id: int, body: Care, builder_id: int | None = None, user: User = Depends(BUILDER),
                 session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    item = _own_enquiry(session, builder, enquiry_id)
    if item.status == enq.CLOSED:
        raise HTTPException(400, "This request is closed, so there's nothing to send.")
    if body.action in {"cab", "reminder"} and item.kind != "visit" and not item.visit_date:
        raise HTTPException(400, "Book a site visit first. Cabs and reminders are for visits.")
    result: dict = {}
    if body.action == "docket":
        enq.send_docket(session, item, body.items)
        message = "Docket sent. The buyer has been notified in PropClue."
    elif body.action == "cab":
        trip = enq.book_cab(session, item, body.pickup, body.cab_type)
        result["trip"] = trip
        message = f"Simulated cab booking: {trip['cab']} {trip['plate']} with {trip['driver']} at {trip['time']}."
    elif body.action == "reminder":
        enq.send_reminder(session, item)
        message = "Reminder sent in PropClue."
    elif body.action == "location":
        enq.share_location(session, item)
        message = "Directions sent in PropClue."
    else:
        partner = body.partner if body.partner in enq.LOAN_PARTNERS else enq.LOAN_PARTNERS[0]
        enq.connect_loan(session, item, partner)
        message = f"Loan advisor request noted for {partner}."
    return {"item": _enquiry(session, item, datetime.utcnow()), "message": message, **result}


@router.post("/builder/enquiries/sample")
def enquiry_sample(builder_id: int | None = None, user: User = Depends(BUILDER), session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    _, listings, _ = catalog()
    problem = builder_ui._add_sample(session, builder, listings)
    if problem:
        raise HTTPException(400, problem)
    return {"ok": True}


# ---------- Portfolio ----------

@router.get("/builder/portfolio")
def portfolio(city: str = Query("", max_length=40), project_id: int | None = None, builder_id: int | None = None,
              user: User = Depends(BUILDER), session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    seed_workspace(session, builder)
    cities = sorted(set(session.scalars(select(Project.city).where(Project.builder_id == builder.id)).all()))
    city = city if city in cities else (user.city if user.city in cities else (cities[0] if cities else ""))
    projects = session.scalars(select(Project).where(Project.builder_id == builder.id, Project.city == city)
                               .order_by(Project.name)).all()
    view = [p for p in projects if p.id == project_id] or projects
    ids = {p.id for p in view}
    names = {p.name for p in view}
    now = datetime.utcnow()
    records = [r for r in builder_leads(session, builder.id, city) if r["project_id"] in ids]
    inventory = 0
    for p in view:
        latest = session.scalar(select(MarketObservation).where(MarketObservation.locality_id == p.locality_id)
                                .order_by(MarketObservation.month.desc()).limit(1))
        share = max(1, session.scalar(select(func.count(Project.id)).where(Project.locality_id == p.locality_id)) or 1)
        inventory += int((latest.available_units if latest else 0) / share)
    requests = [r for r in enq.builder_requests(session, builder) if len(view) == len(projects) or r.project_name in names]
    campaigns = [c for c in session.scalars(select(cs.SocialCampaign).where(cs.SocialCampaign.builder_id == builder.id)).all()
                 if c.status != "Draft" and (len(view) == len(projects) or c.project_name in names)]
    history = booking_history(view)
    dates = [d for p in view for d in history[p.id]]
    today = date.today()

    def window(days: int, offset: int = 0) -> int:
        return sum(offset <= (today - d).days < offset + days for d in dates)

    return {
        "builder": {"id": builder.id, "name": builder.name}, "cities": cities, "city": city,
        "projects": [{"id": p.id, "name": p.name, "locality": p.locality.name if p.locality else ""} for p in projects],
        "selected": project_id if len(view) == 1 and len(projects) > 1 else None,
        "sample": {  # illustrative figures: no booking, construction or inventory system is connected
            "bookings_30": window(30), "bookings_prev_30": window(30, 30),
            "weeks": [window(7, 7 * w) for w in range(12, -1, -1)],
            "windows": {"Today": window(1), "7 days": window(7), "60 days": window(60), "90 days": window(90)},
            "completion": sorted([{"name": p.name, "pct": completion(p)} for p in view], key=lambda x: -x["pct"]),
            "units_available": inventory, "stages": dict(Counter(p.status for p in view)),
            "engaged_leads": sum((now - r["Lead"].last_activity).days <= 30 for r in records),
            "followups_due": sum(followup_due(r, now) for r in records),
        },
        "requests": {"waiting": sum(r.status in {"New", "Requested"} for r in requests),
                     "upcoming": sum(r.status == "Confirmed" and bool(r.visit_date) and r.visit_date >= today for r in requests),
                     "won": sum(r.status == "Booked" for r in requests)},
        "campaigns": {"live": sum(c.status == "Live" for c in campaigns),
                      "simulated_enquiries": sum(int(cs.live_numbers(c)["Enquiries"].sum()) for c in campaigns)},
        "counts": {"projects": len(projects), "leads": len(records)},
    }


def _listing(item: pe.PortfolioListing, photos: dict, activity: dict) -> dict:
    data = json.loads(item.data_json or "{}")
    shots = project_photos(item.listing_id, photos.get(item.listing_id, []))[0] if item.listing_id else []
    score, missing = pe.completeness(data, len(shots))
    return {"id": item.id, "listing_id": item.listing_id, "name": item.name, "status": item.status, "data": data,
            "updated_at": iso(item.updated_at), "photo_count": len(shots), "cover": shots[0]["thumb"] if shots else None,
            "photos": [{"thumb": s["thumb"], "label": s["label"]} for s in shots[:12]],
            "representative": bool(shots) and shots[0]["label"] != "Project photo",
            "score": score, "missing": missing, "activity": activity.get(item.name.casefold(), {})}


@router.get("/builder/listings")
def listings(builder_id: int | None = None, user: User = Depends(BUILDER), session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    _, catalog_rows, _ = catalog()
    try:
        pe.ensure_listings(session, builder, catalog_rows)
    except Exception:
        session.rollback()
    photos = photos_by_listing()
    activity = pe._activity(session, builder)
    items = session.scalars(select(pe.PortfolioListing).where(pe.PortfolioListing.builder_id == builder.id)
                            .order_by(pe.PortfolioListing.status, pe.PortfolioListing.name)).all()
    _, stand_in = own_catalog_rows(builder)
    return {"items": [_listing(i, photos, activity) for i in items], "stand_in_note": enq.STAND_IN_NOTE if stand_in else None,
            "blank": pe._prefill({}),
            "options": {"stages": pe.STAGES, "types": pe.TYPES, "amenities": pe.AMENITIES, "banks": pe.BANKS,
                        "documents": pe.DOCUMENTS, "configurations": ["1 BHK", "2 BHK", "2.5 BHK", "3 BHK", "3.5 BHK",
                                                                     "4 BHK", "5 BHK", "Villa", "Plot"]}}


class ListingBody(BaseModel):
    status: str = Field("Inactive", pattern="^(Active|Inactive|Draft)$")
    data: dict


_FILE_KEYS = ("photos", "floor_plans", "model_3d", "brochure", "documents")


def _clean(data: dict, previous: dict | None = None) -> dict:
    if len(json.dumps(data, default=str)) > 40_000:
        raise HTTPException(400, "Those details are too long to save. Shorten the description or the unit list.")
    name = str(data.get("name") or "").strip()[:200]
    if not name:
        raise HTTPException(400, "Give the project a name before you save.")
    clean = {**pe._prefill({}), **data, "name": name}
    for key in _FILE_KEYS:  # uploads are preview-only here: keep whatever was already saved, add nothing
        clean[key] = (previous or {}).get(key) or ({} if key == "documents" else [])
    clean["units"] = [u for u in (data.get("units") or []) if isinstance(u, dict)][:30]
    return clean


@router.post("/builder/listings")
def listing_create(body: ListingBody, builder_id: int | None = None, user: User = Depends(BUILDER),
                   session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    data = _clean(body.data)
    item = pe.PortfolioListing(builder_id=builder.id, name=data["name"], status=body.status,
                               data_json=json.dumps(data, default=str), updated_at=datetime.utcnow())
    session.add(item)
    session.commit()
    return _listing(item, {}, {})


def _own_listing(session: Session, builder: Builder, listing_id: int) -> pe.PortfolioListing:
    item = session.get(pe.PortfolioListing, listing_id)
    if item is None or item.builder_id != builder.id:
        raise HTTPException(404, "We couldn't find that listing in your portfolio.")
    return item


@router.put("/builder/listings/{listing_id}")
def listing_save(listing_id: int, body: ListingBody, builder_id: int | None = None, user: User = Depends(BUILDER),
                 session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    item = _own_listing(session, builder, listing_id)
    data = _clean(body.data, json.loads(item.data_json or "{}"))
    item.name, item.status, item.data_json, item.updated_at = data["name"], body.status, json.dumps(data, default=str), datetime.utcnow()
    session.commit()
    return _listing(item, photos_by_listing(), pe._activity(session, builder))


class Live(BaseModel):
    live: bool


@router.patch("/builder/listings/{listing_id}/live")
def listing_live(listing_id: int, body: Live, builder_id: int | None = None, user: User = Depends(BUILDER),
                 session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    item = _own_listing(session, builder, listing_id)
    item.status, item.updated_at = ("Active" if body.live else "Inactive"), datetime.utcnow()
    session.commit()
    return {"id": item.id, "status": item.status}


# ---------- Campaigns (simulated: nothing is posted, no money is spent) ----------

def _numbers(c: cs.SocialCampaign, now: datetime) -> list[dict]:
    frame = cs.live_numbers(c, now)
    return [{k: (None if v != v else (int(v) if isinstance(v, (int, float)) else v)) for k, v in row.items()}
            for row in frame.to_dict("records")]


def _campaign(c: cs.SocialCampaign, now: datetime, detail: bool = False) -> dict:
    platforms = cs._platforms(c)
    numbers = _numbers(c, now) if c.status != "Draft" else []
    progress = cs._progress(c, now)
    out = {
        "id": c.id, "project_name": c.project_name, "listing_id": c.listing_id, "goal": c.goal, "tone": c.tone,
        "platforms": platforms, "budget_per_day": c.budget_per_day, "days": c.days, "status": c.status,
        "sample": cs._is_sample(c), "progress": round(progress, 4), "created_at": iso(c.created_at),
        "day": min(c.days, int(cs._elapsed(c, now) // cs._day(c)) + (1 if c.status != "Draft" else 0)),
        "clock": "Sample campaign: a campaign day passes every hour" if cs._is_sample(c) else "A campaign day passes every minute",
        "totals": {k: sum(int(r.get(k) or 0) for r in numbers) for k in ("People reached", "Clicks", "Enquiries", "Spent (₹)")},
        "spark": [round(max(0.0, cs._curve(progress * (k + 1) / 12, c.id) - cs._curve(progress * k / 12, c.id)), 4)
                  for k in range(12)],
    }
    if detail:
        posts = json.loads(c.posts_json or "{}")
        posts.pop("_sample", None)
        out.update({"numbers": numbers, "posts": posts, "photos": json.loads(c.photos_json or "{}"),
                    "stages": cs.STAGES, "cta": cs.GOALS.get(c.goal, "")})
    return out


def _own_campaign(session: Session, builder: Builder, campaign_id: int) -> cs.SocialCampaign:
    c = session.get(cs.SocialCampaign, campaign_id)
    if c is None or c.builder_id != builder.id:
        raise HTTPException(404, "We couldn't find that campaign.")
    return c


def _campaign_projects(builder: Builder) -> tuple[list[dict], dict[int, dict], bool]:
    own, stand_in = own_catalog_rows(builder)
    rows = {int(r["id"]): r for r in own.to_dict("records")}
    options = [{"id": i, "name": str(r["project_name"]),
                "locality": str(r.get("locality_slug") or "").replace("-", " ").title()} for i, r in rows.items()]
    return options, rows, stand_in


@router.get("/builder/campaigns")
def campaigns(builder_id: int | None = None, user: User = Depends(BUILDER), session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    _, listings_frame, _ = catalog()
    try:
        cs.ensure_sample_campaigns(session, builder, listings_frame, photos_by_listing())
    except Exception:
        session.rollback()
    now = datetime.utcnow()
    rows = session.scalars(select(cs.SocialCampaign).where(cs.SocialCampaign.builder_id == builder.id)
                           .order_by(cs.SocialCampaign.created_at.desc())).all()
    for c in rows:  # live campaigns whose time is up finish on their own, as in Streamlit
        if c.status == "Live" and cs._progress(c, now) >= 1:
            c.live_seconds, c.status, c.resumed_at = c.days * cs._day(c), "Completed", None
            session.commit()
    items = [_campaign(c, now) for c in rows]
    launched = [c for c in rows if c.status != "Draft"]
    reach = sum(i["totals"]["People reached"] for i in items)
    enquiries = sum(i["totals"]["Enquiries"] for i in items)
    spent = sum(i["totals"]["Spent (₹)"] for i in items)
    minute_ago = sum(int(cs.live_numbers(c, now - timedelta(seconds=60))["Enquiries"].sum()) for c in launched)
    feed = []
    for c in launched:
        elapsed = cs._elapsed(c, now)
        feed += [(t, c, p) for t, p in cs._enquiry_times(c) if t <= elapsed]
    feed.sort(key=lambda e: -(e[1].created_at.timestamp() + e[0]))
    options, _, stand_in = _campaign_projects(builder)
    return {
        "items": items, "columns": [name for name, *_ in cs.COLUMNS],
        "kpis": {"live": sum(c.status == "Live" for c in rows), "reach": reach, "enquiries": enquiries,
                 "last_minute": max(0, enquiries - minute_ago), "spent": spent,
                 "cost_per_enquiry": round(spent / enquiries) if enquiries else None},
        "feed": [{"platform": p, "project_name": c.project_name, "day": int(t // cs._day(c)) + 1, "campaign_id": c.id}
                 for t, c, p in feed[:9]],
        "projects": options, "stand_in_note": enq.STAND_IN_NOTE if stand_in else None,
        "options": {"platforms": {k: {"colour": v["colour"], "format": v["format"], "limit": v["limit"]} for k, v in cs.PLATFORMS.items()},
                    "goals": cs.GOALS, "tones": cs.TONES},
    }


@router.get("/builder/campaigns/{campaign_id}")
def campaign_detail(campaign_id: int, builder_id: int | None = None, user: User = Depends(BUILDER),
                    session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    return _campaign(_own_campaign(session, builder, campaign_id), datetime.utcnow(), detail=True)


class DraftBody(BaseModel):
    listing_id: int
    platforms: list[str]
    goal: str
    tone: str


def _check_setup(body: DraftBody) -> None:
    if not body.platforms or any(p not in cs.PLATFORMS for p in body.platforms):
        raise HTTPException(400, "Pick at least one platform from the list.")
    if body.goal not in cs.GOALS or body.tone not in cs.TONES:
        raise HTTPException(400, "Pick a goal and a tone from the lists.")


@router.post("/builder/campaigns/draft")
def campaign_draft(body: DraftBody, builder_id: int | None = None, user: User = Depends(BUILDER),
                   session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    _check_setup(body)
    _, rows, _ = _campaign_projects(builder)
    row = rows.get(body.listing_id)
    if row is None:
        raise HTTPException(404, "Pick one of your projects.")
    shots, representative = project_photos(body.listing_id, photos_by_listing().get(body.listing_id, []))
    return {"posts": cs.draft_posts(row, body.platforms, body.goal, body.tone),
            "photos": [{"thumb": s["thumb"], "label": s["label"]} for s in shots[:8]], "representative": representative,
            "headline": f"{row['project_name']} · {cs._price(row)}", "handle": str(row.get("builder_name") or builder.name),
            "cta": cs.GOALS[body.goal]}


class CampaignBody(DraftBody):
    budget_per_day: int = Field(ge=500, le=200_000)
    days: int = Field(ge=3, le=30)
    posts: dict[str, str]
    photos: dict[str, str] = {}
    launch: bool = False


@router.post("/builder/campaigns")
def campaign_create(body: CampaignBody, builder_id: int | None = None, user: User = Depends(BUILDER),
                    session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    _check_setup(body)
    _, rows, _ = _campaign_projects(builder)
    row = rows.get(body.listing_id)
    if row is None:
        raise HTTPException(404, "Pick one of your projects.")
    posts = {p: str(body.posts.get(p, ""))[:cs.PLATFORMS[p]["limit"]] for p in body.platforms}
    photos = {p: u[:600] for p, u in body.photos.items() if p in body.platforms and isinstance(u, str) and u.startswith("https://")}
    c = cs.SocialCampaign(builder_id=builder.id, listing_id=body.listing_id, project_name=str(row["project_name"]),
                          goal=body.goal, tone=body.tone, platforms_json=json.dumps(body.platforms), posts_json=json.dumps(posts),
                          photos_json=json.dumps(photos), budget_per_day=body.budget_per_day, days=body.days,
                          status="Live" if body.launch else "Draft", resumed_at=datetime.utcnow() if body.launch else None)
    session.add(c)
    session.add(AuditLog(actor_id=user.id, action="social_campaign_" + ("launched" if body.launch else "drafted"),
                         detail=c.project_name))
    if body.launch:
        enq.notify(session, user.id, f"Campaign live: {c.project_name}",
                   f"{c.goal} on {len(body.platforms)} platforms for {c.days} days. This is a simulation.", "builder-campaigns")
    session.commit()
    return _campaign(c, datetime.utcnow(), detail=True)


@router.post("/builder/campaigns/{campaign_id}/{action}")
def campaign_action(campaign_id: int, action: str, builder_id: int | None = None, user: User = Depends(BUILDER),
                    session: Session = Depends(db)) -> dict:
    builder = the_builder(session, user, builder_id)
    c = _own_campaign(session, builder, campaign_id)
    allowed = {"launch": {"Draft"}, "pause": {"Live"}, "resume": {"Paused"}, "end": {"Live", "Paused"}}
    if action not in allowed:
        raise HTTPException(404, "That isn't something a campaign can do.")
    if c.status not in allowed[action]:
        raise HTTPException(400, f"A {c.status.lower()} campaign can't {action}.")
    if action in {"launch", "resume"}:
        c.status, c.resumed_at = "Live", datetime.utcnow()
    else:
        c.live_seconds, c.status, c.resumed_at = int(cs._elapsed(c)), "Paused" if action == "pause" else "Completed", None
    session.add(AuditLog(actor_id=user.id, action=f"social_campaign_{action}", detail=c.project_name))
    session.commit()
    return _campaign(c, datetime.utcnow())
