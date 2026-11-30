"""Builder project claims, staff confirmation, and explicit legacy workspace links."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

import enquiries
from database import AuditLog, Builder, Project, User
from project_access import demo_mode
from .builder_common import catalog, the_builder
from .deps import db, role
from .models import BuilderProjectAssignment, BuilderProjectClaim, ListingRevision

router = APIRouter()
BUILDER, ADMIN = role("builder"), role("admin")


def catalogue_rows():
    _, rows, available = catalog()
    if not available:
        raise HTTPException(503, "The project catalogue is unavailable. Please try again shortly.")
    return rows


def project_row(listing_id):
    rows = catalogue_rows()
    found = rows[rows["id"].astype(int) == listing_id]
    if found.empty:
        raise HTTPException(404, "This project is no longer in the catalogue.")
    return found.iloc[0].to_dict()


def save(session):
    try:
        session.commit()
    except (IntegrityError, StaleDataError):
        session.rollback()
        raise HTTPException(409, "The claim or project assignment changed. Refresh and try again.")


def claim_json(session, claim, staff=False):
    result = {"id": claim.id, "catalogue_id": claim.catalogue_id, "project_name": claim.project_name,
              "catalogue_builder": claim.catalogue_builder, "city": claim.city, "evidence": claim.evidence,
              "status": claim.status, "note": claim.note, "version": claim.version,
              "submitted_at": claim.submitted_at, "reviewed_at": claim.reviewed_at}
    if staff:
        builder = session.get(Builder, claim.builder_id)
        user = session.get(User, claim.submitted_by)
        result.update(builder=builder.name, claimant=user.name, email=user.email,
            workspaces=[{"id": p.id, "name": p.name, "city": p.city} for p in session.scalars(
                select(Project).where(Project.builder_id == claim.builder_id).order_by(Project.name))])
    return result


@router.get("/builder/project-catalogue")
def browse(q: str = Query("", max_length=120), offset: int = Query(0, ge=0),
           user: User = Depends(BUILDER), session: Session = Depends(db)):
    builder = the_builder(session, user)
    rows = catalogue_rows()
    needle = q.strip().casefold()
    records = [r for r in rows.to_dict("records") if not needle or any(needle in str(r.get(k) or "").casefold()
               for k in ("project_name", "builder_name", "city_slug", "locality_slug"))]
    owners = {a.catalogue_id: session.get(BuilderProjectClaim, a.claim_id).submitted_by for a in session.scalars(select(BuilderProjectAssignment))}
    claims = {c.catalogue_id: c.status for c in session.scalars(select(BuilderProjectClaim).where(BuilderProjectClaim.submitted_by == user.id))}
    return {"items": [{"id": int(r["id"]), "name": str(r["project_name"]), "builder": str(r.get("builder_name") or ""),
        "city": str(r.get("city_slug") or ""), "locality": str(r.get("locality_slug") or ""),
        "ownership": "yours" if owners.get(int(r["id"])) == user.id else "assigned" if int(r["id"]) in owners else "unassigned",
        "claim_status": claims.get(int(r["id"]))} for r in records[offset:offset + 50]], "total": len(records), "offset": offset}


@router.get("/builder/project-claims")
def mine(user: User = Depends(BUILDER), session: Session = Depends(db)):
    builder = the_builder(session, user)
    claims = session.scalars(select(BuilderProjectClaim).where(BuilderProjectClaim.builder_id == builder.id, BuilderProjectClaim.submitted_by == user.id)
                             .order_by(BuilderProjectClaim.submitted_at.desc())).all()
    return {"items": [claim_json(session, c) for c in claims], "demo_mode": demo_mode()}


class ClaimBody(BaseModel):
    catalogue_id: int = Field(gt=0)
    evidence: str = Field(min_length=1, max_length=2000)


@router.post("/builder/project-claims")
def claim(body: ClaimBody, user: User = Depends(BUILDER), session: Session = Depends(db)):
    builder = the_builder(session, user)
    if not body.evidence.strip():
        raise HTTPException(400, "Explain your connection to this project so staff can check your claim.")
    row = project_row(body.catalogue_id)
    if session.get(BuilderProjectAssignment, body.catalogue_id):
        raise HTTPException(409, "This project already has a confirmed builder. Contact PropClue staff if it needs correcting.")
    existing = session.scalar(select(BuilderProjectClaim).where(BuilderProjectClaim.builder_id == builder.id,
        BuilderProjectClaim.catalogue_id == body.catalogue_id).with_for_update())
    if existing and existing.submitted_by != user.id and existing.status not in {"rejected", "revoked"}:
        raise HTTPException(409, "Another account at your company has a claim for this project. Contact PropClue staff.")
    if existing and existing.status not in {"rejected", "revoked"}:
        raise HTTPException(409, "You already have an active claim for this project.")
    item = existing or BuilderProjectClaim(builder_id=builder.id, catalogue_id=body.catalogue_id)
    if existing:
        import json
        session.add(AuditLog(actor_id=user.id, action="project_claim_resubmitted", detail=json.dumps({
            "claim_id": existing.id, "previous_account": existing.submitted_by, "previous_status": existing.status,
            "previous_evidence": existing.evidence, "previous_note": existing.note})))
    item.project_name, item.catalogue_builder = str(row["project_name"]), str(row.get("builder_name") or "")
    item.city, item.evidence, item.status = str(row.get("city_slug") or ""), body.evidence.strip(), "pending"
    item.submitted_by, item.submitted_at = user.id, datetime.utcnow()
    item.reviewed_by, item.reviewed_at, item.note = None, None, ""
    session.add(item)
    session.add(AuditLog(actor_id=user.id, action="project_claim_submitted", detail=f"catalogue={body.catalogue_id}; builder={builder.id}"))
    save(session)
    return claim_json(session, item)


@router.get("/admin/project-claims")
def queue(status: str = Query("pending", pattern="^(pending|approved|rejected|revoked|all)$"),
          user: User = Depends(ADMIN), session: Session = Depends(db)):
    query = select(BuilderProjectClaim)
    if status != "all": query = query.where(BuilderProjectClaim.status == status)
    return {"items": [claim_json(session, c, True) for c in session.scalars(query.order_by(BuilderProjectClaim.submitted_at))]}


class Decision(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    version: int = Field(ge=1)
    note: str = Field("", max_length=2000)
    workflow_project_id: int | None = None


def locked_claim(session, claim_id, version):
    item = session.scalar(select(BuilderProjectClaim).where(BuilderProjectClaim.id == claim_id).with_for_update())
    if item is None: raise HTTPException(404, "Claim not found.")
    if item.version != version: raise HTTPException(409, "This claim has changed. Refresh the queue.")
    return item


def notify(session, item, actor, action, note):
    enquiries.notify(session, item.submitted_by, f"{item.project_name}: claim {action}", note, "builder/projects")
    session.add(AuditLog(actor_id=actor.id, action=f"project_claim_{action}", detail=f"claim={item.id}; catalogue={item.catalogue_id}; {note}"))


@router.post("/admin/project-claims/{claim_id}/decision")
def decide(claim_id: int, body: Decision, user: User = Depends(ADMIN), session: Session = Depends(db)):
    item = locked_claim(session, claim_id, body.version)
    if item.status != "pending": raise HTTPException(409, "This claim has already been decided.")
    if body.decision == "rejected" and not body.note.strip():
        raise HTTPException(400, "Explain why the claim is being sent back.")
    if body.decision == "approved":
        project_row(item.catalogue_id)  # Do not grant access to a deleted or unavailable catalogue entry.
        if session.get(BuilderProjectAssignment, item.catalogue_id):
            raise HTTPException(409, "This project already has a confirmed builder.")
        workspace = session.get(Project, body.workflow_project_id) if body.workflow_project_id else None
        if body.workflow_project_id and (workspace is None or workspace.builder_id != item.builder_id):
            raise HTTPException(400, "Choose an existing project workspace belonging to this builder.")
        session.add(BuilderProjectAssignment(catalogue_id=item.catalogue_id, builder_id=item.builder_id, claim_id=item.id,
            workflow_project_id=body.workflow_project_id, approved_by=user.id))
    item.status, item.note, item.reviewed_by, item.reviewed_at = body.decision, body.note.strip(), user.id, datetime.utcnow()
    notify(session, item, user, body.decision, item.note or "Your project assignment is confirmed. You can now see its enquiries and manage its listing.")
    save(session)
    return claim_json(session, item, True)


class Revoke(BaseModel):
    version: int = Field(ge=1)
    note: str = Field(min_length=1, max_length=2000)


@router.post("/admin/project-claims/{claim_id}/revoke")
def revoke(claim_id: int, body: Revoke, user: User = Depends(ADMIN), session: Session = Depends(db)):
    item = locked_claim(session, claim_id, body.version)
    assignment = session.get(BuilderProjectAssignment, item.catalogue_id)
    if item.status != "approved" or not assignment or assignment.claim_id != item.id:
        raise HTTPException(409, "This claim has no current assignment to revoke.")
    if not body.note.strip(): raise HTTPException(400, "Explain why access is being removed.")
    session.delete(assignment)
    from portfolio_editor import PortfolioListing
    copies = select(PortfolioListing.id).where(PortfolioListing.listing_id == item.catalogue_id)
    session.execute(update(ListingRevision).where(ListingRevision.listing_id.in_(copies),
        ListingRevision.submitted_by == item.submitted_by, ListingRevision.status == "pending").values(status="superseded"))
    item.status, item.note, item.reviewed_by, item.reviewed_at = "revoked", body.note.strip(), user.id, datetime.utcnow()
    notify(session, item, user, "revoked", item.note)
    save(session)
    return claim_json(session, item, True)
