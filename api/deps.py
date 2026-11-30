"""Shared pieces for API routes: the app database session, the signed-in user, and roles.

The app database is the one the Streamlit demo uses (`database.py`, `DATABASE_URL`). Importing
the model modules here registers every table before `create_all`, the same way app.py does.
"""
from __future__ import annotations

import os
from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

import auth  # noqa: F401  credential, reset and session tables
import database
import enquiries  # noqa: F401  enquiry, event and notification tables
import map_pins  # noqa: F401
import search_history  # noqa: F401
from campaign_studio import SocialCampaign  # noqa: F401
from database import User
from portfolio_editor import PortfolioListing  # noqa: F401

from . import models  # noqa: F401  tables only the React app uses

COOKIE = "pc_session"
# Requests that change data must carry this header. A form on another site cannot set it,
# which, with SameSite=Lax cookies, blocks cross-site request forgery.
CSRF_HEADER = "x-propclue"

_ready = False


def ensure_tables() -> None:
    """Create missing tables and seed reference data once per process, as Streamlit does."""
    global _ready
    if _ready:
        return
    database.init_db()
    with database.SessionLocal() as session:
        from project_access import demo_mode
        if demo_mode():
            enquiries.ensure_demo_builder(session)
        password = os.environ.get("PROPCLUE_DEMO_PASSWORD", "")
        if password and demo_mode():
            auth.ensure_demo_credentials(session, password, os.environ.get("PROPCLUE_DEMO_ACCOUNTS", ""))
    _ready = True


def db() -> Iterator[Session]:
    ensure_tables()
    with database.SessionLocal() as session:
        yield session


def optional_user(request: Request, session: Session = Depends(db)) -> User | None:
    token = request.cookies.get(COOKIE)
    return auth.session_user(session, token) if token else None


def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise HTTPException(401, "Sign in to do that.")
    return user


def role(*allowed: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in allowed and user.role != "admin":
            raise HTTPException(403, "Your account can't open this. It's for a different role.")
        return user
    return check


def secure_request(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    return proto == "https"


def database_ok() -> bool:
    try:
        with database.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
