"""Staff review queue and persisted, access-controlled supporting documents."""
from __future__ import annotations

import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from database import Builder, User
from portfolio_editor import PortfolioListing
from . import listing_review as rules
from .deps import db, optional_user, role
from .models import ListingDocument, ListingDocumentOwner, ListingPublication, ListingRevision

router = APIRouter()
ADMIN, BUILDER = role("admin"), role("builder")


def revision_json(session, revision):
    item = session.get(PortfolioListing, revision.listing_id)
    builder = session.get(Builder, item.builder_id)
    state = session.get(ListingPublication, item.id)
    previous = session.get(ListingRevision, state.approved_revision_id) if state and state.approved_revision_id else None
    data = json.loads(revision.data_json)
    reviewer = session.get(User, revision.reviewed_by) if revision.reviewed_by else None
    return {"id": revision.id, "listing_id": item.id, "builder": builder.name, "name": data["name"],
            "status": revision.status, "data": data, "documents": rules.documents(session, data, builder.id),
            "submitted_at": revision.submitted_at, "reviewed_at": revision.reviewed_at,
            "reviewed_by": reviewer.name if reviewer else None, "note": revision.note,
            "approved_data": json.loads(previous.data_json) if previous else None,
            "live": rules.summary(session, item)["live"]}


@router.get("/admin/listing-reviews")
def queue(status: str = Query("pending", pattern="^(pending|approved|sent_back|rejected|all)$"),
          user: User = Depends(ADMIN), session: Session = Depends(db)):
    query = select(ListingRevision)
    if status != "all":
        query = query.where(ListingRevision.status == status)
    rows = session.scalars(query.order_by(ListingRevision.submitted_at.desc(), ListingRevision.id.desc()).limit(250)).all()
    return {"items": [revision_json(session, row) for row in rows]}


class Decision(BaseModel):
    decision: str = Field(pattern="^(approved|sent_back|rejected)$")
    note: str = Field("", max_length=2000)
    rera_checked: bool = False
    documents_checked: bool = False


@router.post("/admin/listing-reviews/{revision_id}/decision")
def decide(revision_id: int, body: Decision, user: User = Depends(ADMIN), session: Session = Depends(db)):
    revision = session.get(ListingRevision, revision_id)
    if revision is None:
        raise HTTPException(404, "That review submission couldn't be found.")
    if body.decision == "approved" and not (body.rera_checked and body.documents_checked):
        raise HTTPException(400, "Confirm that you checked the RERA number and supporting documents before approving.")
    rules.review(session, revision, user, body.decision, body.note)
    session.expire_all()
    return revision_json(session, session.get(ListingRevision, revision_id))


@router.post("/builder/listing-documents")
def upload_document(listing_id: int = Form(...), kind: str = Form(...), file: UploadFile = File(...),
                    user: User = Depends(BUILDER), session: Session = Depends(db)):
    # Compatibility alias; all new uploads are listing-bound and stored in GCS.
    from .listing_assets import upload
    return upload(listing_id, kind, file, user, session)


@router.get("/listing-documents/{document_id}")
def document(document_id: str, user: User | None = Depends(optional_user), session: Session = Depends(db)):
    doc = session.get(ListingDocument, document_id)
    if doc is None:
        raise HTTPException(404, "Document not found.")
    from project_access import demo_mode
    owner = session.get(ListingDocumentOwner, doc.id)
    allowed = user and (user.role == "admin" or (user.role == "builder" and user.builder_id == doc.builder_id
                                               and (demo_mode() or owner and owner.user_id == user.id)))
    if not allowed:
        url = f"{rules.DOCUMENT_PREFIX}{doc.id}"
        allowed = any(url in (p["data"].get("documents") or {}).values()
                      for p in rules.public_rows() if p["visible"] and p["data"])
    if not allowed:
        raise HTTPException(404, "Document not found.")
    return Response(doc.content, media_type=doc.content_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(doc.filename, safe='')}",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})
