"""Tables only the React app writes. Registered on the shared Base, so `init_db` creates them."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class BuyerProfile(Base):
    """A buyer's answers to the first-visit questions, as JSON. One row per account."""
    __tablename__ = "buyer_profiles"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    answers: Mapped[str] = mapped_column(Text, default="{}")
    version: Mapped[str] = mapped_column(String(20), default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ListingRevision(Base):
    __tablename__ = "listing_revisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("portfolio_listings.id"), index=True)
    data_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    submitted_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")


class ListingPublication(Base):
    """Separate the editable listing from its immutable, last approved revision."""
    __tablename__ = "listing_publications"
    listing_id: Mapped[int] = mapped_column(ForeignKey("portfolio_listings.id"), primary_key=True)
    approved_revision_id: Mapped[int | None] = mapped_column(ForeignKey("listing_revisions.id"), nullable=True)
    visible: Mapped[bool] = mapped_column(Boolean, default=True)
    generation: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    __mapper_args__ = {"version_id_col": generation}


class ListingDocument(Base):
    __tablename__ = "listing_documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    builder_id: Mapped[int] = mapped_column(ForeignKey("builders.id"), index=True)
    kind: Mapped[str] = mapped_column(String(80))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(80))
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class BuilderProjectClaim(Base):
    __tablename__ = "builder_project_claims"
    __table_args__ = (UniqueConstraint("builder_id", "catalogue_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    builder_id: Mapped[int] = mapped_column(ForeignKey("builders.id"), index=True)
    catalogue_id: Mapped[int] = mapped_column(Integer, index=True)
    project_name: Mapped[str] = mapped_column(String(200))
    catalogue_builder: Mapped[str] = mapped_column(String(200), default="")
    city: Mapped[str] = mapped_column(String(80), default="")
    evidence: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    submitted_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class BuilderProjectAssignment(Base):
    """One confirmed builder per catalogue project; an optional explicit legacy lead mapping."""
    __tablename__ = "builder_project_assignments"
    catalogue_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    builder_id: Mapped[int] = mapped_column(ForeignKey("builders.id"), index=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("builder_project_claims.id"), unique=True)
    workflow_project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"), nullable=True, unique=True)
    approved_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PortfolioListingOwner(Base):
    __tablename__ = "portfolio_listing_owners"
    listing_id: Mapped[int] = mapped_column(ForeignKey("portfolio_listings.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)


class ListingDocumentOwner(Base):
    __tablename__ = "listing_document_owners"
    document_id: Mapped[str] = mapped_column(ForeignKey("listing_documents.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)


class BuilderCampaignOwner(Base):
    __tablename__ = "builder_campaign_owners"
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)


class ListingBuyerControls(Base):
    """Operational controls, separate from the content awaiting staff review."""
    __tablename__ = "listing_buyer_controls"
    public_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    show_price: Mapped[bool] = mapped_column(Boolean, default=True)
    take_visits: Mapped[bool] = mapped_column(Boolean, default=True)
    take_enquiries: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ListingAsset(Base):
    """Metadata only; bytes live in GCS or explicitly configured local test storage."""
    __tablename__ = "listing_assets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("portfolio_listings.id"), index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(80))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    bucket: Mapped[str] = mapped_column(String(222))
    object_name: Mapped[str] = mapped_column(String(400), unique=True)
    generation: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
