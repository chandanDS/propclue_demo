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
import auth_sessions
from auth_security import consume_attempt
from database import Builder, ConsentRecord, User

from .deps import COOKIE, REFRESH_COOKIE, current_user, db, optional_user, secure_request
from .models import BuyerProfile

router = APIRouter(prefix="/api", tags=["accounts"])
log = logging.getLogger("propclue.api")


class SignIn(BaseModel):
    email: str = Field(max_length=180)
    password: str = Field(max_length=200)
    keep: bool = True
    role: str | None = Field(None, pattern="^(buyer|builder|channel_partner|admin)$")


class SignUp(BaseModel):
    name: str = Field(max_length=100)
    email: str = Field(max_length=180)
    password: str = Field(max_length=200)
    role: str = Field("buyer", max_length=30)
    builder_company: str = Field("", max_length=100)
    partner_company: str = Field("", max_length=120)


class Forgot(BaseModel):
    email: str = Field(max_length=180)


class Reset(BaseModel):
    token: str = Field(max_length=200)
    password: str = Field(max_length=200)


class Profile(BaseModel):
    answers: dict[str, Any]


def _set_cookie(request: Request, response: Response, token: str, keep: bool, refresh: str | None = None) -> None:
    response.set_cookie(COOKIE, token, httponly=True, secure=secure_request(request), samesite="lax", path="/",
                        max_age=int(auth.session_lifetime().total_seconds()) if keep else None)
    if refresh:
        response.set_cookie(REFRESH_COOKIE, refresh, httponly=True, secure=secure_request(request), samesite="lax",
                            path="/api", max_age=int(auth_sessions.REFRESH_LIFETIME.total_seconds()))
    else:
        response.delete_cookie(REFRESH_COOKIE, path="/api")


def _clear_cookies(response):
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/api")


def _login(session, request, response, user, keep):
    access = auth.start_session(session, user, request.headers.get("user-agent", ""), commit=False)
    refresh = auth_sessions.issue(session, user, access) if keep and auth.t14_enabled() else None
    session.commit()
    _set_cookie(request, response, access, keep, refresh)
    auth.session_user(session, access)
    return {"user": _me(session, user)}


def _limit(purpose):
    def gate(request: Request, session: Session = Depends(db)):
        # request.client is supplied by ASGI/uvicorn's trusted-proxy handling. Never trust raw X-Forwarded-For here.
        consume_attempt(session, purpose + "-ip", request.client.host if request.client else "unknown")
    return gate


signin_limit = _limit("signin")
reset_limit = _limit("reset")
signup_limit = _limit("signup")


def _me(session: Session, user: User) -> dict:
    profile = session.get(BuyerProfile, user.id)
    builder = session.get(Builder, user.builder_id) if user.builder_id else None
    return {"id": user.id, "name": user.name, "email": user.email, "role": user.role, "city": user.city,
            "builder": {"id": builder.id, "name": builder.name} if builder else None,
            "profile": json.loads(profile.answers) if profile else None,
            "session_expires_at": getattr(user, "_session_expires_at", None)}


def _fail(error: auth.AuthError) -> HTTPException:
    return HTTPException(429 if isinstance(error, auth.RateLimitExceeded) else 400, str(error),
                         headers={"Retry-After": "60"} if isinstance(error, auth.RateLimitExceeded) else None)


@router.get("/me")
def me(request: Request, user: User | None = Depends(optional_user), session: Session = Depends(db)) -> dict:
    return {"user": _me(session, user) if user else None,
            "can_refresh": auth.t14_enabled() and not user and bool(request.cookies.get(REFRESH_COOKIE))}


@router.post("/auth/signin", dependencies=[Depends(signin_limit)])
def sign_in(body: SignIn, request: Request, response: Response, session: Session = Depends(db)) -> dict:
    try:
        user = auth.authenticate(session, body.email, body.password, commit=False)
    except auth.AuthError as error:
        raise _fail(error)
    if body.role is not None and user.role != body.role:
        raise HTTPException(403, "This account does not have access to the selected workspace. Choose your account type or contact a PropClue admin.")
    return _login(session, request, response, user, body.keep)


@router.post("/auth/signup", dependencies=[Depends(signup_limit)])
def sign_up(body: SignUp, request: Request, response: Response, session: Session = Depends(db)) -> dict:
    try:
        user = auth.create_account(session, auth.SignupDetails(body.role, body.name, body.email, body.password,
                                   builder_company=body.builder_company, partner_company=body.partner_company))
    except auth.AuthError as error:
        raise _fail(error)
    return _login(session, request, response, user, True)


@router.get("/auth/options")
def account_options():
    from project_access import demo_mode
    return {"demo_mode": demo_mode()}


@router.post("/auth/signout")
def sign_out(request: Request, response: Response, session: Session = Depends(db)) -> dict:
    if not auth.t14_enabled():
        auth.end_session(session, request.cookies.get(COOKIE, ""))
        _clear_cookies(response)
        return {"ok": True}
    user_id = auth_sessions.user_for_logout(session, request.cookies.get(COOKIE, ""), request.cookies.get(REFRESH_COOKIE, ""))
    if user_id:
        auth.end_all_sessions(session, user_id)
    _clear_cookies(response)
    return {"ok": True}


@router.post("/auth/signout-everywhere")
def sign_out_everywhere(request: Request, response: Response, session: Session = Depends(db)) -> dict:
    user_id = auth_sessions.user_for_logout(session, request.cookies.get(COOKIE, ""), request.cookies.get(REFRESH_COOKIE, ""))
    count = auth.end_all_sessions(session, user_id) if user_id else 0
    _clear_cookies(response)
    return {"ok": True, "sessions": count}


@router.post("/auth/forgot", dependencies=[Depends(reset_limit)])
def forgot(body: Forgot, request: Request, session: Session = Depends(db)) -> dict:
    import transactional_email as mail
    mail.queue_reset(session, body.email)
    return {"message": "If that email has a PropClue account, a reset link is on its way. It works for 30 minutes."}



@router.get("/auth/reset/{token}", dependencies=[Depends(reset_limit)])
def reset_check(token: str, session: Session = Depends(db)) -> dict:
    return {"valid": auth.reset_token_is_valid(session, token)}


@router.post("/auth/reset", dependencies=[Depends(reset_limit)])
def reset(body: Reset, request: Request, response: Response, session: Session = Depends(db)) -> dict:
    try:
        user = auth.complete_password_reset(session, body.token, body.password)
    except auth.AuthError as error:
        raise _fail(error)
    _clear_cookies(response)
    return {"message": "Your password has been changed. Sign in with your new password. All previous sessions have ended."}


@router.post("/auth/refresh")
def refresh_session(request: Request, response: Response, session: Session = Depends(db)) -> dict:
    if not auth.t14_enabled():
        raise HTTPException(401, "Sign in again to start a new session.")
    try:
        user, access, refresh = auth_sessions.rotate(session, request.cookies.get(REFRESH_COOKIE, ""),
                                                    request.headers.get("user-agent", ""))
    except auth.AuthError:
        from fastapi.responses import JSONResponse
        failure = JSONResponse({"error": "Your session has ended. Sign in again."}, status_code=401)
        _clear_cookies(failure)
        return failure
    _set_cookie(request, response, access, True, refresh)
    auth.session_user(session, access)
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
