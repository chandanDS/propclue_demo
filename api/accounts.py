"""Accounts: sign up, sign in, sign out, reset, and the buyer's first-visit profile.

Uses auth.py, so the rules and the tables are the ones Streamlit uses: an account made in one
app signs in to the other. The React app keeps its session token in an HttpOnly cookie.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

import auth
from database import Builder, ConsentRecord, User

from .deps import COOKIE, current_user, db, optional_user, secure_request
from .models import BuyerProfile

router = APIRouter(prefix="/api", tags=["accounts"])
log = logging.getLogger("propclue.api")
SHOW_RESET_LINK = os.environ.get("PROPCLUE_SHOW_RESET_LINK") == "1"  # local development only


class SignIn(BaseModel):
    email: str = Field(max_length=180)
    password: str = Field(max_length=200)
    keep: bool = True


class SignUp(BaseModel):
    name: str = Field(max_length=100)
    email: str = Field(max_length=180)
    password: str = Field(max_length=200)
    role: str = Field(pattern="^(Buyer|Builder|Channel partner)$")
    builder_id: int | None = None
    partner_company: str = Field("", max_length=120)


class Forgot(BaseModel):
    email: str = Field(max_length=180)


class Reset(BaseModel):
    token: str = Field(max_length=200)
    password: str = Field(max_length=200)


class Profile(BaseModel):
    answers: dict[str, Any]


def _set_cookie(request: Request, response: Response, token: str, keep: bool) -> None:
    response.set_cookie(COOKIE, token, httponly=True, secure=secure_request(request), samesite="lax", path="/",
                        max_age=int(auth.SESSION_LIFETIME.total_seconds()) if keep else None)


def _me(session: Session, user: User) -> dict:
    profile = session.get(BuyerProfile, user.id)
    builder = session.get(Builder, user.builder_id) if user.builder_id else None
    return {"id": user.id, "name": user.name, "email": user.email, "role": user.role, "city": user.city,
            "builder": {"id": builder.id, "name": builder.name} if builder else None,
            "profile": json.loads(profile.answers) if profile else None}


def _fail(error: auth.AuthError) -> HTTPException:
    return HTTPException(400, str(error))


@router.get("/me")
def me(user: User | None = Depends(optional_user), session: Session = Depends(db)) -> dict:
    return {"user": _me(session, user) if user else None}


@router.post("/auth/signin")
def sign_in(body: SignIn, request: Request, response: Response, session: Session = Depends(db)) -> dict:
    try:
        user = auth.authenticate(session, body.email, body.password)
    except auth.AuthError as error:
        raise _fail(error)
    token = auth.start_session(session, user, request.headers.get("user-agent", ""))
    _set_cookie(request, response, token, body.keep)
    return {"user": _me(session, user)}


@router.post("/auth/signup")
def sign_up(body: SignUp, request: Request, response: Response, session: Session = Depends(db)) -> dict:
    try:
        user = auth.create_account(session, auth.SignupDetails(body.role, body.name, body.email, body.password,
                                                               body.builder_id, body.partner_company))
    except auth.AuthError as error:
        raise _fail(error)
    token = auth.start_session(session, user, request.headers.get("user-agent", ""))
    _set_cookie(request, response, token, True)
    return {"user": _me(session, user)}


@router.post("/auth/signout")
def sign_out(request: Request, response: Response, session: Session = Depends(db)) -> dict:
    auth.end_session(session, request.cookies.get(COOKIE, ""))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.post("/auth/signout-everywhere")
def sign_out_everywhere(response: Response, user: User = Depends(current_user), session: Session = Depends(db)) -> dict:
    count = auth.end_all_sessions(session, user.id)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True, "sessions": count}


@router.post("/auth/forgot")
def forgot(body: Forgot, request: Request, session: Session = Depends(db)) -> dict:
    token = auth.start_password_reset(session, body.email)
    link = f"{request.headers.get('origin', '')}/reset?token={token}" if token else None
    if link:
        # No email provider yet. The link goes to the server log, as in Streamlit.
        log.warning("Password reset link: %s", link)
    message = "If that email has a PropClue account, a reset link is on its way. It works for 30 minutes."
    return {"message": message, **({"dev_link": link} if SHOW_RESET_LINK and link else {})}


@router.get("/auth/reset/{token}")
def reset_check(token: str, session: Session = Depends(db)) -> dict:
    return {"valid": auth.reset_token_is_valid(session, token)}


@router.post("/auth/reset")
def reset(body: Reset, request: Request, response: Response, session: Session = Depends(db)) -> dict:
    try:
        user = auth.complete_password_reset(session, body.token, body.password)
    except auth.AuthError as error:
        raise _fail(error)
    token = auth.start_session(session, user, request.headers.get("user-agent", ""))
    _set_cookie(request, response, token, True)
    return {"user": _me(session, user)}


@router.get("/builders/directory")
def builder_directory(session: Session = Depends(db)) -> list[dict]:
    """Builder companies a builder or partner can pick at sign-up."""
    return [{"id": b.id, "name": b.name, "city": b.city} for b in session.scalars(select(Builder).order_by(Builder.name))]


@router.put("/me/profile")
def save_profile(body: Profile, user: User = Depends(current_user), session: Session = Depends(db)) -> dict:
    """Save the first-visit answers. Budget, size, city and timeline also go on the user row,
    where the Streamlit pages already read them."""
    answers = body.answers
    if len(json.dumps(answers)) > 20_000:
        raise HTTPException(400, "That profile is too large to save.")
    row = session.get(BuyerProfile, user.id) or BuyerProfile(user_id=user.id)
    row.answers = json.dumps(answers)
    row.updated_at = datetime.utcnow()
    session.add(row)
    budget = answers.get("budget") or {}
    if isinstance(budget.get("min"), (int, float)):
        user.budget_min = int(budget["min"])
    if isinstance(budget.get("max"), (int, float)):
        user.budget_max = int(budget["max"])
    if isinstance(answers.get("configuration"), str):
        user.configuration = answers["configuration"][:30]
    if isinstance(answers.get("city"), str):
        user.city = answers["city"][:40]
    if isinstance(answers.get("timeline"), str):
        user.timeline = answers["timeline"][:40]
    if "analytics" in answers:
        session.add(ConsentRecord(user_id=user.id, purpose="analytics", granted=bool(answers["analytics"]),
                                  source="First-visit questions"))
    session.commit()
    return {"user": _me(session, user)}


# ---------- notifications (shared by every role) ----------
import enquiries  # noqa: E402


@router.get("/notifications")
def notifications(user: User = Depends(current_user), session: Session = Depends(db)) -> dict:
    unread, rows = enquiries.notifications(session, user.id, limit=30)
    return {"unread": unread, "items": [{"id": n.id, "title": n.title, "body": n.body, "page": n.page,
                                         "read": n.read_at is not None, "created_at": n.created_at.isoformat()}
                                        for n in rows]}


@router.post("/notifications/read")
def notifications_read(user: User = Depends(current_user), session: Session = Depends(db)) -> dict:
    enquiries.mark_all_read(session, user.id)
    return {"ok": True}


# ---------- privacy: consent choices and history ----------
from database import AuditLog  # noqa: E402

PURPOSES = {"analytics": "Product analytics", "personalization": "Personalised discovery",
            "builder_marketing": "Builder marketing campaigns",
            "builder_contact": "Share contact details on builder enquiries"}


class Consents(BaseModel):
    choices: dict[str, bool]


@router.get("/me/consents")
def consents(user: User = Depends(current_user), session: Session = Depends(db)) -> dict:
    rows = session.scalars(select(ConsentRecord).where(ConsentRecord.user_id == user.id)
                           .order_by(ConsentRecord.recorded_at.desc())).all()
    latest: dict[str, bool] = {}
    for r in rows:
        latest.setdefault(r.purpose, r.granted)
    return {"purposes": [{"key": k, "label": v, "granted": latest.get(k, False)} for k, v in PURPOSES.items()],
            "history": [{"purpose": PURPOSES.get(r.purpose, r.purpose), "granted": r.granted, "source": r.source,
                         "recorded_at": r.recorded_at.isoformat()} for r in rows[:100]]}


@router.put("/me/consents")
def save_consents(body: Consents, user: User = Depends(current_user), session: Session = Depends(db)) -> dict:
    now = datetime.utcnow()
    choices = {k: bool(v) for k, v in body.choices.items() if k in PURPOSES}
    for key, granted in choices.items():
        session.add(ConsentRecord(user_id=user.id, purpose=key, granted=granted, recorded_at=now, source="Privacy page"))
    session.add(AuditLog(actor_id=user.id, action="consent_updated", detail=json.dumps(choices)))
    session.commit()
    return consents(user, session)
