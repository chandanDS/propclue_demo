"""Builder, channel partner and admin endpoints for the React app (see docs/map-first-app.md).

The routes live in builder_work.py (enquiries, portfolio, listings, campaigns), builder_sales.py
(demand, leads, inventory, campaign previews, channel partner) and admin_ops.py (platform, data,
markets). They reuse the Streamlit modules, so both apps read and write the same rows.
"""
from __future__ import annotations

from fastapi import APIRouter

from . import admin_ops, builder_sales, builder_work, site_insights, listing_review_routes, project_claims, listing_assets

router = APIRouter(prefix="/api", tags=["builder"])
router.include_router(builder_work.router)
router.include_router(builder_sales.router)
router.include_router(admin_ops.router)
router.include_router(site_insights.router)
router.include_router(listing_review_routes.router)
router.include_router(project_claims.router)
router.include_router(listing_assets.router)

from . import admin_accounts
router.include_router(admin_accounts.router)
