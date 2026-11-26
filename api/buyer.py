"""buyer endpoints for the React app. Filled in by the buyer port (see docs/map-first-app.md)."""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["buyer"])
