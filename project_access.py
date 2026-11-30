"""Explicit project ownership. Loose names and stand-ins are restricted to opt-in demos."""
from __future__ import annotations

from sqlalchemy import select

from api.models import BuilderProjectAssignment, BuilderProjectClaim, PortfolioListingOwner, ListingRevision
from database import Project
from portfolio_editor import PortfolioListing
from app_config import demo_mode


def catalogue_ids(session, builder_id):
    query = select(BuilderProjectAssignment.catalogue_id).join(BuilderProjectClaim, BuilderProjectClaim.id == BuilderProjectAssignment.claim_id)
    query = query.where(BuilderProjectAssignment.builder_id == builder_id)
    if account := session.info.get("project_account_id"):
        query = query.where(BuilderProjectClaim.submitted_by == account)
    return set(session.scalars(query))


def workflow_ids(session, builder_id):
    if demo_mode():
        return set(session.scalars(select(Project.id).where(Project.builder_id == builder_id)))
    query = select(BuilderProjectAssignment.workflow_project_id).join(BuilderProjectClaim, BuilderProjectClaim.id == BuilderProjectAssignment.claim_id)
    query = query.where(BuilderProjectAssignment.builder_id == builder_id,
               BuilderProjectAssignment.workflow_project_id.is_not(None))
    if account := session.info.get("project_account_id"):
        query = query.where(BuilderProjectClaim.submitted_by == account)
    return set(session.scalars(query))


def owns_catalogue(session, builder_id, listing_id):
    if demo_mode():
        return True
    if listing_id > 0:
        assignment = session.get(BuilderProjectAssignment, listing_id)
        return bool(assignment and assignment.builder_id == builder_id and listing_id in catalogue_ids(session, builder_id))
    from portfolio_editor import PortfolioListing
    listing = session.get(PortfolioListing, -listing_id)
    return bool(listing and listing.listing_id is None and listing.builder_id == builder_id
                and owns_local_listing(session, listing))


def owns_local_listing(session, listing):
    account = session.info.get("project_account_id")
    if not account or demo_mode():
        return True
    owner = session.get(PortfolioListingOwner, listing.id)
    if owner:
        return owner.user_id == account
    # Older submissions have an exact author record; company names are never used.
    author = session.scalar(select(ListingRevision.submitted_by).where(ListingRevision.listing_id == listing.id)
                            .order_by(ListingRevision.id).limit(1))
    return author == account


def listing_ids(session, builder_id):
    from portfolio_editor import PortfolioListing
    ids = catalogue_ids(session, builder_id)
    ids.update(-i.id for i in session.scalars(select(PortfolioListing).where(
        PortfolioListing.builder_id == builder_id, PortfolioListing.listing_id.is_(None))) if owns_local_listing(session, i))
    return ids


def owns_workflow(session, builder_id, project):
    return bool(project and project.builder_id == builder_id and project.id in workflow_ids(session, builder_id))


def owner_id(session, listing_id):
    if listing_id > 0:
        assignment = session.get(BuilderProjectAssignment, listing_id)
        return assignment.builder_id if assignment else None
    from portfolio_editor import PortfolioListing
    listing = session.get(PortfolioListing, -listing_id)
    return listing.builder_id if listing and listing.listing_id is None else None


def owner_account_id(session, listing_id):
    if listing_id > 0:
        assignment = session.get(BuilderProjectAssignment, listing_id)
        claim = session.get(BuilderProjectClaim, assignment.claim_id) if assignment else None
        return claim.submitted_by if claim else None
    owner = session.get(PortfolioListingOwner, -listing_id)
    if owner: return owner.user_id
    return session.scalar(select(ListingRevision.submitted_by).where(ListingRevision.listing_id == -listing_id)
                          .order_by(ListingRevision.id).limit(1))
