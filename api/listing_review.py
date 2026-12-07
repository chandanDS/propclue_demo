"""Listing review rules. Drafts never serve as public data or pipeline inputs."""
from __future__ import annotations

import json
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm.exc import StaleDataError

import enquiries
from database import AuditLog, Builder, SessionLocal, User
from portfolio_editor import DOCUMENTS, PortfolioListing
from .models import ListingDocument, ListingPublication, ListingRevision
from project_access import demo_mode, owns_catalogue, owner_account_id

DOCUMENT_PREFIX = "/api/listing-documents/"


def commit(session):
    try:
        session.commit()
    except StaleDataError:
        session.rollback()
        raise HTTPException(409, "This listing changed while you were working. Reload it and try again.")


def publication(session, item):
    state = session.get(ListingPublication, item.id)
    if state is None:
        state = ListingPublication(listing_id=item.id)
        session.add(state)
        session.flush()
    return state


def documents(session, data, builder_id):
    refs = data.get("documents") or {}
    if not isinstance(refs, dict):
        raise HTTPException(400, "Choose a document file for each document type.")
    out = {}
    for kind, url in refs.items():
        if kind not in DOCUMENTS or not isinstance(url, str) or not url.startswith((DOCUMENT_PREFIX, "/api/listing-assets/")):
            raise HTTPException(400, "Upload supporting documents using the Documents tab.")
        if url.startswith("/api/listing-assets/"):
            from .models import ListingAsset
            doc = session.get(ListingAsset, url.removeprefix("/api/listing-assets/"))
            listing = session.get(PortfolioListing, doc.listing_id) if doc else None
            if not doc or not listing or listing.builder_id != builder_id or doc.kind != kind or (
                    session.info.get("project_account_id") and doc.owner_id != session.info["project_account_id"]):
                raise HTTPException(400, "Choose a document belonging to your account and listing.")
            out[kind] = {"name": doc.filename, "url": url}
            continue
        doc = session.get(ListingDocument, url.removeprefix(DOCUMENT_PREFIX))
        if doc is None or doc.builder_id != builder_id or doc.kind != kind:
            raise HTTPException(400, "One of those documents doesn't belong to this builder or document type.")
        if account := session.info.get("project_account_id"):
            from .models import ListingDocumentOwner
            owner = session.get(ListingDocumentOwner, doc.id)
            if not demo_mode() and (not owner or owner.user_id != account):
                raise HTTPException(400, "Upload a document belonging to your own account.")
        out[kind] = {"name": doc.filename, "url": url}
    return out


def latest(session, listing_id):
    return session.scalar(select(ListingRevision).where(ListingRevision.listing_id == listing_id)
                          .order_by(ListingRevision.id.desc()).limit(1))


def summary(session, item):
    state = session.get(ListingPublication, item.id)
    revision = latest(session, item.id)
    approved = session.get(ListingRevision, state.approved_revision_id) if state and state.approved_revision_id else None
    live = (state is None or state.visible) and bool(approved or item.listing_id)
    status = revision.status if revision else "draft"
    if revision and json.loads(revision.data_json) != json.loads(item.data_json or "{}"):
        status = "draft"
    return {"status": status, "revision_id": revision.id if revision else None,
            "note": revision.note if revision else "", "reviewed_at": revision.reviewed_at if revision else None,
            "submitted_at": revision.submitted_at if revision else None,
            "approved_at": approved.reviewed_at if approved else None,
            "live": live, "has_approved_version": bool(approved), "legacy_catalogue": bool(item.listing_id and not approved)}


def save_draft(session, item, data, submit, actor):
    from . import buyer_controls
    previous = json.loads(item.data_json or "{}")
    content = lambda value: {k: v for k, v in value.items() if k not in buyer_controls.FLAGS}
    if not submit and content(previous) == content(data):
        buyer_controls.save(session, item, data, actor)
        commit(session)
        return
    state = publication(session, item)
    state.generation += 1
    # Invalidate the old review copy even when a builder saves without resubmitting.
    session.execute(update(ListingRevision).where(ListingRevision.listing_id == item.id,
                                                  ListingRevision.status == "pending").values(status="superseded"))
    item.name, item.data_json, item.updated_at = data["name"], json.dumps(data), datetime.utcnow()
    item.status = "Draft"
    if submit:
        submit_review(session, item, actor, state)
    buyer_controls.save(session, item, data, actor)
    commit(session)


def submit_review(session, item, actor, state=None):
    if item.listing_id is not None and not owns_catalogue(session, item.builder_id, item.listing_id):
        raise HTTPException(403, "An admin must confirm your project claim before you can submit this listing.")
    state = state or publication(session, item)
    data = json.loads(item.data_json or "{}")
    if not str(data.get("rera") or "").strip():
        raise HTTPException(400, "Add the RERA number before submitting for review.")
    if not data.get("locality") or not data.get("address"):
        raise HTTPException(400, "Add the project area and address before submitting for review.")
    files = documents(session, data, item.builder_id)
    if "RERA certificate" not in files:
        raise HTTPException(400, "Upload the RERA certificate before submitting for review.")
    session.execute(update(ListingRevision).where(ListingRevision.listing_id == item.id,
                                                  ListingRevision.status == "pending").values(status="superseded"))
    state.generation += 1
    revision = ListingRevision(listing_id=item.id, data_json=item.data_json, submitted_by=actor.id)
    session.add(revision)
    session.flush()
    session.add(AuditLog(actor_id=actor.id, action="listing_submitted", detail=f"Listing {item.id}, revision {revision.id}"))
    for admin_id in session.scalars(select(User.id).where(User.role == "admin")):
        enquiries.notify(session, admin_id, f"Project awaiting review: {item.name}",
                         "Check the project details and documents, then approve or reject with comments.", "admin/reviews")
    return revision


def review(session, revision, actor, decision, note):
    item = session.scalar(select(PortfolioListing).where(PortfolioListing.id == revision.listing_id).with_for_update())
    state = publication(session, item)
    if item.listing_id is not None and not demo_mode():
        owner = owner_account_id(session, item.listing_id)
        submitter = session.get(User, revision.submitted_by)
        if not owner or not owns_catalogue(session, item.builder_id, item.listing_id) or (submitter.role != "admin" and submitter.id != owner):
            raise HTTPException(409, "The submitting account no longer has a confirmed claim for this project.")
    if decision in {"sent_back", "rejected"} and not note.strip():
        raise HTTPException(400, "Add a note explaining what the builder needs to change.")
    if decision == "approved":
        documents(session, json.loads(revision.data_json), item.builder_id)
    # An old browser tab cannot approve an already decided or replaced submission.
    changed = session.execute(update(ListingRevision).where(ListingRevision.id == revision.id,
                               ListingRevision.status == "pending").values(status=decision, reviewed_by=actor.id,
                               reviewed_at=datetime.utcnow(), note=note.strip()), execution_options={"synchronize_session": False})
    if changed.rowcount != 1:
        session.rollback()
        raise HTTPException(409, "This submission has already changed. Refresh the review queue.")
    state.generation += 1
    if decision == "approved":
        state.approved_revision_id = revision.id
        state.visible = True
        item.status = "Active"
    outcome = {"approved": "approved", "sent_back": "sent back", "rejected": "rejected"}[decision]
    name = json.loads(revision.data_json).get("name", item.name)
    enquiries.notify(session, revision.submitted_by, f"{name}: {outcome}", note.strip() or "Your listing is now live for buyers.", "builder/portfolio")
    session.add(AuditLog(actor_id=actor.id, action=f"listing_{decision}", detail=f"Listing {item.id}, revision {revision.id}: {note.strip()}"))
    commit(session)


def public_rows():
    """Read publication decisions fresh on every public request, outside source-data caches."""
    with SessionLocal() as session:
        rows = session.execute(select(PortfolioListing, ListingPublication, ListingRevision, Builder)
            .outerjoin(ListingPublication, ListingPublication.listing_id == PortfolioListing.id)
            .outerjoin(ListingRevision, ListingRevision.id == ListingPublication.approved_revision_id)
            .join(Builder, Builder.id == PortfolioListing.builder_id)
            .order_by(ListingRevision.reviewed_at.asc().nullsfirst(), PortfolioListing.id)).all()
        publications = []
        from .models import PortfolioListingOwner
        for item, state, rev, builder in rows:
            inactive = False
            if item.status == "Inactive":
                account = owner_account_id(session, item.listing_id if item.listing_id else -item.id)
                author = session.get(PortfolioListingOwner, item.id)
                inactive = bool(account and ((author and author.user_id == account) or (rev and rev.submitted_by == account)))
            if state is None and not inactive:
                continue
            publications.append({"id": item.listing_id if item.listing_id else -item.id, "portfolio_id": item.id,
                "visible": bool(state and state.visible and not inactive), "data": json.loads(rev.data_json) if rev else None,
                "approved_at": rev.reviewed_at if rev else None, "builder": builder.name, "city": builder.city})
        # Ownership can change, but the last reviewed public copy remains live until replaced.
        return list({p["id"]: p for p in publications}.values())


def catalogue_rows(frame):
    """Overlay approved details on the read-only catalogue; new projects use negative IDs."""
    import pandas as pd
    from .models import BuilderProjectAssignment, ListingAsset
    from . import buyer_controls
    with SessionLocal() as session:
        claimed = set(session.scalars(select(BuilderProjectAssignment.catalogue_id)))
        controls = buyer_controls.all_controls(session)
    publications = public_rows()
    asset_ids = list({url.removeprefix("/api/listing-assets/") for p in publications if p["visible"] and p["data"]
                      for key in ("floor_plans", "model_3d") for url in p["data"].get(key, [])
                      if isinstance(url, str) and url.startswith("/api/listing-assets/")})
    media_metadata = {}
    with SessionLocal() as session:
        for start in range(0, len(asset_ids), 200):
            for asset in session.scalars(select(ListingAsset).where(ListingAsset.id.in_(asset_ids[start:start + 200]))):
                url = "/api/listing-assets/" + asset.id
                media_metadata[url] = {"url": url, "name": asset.filename, "content_type": asset.content_type}
    rows = {int(r["id"]): {**r, "listing_source": "catalogue", "builder_claimed": int(r["id"]) in claimed}
            for r in frame.to_dict("records")}
    for pub in publications:
        lid, data = pub["id"], pub["data"]
        if not pub["visible"]:
            rows.pop(lid, None)
            continue
        if data is None:
            continue  # Existing catalogue version stays available until the first approval.
        data = {**data, **controls.get(lid, {})}
        row = rows.get(lid, {"id": lid, "city_slug": slug(data.get("city") or pub["city"])})
        next_city = slug(data.get("city")) if data.get("city") else row["city_slug"]
        location_changed = bool(row.get("locality_slug")) and (slug(data.get("locality", "")) != slug(row["locality_slug"]) or next_city != row["city_slug"])
        units = data.get("units") or []
        public_units = [{k: v for k, v in u.items() if data.get("show_price", True) or k != "Price from (₹ L)"} for u in units]
        prices = [float(u["Price from (₹ L)"]) * 1e5 for u in units if isinstance(u.get("Price from (₹ L)"), (int, float))]
        row.update(project_name=data["name"], builder_name=pub["builder"], listing_source="builder", builder_claimed=True, city_slug=next_city,
                   show_price=data.get("show_price", True), take_visits=data.get("take_visits", True), take_enquiries=data.get("take_enquiries", True),
                   project_type=data.get("type", "Apartment").lower().replace(" ", "_"),
                   construction_status=data.get("stage", "").lower().replace(" ", "_"), rera_number=data.get("rera"),
                   address=data.get("address"), locality_slug=slug(data.get("locality", "")),
                   locality_match_slug=row.get("locality_match_slug") if next_city == row["city_slug"] and slug(data.get("locality", "")) == slug(row.get("locality_slug", "")) else None,
                   possession_date=data.get("possession"), units=data.get("units_total"),
                   price_min=min(prices) if prices and data.get("show_price", True) else None,
                   price_max=max(prices) if prices and data.get("show_price", True) else None,
                   updated_at=pub["approved_at"], review_approved_at=pub["approved_at"],
                   review_media={k: data.get(k, []) for k in ("photos", "floor_plans", "brochure", "model_3d")},
                   review_media_files={k: [media_metadata[u] for u in data.get(k, []) if u in media_metadata]
                                       for k in ("floor_plans", "model_3d")},
                   review_documents=data.get("documents", {}), description=data.get("description", ""),
                   unit_types=public_units, builder_latitude=data.get("latitude"), builder_longitude=data.get("longitude"),
                   builder_location_changed=location_changed,
                   demo_fields=[], demo_details={"configurations": [u.get("Configuration") for u in units if u.get("Configuration")],
                       "amenities": data.get("amenities", []), "approved_banks": data.get("banks", []),
                       "carpet_area_sqft": ", ".join(str(u["Carpet area (sq ft)"]) for u in units if u.get("Carpet area (sq ft)")),
                       "towers": data.get("towers"), "floors": data.get("floors"), "total_land_acres": data.get("land_acres"),
                       "maintenance_per_sqft": data.get("maintenance")})
        rows[lid] = row
    for lid, row in rows.items():
        preferences = controls.get(lid, {key: row.get(key, True) for key in buyer_controls.FLAGS})
        buyer_controls.redact_row(row, preferences)
    return pd.DataFrame(list(rows.values())) if rows else frame.iloc[:0].copy()


def slug(value):
    import re
    result = re.sub(r"[^a-z0-9]+", "-", str(value).lower()).strip("-")
    return {"bengaluru": "bangalore", "delhi-ncr": "delhi"}.get(result, result)


def map_values(data):
    from pipelines.sources.portfolio import FIELDS
    values = {field: data.get(key) for key, field, _ in FIELDS}
    prices = [float(u["Price from (₹ L)"]) * 1e5 for u in data.get("units", [])
              if isinstance(u.get("Price from (₹ L)"), (int, float))]
    values.update(name=data["name"], price_min=min(prices) if prices and data.get("show_price", True) else None,
                  price_max=max(prices) if prices and data.get("show_price", True) else None,
                  configurations=[u["Configuration"] for u in data.get("units", []) if u.get("Configuration")])
    return values


def map_collection(collection):
    from copy import deepcopy
    decisions = {f"listing-{p['id']}": p for p in public_rows()}
    out = deepcopy(collection)
    features = []
    for feature in out["features"]:
        props = feature["properties"]
        pub = decisions.get(props["id"])
        if pub and not pub["visible"]:
            continue
        if pub and pub["data"]:
            props.update({k: v for k, v in map_values(pub["data"]).items() if k in props})
        features.append(feature)
    out["features"] = features
    return out


def map_project(project):
    if project is None:
        return None
    pub = next((p for p in public_rows() if project["id"] == f"listing-{p['id']}"), None)
    if pub and not pub["visible"]:
        return None
    if pub and pub["data"]:
        data = pub["data"]
        project["name"] = data["name"]
        values = map_values(data)
        for field in project["fields"]:
            if field["key"] in values:
                field.update(value=values[field["key"]], method="builder", source="portfolio_listings", as_of=str(pub["approved_at"]))
    return project


def map_related(result):
    """Apply publication decisions to project links inside a cached area or ward page."""
    from copy import deepcopy
    result = deepcopy(result)
    decisions = {f"listing-{p['id']}": p for p in public_rows()}
    projects = []
    for project in result.get("projects", []):
        pub = decisions.get(project["id"])
        if pub and not pub["visible"]:
            continue
        if pub and pub["data"]:
            project["name"] = pub["data"]["name"]
        projects.append(project)
    result["projects"] = projects
    return result
