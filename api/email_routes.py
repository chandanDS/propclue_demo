"""Account mail preferences and authenticated / capability-based unsubscribe."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, StrictBool
from sqlalchemy import func, select

import transactional_email as mail
from .deps import current_user, db, role

router = APIRouter(prefix="/api")


class Choices(BaseModel):
    request_updates: StrictBool


@router.get("/me/email-preferences")
def preferences(user=Depends(current_user), session=Depends(db)):
    row = mail.preference(session, user.id)
    session.commit()
    return {"request_updates": row.request_updates, "essential_password_resets": True}


@router.put("/me/email-preferences")
def save(body: Choices, user=Depends(current_user), session=Depends(db)):
    row = mail.set_preference(session, user.id, body.request_updates, "account_settings")
    session.commit()
    return {"request_updates": row.request_updates, "essential_password_resets": True}


def by_token(session, token):
    if len(token) != 43:
        raise HTTPException(404, "This unsubscribe link is invalid.")
    row = session.scalar(select(mail.EmailPreference).where(mail.EmailPreference.unsubscribe_token == token))
    if not row:
        raise HTTPException(404, "This unsubscribe link is invalid.")
    return row


@router.get("/email/unsubscribe/{token}", response_class=HTMLResponse)
def confirm(token: str, session=Depends(db)):
    by_token(session, token)  # GET never changes preferences (mail scanners follow links).
    return HTMLResponse('<!doctype html><html lang="en"><meta name="referrer" content="no-referrer">'
        '<title>PropClue email preferences</title><body><h1>Stop request-update emails?</h1>'
        '<p>Password reset emails will still be available.</p>'
        '<form method="post"><button type="submit">Unsubscribe</button></form></body></html>',
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.post("/email/unsubscribe/{token}")
def unsubscribe(token: str, session=Depends(db)):
    row = by_token(session, token)
    mail.set_preference(session, row.user_id, False, "email_unsubscribe")
    session.commit()
    return {"message": "You are unsubscribed from request-update emails. Password reset emails remain available.",
            "request_updates": False}


@router.get("/admin/email-status")
def status(user=Depends(role("admin")), session=Depends(db)):
    try:
        mail.configuration()
        ready, issue = True, None
    except mail.DeliveryError as error:
        ready, issue = False, error.code
    counts = dict(session.execute(select(mail.EmailOutbox.state, func.count()).group_by(mail.EmailOutbox.state)).all())
    return {"configured": ready, "issue": issue, "outbox": counts}
