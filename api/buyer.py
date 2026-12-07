"""Buyer endpoints for the React app: search, project page, compare, and the buyer's saved work.

Reads the PropClue catalogue through `source_data` (read-only Postgres) exactly as the Streamlit
app does, and writes favourites, searches, requests and comparisons to the shared app database
with the Streamlit modules, so an account sees the same things in both apps.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import enquiries
import demand_measurement as demand_events
import care_services as care
import floorplan3d
from buyer_features import save_area, set_listing_favourite
from comparison_logic import save_comparison
from database import AreaComparison, ListingComparison, ListingFavourite, SavedArea, User
from search_history import recent_searches, record_search
from project_access import demo_mode

from . import buyer_compare, buyer_data
from .builder_common import catalog
from .deps import db, optional_user, role

router = APIRouter(prefix="/api", tags=["buyer"])
buyer = role("buyer")
ALL_CITIES = "all"  # the search-history key when the buyer searches every city


def _catalogue() -> dict:
    try:
        return buyer_data.catalogue()
    except buyer_data.SourceUnavailable:
        raise HTTPException(503, "Project listings aren't available right now. Try again in a minute.")


def _listing(listing_id: int) -> dict:
    _catalogue()
    item = buyer_data.listing(listing_id)
    if item is None:
        raise HTTPException(404, "We couldn't find that project. It may have been removed from the catalogue.")
    return item


def _split(value: str) -> list[str]:
    return [v for v in (value or "").split(",") if v]


def _favourite_ids(session: Session, user: User | None) -> set[int]:
    if user is None:
        return set()
    return set(session.scalars(select(ListingFavourite.listing_id).where(ListingFavourite.user_id == user.id)).all())


# ---------- search ----------

@router.get("/catalogue")
def catalogue_search(q: str = Query("", max_length=120), city: str = "", areas: str = "", budget_min: float | None = None,
                     budget_max: float | None = None, types: str = "", statuses: str = "", builders: str = "",
                     documents: str = "", include_unpriced: bool = True, size: str = "", possession: str = "",
                     favourites: bool = False,
                     sort: str = Query("updated", pattern="^(updated|price_low|price_high|name)$"),
                     user: User | None = Depends(optional_user), session: Session = Depends(db)) -> dict:
    data = _catalogue()
    saved = _favourite_ids(session, user)
    items = data["items"]
    found = buyer_data.search(items, q=q, city=city, areas_=_split(areas), budget_min=budget_min, budget_max=budget_max,
                              types=_split(types), statuses=_split(statuses), builders=_split(builders),
                              documents=_split(documents), include_unpriced=include_unpriced, size=size, possession=possession,
                              favourites=saved if favourites else None, sort=sort)
    city = buyer_data.city_slug(city)
    scoped = [i for i in items if not city or i["city_slug"] == city]
    return {"items": [{**buyer_data.card(i), "favourite": i["id"] in saved} for i in found],
            "total": len(scoped), "cities": buyer_data.cities(), "facets": buyer_data.facets(items, city),
            "favourites": len(saved), "has_sample": any(i["sample_fields"] for i in found)}


class SearchIn(BaseModel):
    query: str = Field(max_length=200)
    city: str = Field("", max_length=100)


@router.get("/me/searches")
def my_searches(city: str = "", user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    return {"items": recent_searches(session, user.id, city or ALL_CITIES)}


@router.post("/me/searches")
def add_search(body: SearchIn, user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    record_search(session, user.id, body.city or ALL_CITIES, body.query)
    return {"items": recent_searches(session, user.id, body.city or ALL_CITIES)}


class DemandSearchIn(BaseModel):
    query: str = Field("", max_length=200)
    city: str = Field("", max_length=100)
    areas: list[str] = Field(default_factory=list, max_length=40)


@router.post("/me/demand/search")
def measure_search(body: DemandSearchIn, user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    data = _catalogue()
    for city, area in demand_events.search_areas(data, body.city, body.areas, body.query):
        demand_events.record(session, user, city, area, "searches")
    session.commit()
    return {"recorded": True}


class DemandSelectionIn(BaseModel):
    kind: str = Field(pattern="^(locality|project)$")
    id: str = Field(min_length=1, max_length=160)


@router.post("/me/demand/selection")
def measure_selection(body: DemandSelectionIn, user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    """Resolve the selected public entity on the server, never trust client-supplied area metadata."""
    recorded = False
    if body.kind == "locality":
        area = _catalogue()["areas"].get(body.id)
        if area:
            recorded = demand_events.record(session, user, area.get("city_slug"), body.id, "searches")
    else:
        import re
        if match := re.fullmatch(r"listing-(-?\d+)", body.id):
            recorded = demand_events.record_listing(session, user, _listing(int(match[1])), "searches")
    session.commit()
    return {"recorded": bool(recorded)}


# ---------- favourites ----------

@router.put("/me/favourites/{listing_id}")
def add_favourite(listing_id: int, user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    item = _listing(listing_id)
    try:
        demand_events.record_listing(session, user, item, "saves")
        set_listing_favourite(session, user.id, listing_id, item["city_slug"], item["name"], True)
    except SQLAlchemyError:
        session.rollback()
        raise HTTPException(500, "We couldn't save that favourite. Try again in a moment.")
    return {"favourite": True, "count": len(_favourite_ids(session, user))}


@router.delete("/me/favourites/{listing_id}")
def remove_favourite(listing_id: int, user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    for row in session.scalars(select(ListingFavourite).where(ListingFavourite.user_id == user.id,
                                                              ListingFavourite.listing_id == listing_id)).all():
        session.delete(row)
    session.commit()
    return {"favourite": False, "count": len(_favourite_ids(session, user))}


# ---------- one project ----------

@router.get("/listings/{listing_id}")
def listing_detail(listing_id: int, user: User | None = Depends(optional_user), session: Session = Depends(db)) -> dict:
    item = _listing(listing_id)
    requests = [_request(session, r) for r in enquiries.buyer_requests(session, user.id, listing_id)] if user else []
    return {**buyer_data.detail(item), "favourite": listing_id in _favourite_ids(session, user), "requests": requests,
            "slots": list(enquiries.SLOTS), "earliest_visit": enquiries.earliest_visit_date().isoformat(),
            "latest_visit": (date.today() + timedelta(days=60)).isoformat()}


def _job(pipeline_id: str) -> dict | None:
    from pipelines import ondemand
    job = ondemand.latest_job("project_context", pipeline_id)
    return {"status": job["status"], "message": job.get("message")} if job else None


@router.get("/listings/{listing_id}/nearby")
def nearby_status(listing_id: int) -> dict:
    """Has the pipeline worked out places near this project? The map API returns the places."""
    item = _listing(listing_id)
    if not item["pipeline_id"] or not item["on_map"]:
        return {"state": "no_location"}
    if not item["nearby_location_current"]:
        return {"state": "unavailable"}
    try:
        from pipelines import ondemand
        found = ondemand.project_context(item["pipeline_id"])
        job = _job(item["pipeline_id"])
    except Exception:
        return {"state": "unavailable"}
    if found:
        return {"state": "ready", "computed_at": found["computed_at"].isoformat() if found["computed_at"] else None}
    if job and job["status"] in ("queued", "running", "failed"):
        return {"state": job["status"]}
    return {"state": "missing"}


@router.post("/listings/{listing_id}/nearby")
def nearby_request(listing_id: int, user: User | None = Depends(optional_user)) -> dict:
    """Queue the work, as nearby.py does when the Streamlit Nearby tab opens."""
    item = _listing(listing_id)
    if not item["nearby_location_current"]:
        raise HTTPException(400, "Nearby places are not ready for this project's current map location.")
    if not item["pipeline_id"] or not item["on_map"]:
        raise HTTPException(400, "We don't have this project's location yet, so we can't work out what's nearby.")
    try:
        from pipelines import ondemand
        if ondemand.project_context(item["pipeline_id"]):
            return {"state": "ready"}
        job = _job(item["pipeline_id"])
        if not job or job["status"] not in ("queued", "running"):
            ondemand.enqueue("project_context", item["pipeline_id"], user.email if user else None)
    except Exception:
        raise HTTPException(503, "Nearby places aren't available right now. The rest of this project still works.")
    return {"state": "queued"}


@router.get("/listings/{listing_id}/area")
def listing_area(listing_id: int) -> dict:
    item = _listing(listing_id)
    if not item["area_slug"]:
        return {"area": None, "note": "This project isn't linked to a PropClue area yet, so there is no area report."}
    return {"area": buyer_data.area_summary(item["area_slug"]), "note": item["area_note"]}


@router.get("/areas")
def area_list(city: str = "") -> dict:
    _catalogue()
    return {"items": buyer_data.areas(city or None), "cities": buyer_data.cities()}


@router.get("/areas/{slug}")
def area_detail(slug: str) -> dict:
    _catalogue()
    found = buyer_data.area_summary(slug)
    if found is None:
        raise HTTPException(404, "We couldn't find that area.")
    return found


@router.get("/floorplan", response_class=HTMLResponse)
def floorplan() -> HTMLResponse:
    """The Streamlit sample 2 BHK in 3D, as a page the project page shows in a frame."""
    js = floorplan3d._JS.replace("export default async function(component)", "async function run(component)", 1)
    page = ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>Sample floor plan</title><style>html,body{margin:0;height:100%;background:#f4f1ec}"
            + floorplan3d._CSS + ".fp-shell{height:100vh;border-radius:0}</style></head><body>"
            + floorplan3d._HTML + "<script type='module'>" + js + "\nrun({parentElement: document.body});</script></body></html>")
    return HTMLResponse(page, headers={"Cache-Control": "public, max-age=3600"})


# ---------- site visits and enquiries ----------

class RequestIn(BaseModel):
    kind: str = Field(pattern="^(visit|enquiry)$")
    name: str = Field(max_length=100)
    phone: str = Field(max_length=20)
    email: str = Field(max_length=180)
    message: str = Field("", max_length=2000)
    topics: list[str] = Field(default_factory=list, max_length=6)
    visit_date: date | None = None
    visit_slot: str = Field("", max_length=40)
    visitors: int = Field(1, ge=1, le=10)
    consent: bool = False


TOPICS = ["Price sheet", "Floor plans", "Payment plan", "Loan offers", "Possession date", "Unit availability"]


@router.post("/listings/{listing_id}/requests")
def send_request(listing_id: int, body: RequestIn, user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    item = _listing(listing_id)
    if body.kind == "visit" and not item["take_visits"]:
        raise HTTPException(403, "The builder is not taking site visit requests for this project right now.")
    if body.kind == "enquiry" and not item["take_enquiries"]:
        raise HTTPException(403, "The builder is not taking enquiries for this project right now.")
    builder = item["builder"] or "the builder"
    problems = []
    if not body.name.strip():
        problems.append("Add your name.")
    if issue := enquiries.phone_problem(body.phone):
        problems.append(issue)
    if "@" not in body.email:
        problems.append("Add an email address.")
    topics = [t for t in body.topics if t in TOPICS]
    if body.kind == "enquiry" and not (body.message.strip() or topics):
        problems.append("Pick what you'd like, or type a question.")
    if body.kind == "visit":
        earliest, latest = enquiries.earliest_visit_date(), date.today() + timedelta(days=60)
        if not body.visit_date or not earliest <= body.visit_date <= latest:
            problems.append(f"Pick a visit date between {earliest:%d %b} and {latest:%d %b}.")
        if body.visit_slot not in enquiries.SLOTS:
            problems.append("Pick a time for the visit.")
    if not body.consent:
        problems.append(f"Tick the box so {builder} can contact you.")
    if problems:
        raise HTTPException(400, " ".join(problems))
    text = body.message.strip()
    if topics:
        text = ("Interested in: " + ", ".join(topics) + ".\n" + text).strip()
    listing = {"id": listing_id, "project_name": item["name"], "builder_name": item["builder"], "Locality": item["locality"] or ""}
    try:
        demand_events.record_listing(session, user, item, "visits" if body.kind == "visit" else "enquiries")
        row = enquiries.submit(session, user, listing, body.kind, name=body.name, phone=body.phone, email=body.email,
                               message=text, visit_date=body.visit_date, visit_slot=body.visit_slot, visitors=body.visitors,
                               listings=catalog()[1] if demo_mode() else None)
    except SQLAlchemyError:
        session.rollback()
        raise HTTPException(500, "Your request couldn't be sent just now. Try again in a moment.")
    done = (f"Visit requested for {body.visit_date:%a %d %b}, {body.visit_slot.split(',')[0].lower()}. "
            if body.kind == "visit" else "Enquiry sent. ") + \
        f"{builder} will get back to you, and you'll see updates under the bell at the top."
    return {"message": done, "request": _request(session, row)}


def _request(session: Session, r) -> dict:
    flow = [step.status for step in enquiries.FLOWS[r.kind]]
    status = enquiries._LEGACY.get(r.status, r.status)
    reached = flow.index(status) + 1 if status in flow else len(flow)
    return {
        "id": r.id, "kind": r.kind, "kind_label": enquiries.ACTIVE_LABEL[r.kind], "listing_id": r.listing_id,
        "project_name": r.project_name, "builder_name": r.builder_name, "locality": r.locality, "status": r.status,
        "open": enquiries.is_open(r), "closed": r.status == enquiries.CLOSED,
        "when": enquiries.when_text(r) if r.kind == "visit" or r.visit_date else None, "visitors": r.visitors,
        "message": r.message, "created_at": r.created_at.isoformat(), "updated_at": r.updated_at.isoformat(),
        "updated_text": enquiries.age_text(r.updated_at),
        "steps": [{"status": s, "done": i < reached} for i, s in enumerate(flow)],
        "care": care.summary(session, r),
        "events": [{"actor": e.actor, "status": e.status_after, "note": e.note, "at": e.created_at.isoformat()}
                   for e in enquiries.events(session, r.id)],
    }


@router.get("/me/requests")
def my_requests(user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    return {"items": [_request(session, r) for r in enquiries.buyer_requests(session, user.id)]}


# ---------- compare ----------

def _ids(value: str) -> list[int]:
    try:
        return [int(v) for v in _split(value)]
    except ValueError:
        raise HTTPException(400, "Project ids are numbers, separated by commas.")


@router.get("/compare/projects")
def compare_projects(ids: str = "") -> dict:
    _catalogue()
    return buyer_compare.projects(_ids(ids))


@router.get("/compare/areas")
def compare_areas(slugs: str = "") -> dict:
    _catalogue()
    return buyer_compare.areas(_split(slugs))


class Criteria(BaseModel):
    budget_cr: float = Field(1.5, gt=0, le=1000)
    commute_km: float = Field(10, gt=0, le=200)
    children: bool = True
    reputed_builder: bool = True
    school_km: float = Field(3, gt=0, le=100)
    hospital_km: float = Field(5, gt=0, le=100)
    transit_km: float = Field(2, gt=0, le=100)
    mall_km: float = Field(5, gt=0, le=100)


class Workplace(BaseModel):
    name: str = Field("", max_length=200)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class NeedsIn(BaseModel):
    ids: list[int] = Field(min_length=2, max_length=4)
    criteria: Criteria
    workplace: Workplace | None = None


def _snapshot(body: NeedsIn) -> dict:
    _catalogue()
    criteria = {**body.criteria.model_dump(), "work_slug": body.workplace.name if body.workplace else ""}
    snapshot = buyer_compare.needs(body.ids, criteria, body.workplace.model_dump() if body.workplace else None)
    if len(snapshot["results"]) < 2:
        raise HTTPException(400, "Pick at least two projects to score.")
    return snapshot


@router.post("/compare/needs")
def compare_needs(body: NeedsIn) -> dict:
    return _snapshot(body)


@router.post("/compare/needs/pdf")
def compare_needs_pdf(body: NeedsIn) -> Response:
    from property_comparison import snapshot_pdf
    pdf = snapshot_pdf(_snapshot(body))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="propclue-comparison-{date.today():%Y-%m-%d}.pdf"'})


@router.post("/me/comparisons")
def save_project_comparison(body: NeedsIn, user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    snapshot = _snapshot(body)
    try:
        row = save_comparison(session, user.id, snapshot["city_slug"], snapshot)
    except ValueError as error:
        raise HTTPException(400, str(error))
    except SQLAlchemyError:
        session.rollback()
        raise HTTPException(500, "The comparison couldn't be saved. Try again; your projects and needs are still here.")
    return {"id": row.id}


@router.delete("/me/comparisons/{comparison_id}")
def delete_project_comparison(comparison_id: int, user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    row = session.get(ListingComparison, comparison_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "We couldn't find that comparison.")
    session.delete(row)
    session.commit()
    return {"ok": True}


class AreasIn(BaseModel):
    slugs: list[str] = Field(min_length=2, max_length=3)


@router.post("/me/area-comparisons")
def save_area_comparison(body: AreasIn, user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    data = _catalogue()
    slugs = [s for s in dict.fromkeys(body.slugs) if s in data["areas"]]
    if len(slugs) < 2:
        raise HTTPException(400, "Pick at least two areas to save a comparison.")
    row = AreaComparison(user_id=user.id, city_slug=str(data["areas"][slugs[0]].get("city_slug")), area_slugs_json=json.dumps(slugs))
    session.add(row)
    session.commit()
    return {"id": row.id}


@router.delete("/me/area-comparisons/{comparison_id}")
def delete_area_comparison(comparison_id: int, user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    row = session.get(AreaComparison, comparison_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "We couldn't find that comparison.")
    session.delete(row)
    session.commit()
    return {"ok": True}


@router.put("/me/saved-areas/{slug}")
def add_saved_area(slug: str, user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    data = _catalogue()
    row = data["areas"].get(slug)
    if row is None:
        raise HTTPException(404, "We couldn't find that area.")
    demand_events.record(session, user, str(row.get("city_slug")), slug, "saves")
    save_area(session, user.id, str(row.get("city_slug")), slug, str(row["name"]))
    return {"saved": True}


@router.delete("/me/saved-areas/{slug}")
def remove_saved_area(slug: str, user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    for row in session.scalars(select(SavedArea).where(SavedArea.user_id == user.id, SavedArea.area_slug == slug)).all():
        session.delete(row)
    session.commit()
    return {"saved": False}


# ---------- the buyer's saved work ----------

def _when(moment: datetime) -> str:
    return moment.isoformat()


@router.get("/me/saved")
def my_saved(user: User = Depends(buyer), session: Session = Depends(db)) -> dict:
    try:
        data = buyer_data.catalogue()
    except buyer_data.SourceUnavailable:
        data = None
    favourites = []
    for row in session.scalars(select(ListingFavourite).where(ListingFavourite.user_id == user.id)
                               .order_by(ListingFavourite.saved_at.desc())).all():
        item = buyer_data.listing(row.listing_id) if data else None
        favourites.append({"listing_id": row.listing_id, "name": row.project_name, "city_slug": row.city_slug,
                           "saved_at": _when(row.saved_at), "card": buyer_data.card(item) if item else None})
    names = data["area_names"] if data else {}
    saved_areas = [{"slug": a.area_slug, "name": a.area_name, "city_slug": a.city_slug, "saved_at": _when(a.saved_at)}
                   for a in session.scalars(select(SavedArea).where(SavedArea.user_id == user.id).order_by(SavedArea.saved_at.desc())).all()]
    area_comparisons = []
    for c in session.scalars(select(AreaComparison).where(AreaComparison.user_id == user.id)
                             .order_by(AreaComparison.created_at.desc())).all():
        slugs = json.loads(c.area_slugs_json or "[]")
        area_comparisons.append({"id": c.id, "slugs": slugs, "names": [names.get(s, s.replace("-", " ").title()) for s in slugs],
                                 "city_slug": c.city_slug, "created_at": _when(c.created_at)})
    project_comparisons = []
    for c in session.scalars(select(ListingComparison).where(ListingComparison.user_id == user.id)
                             .order_by(ListingComparison.created_at.desc())).all():
        snapshot = json.loads(c.snapshot_json)
        results = sorted(snapshot.get("results", []), key=lambda r: (not r["over_budget"], r["final"], r["confidence"]), reverse=True)
        project_comparisons.append({"id": c.id, "ids": snapshot.get("listing_ids", []), "city_slug": c.city_slug,
                                    "created_at": _when(c.created_at), "criteria": snapshot.get("criteria", {}),
                                    "results": [{"id": r["id"], "name": r["name"], "final": r["final"], "fit": r["fit"],
                                                 "confidence": r["confidence"], "verdict": r["verdict"],
                                                 "over_budget": r["over_budget"]} for r in results]})
    requests = [_request(session, r) for r in enquiries.buyer_requests(session, user.id)]
    return {"favourites": favourites, "saved_areas": saved_areas, "area_comparisons": area_comparisons,
            "project_comparisons": project_comparisons, "requests": requests,
            "catalogue_available": data is not None}
