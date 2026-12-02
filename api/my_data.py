"""Your data: download a copy of everything PropClue holds about you, or delete your account.

Both read the schema rather than a hand-kept list, so a new table that points at users is
covered the day it is added. Secrets (password hashes, session and reset tokens) are never
exported. Deleting removes your own records and scrubs the account row; records a builder
holds about your enquiry stay on their board, with your name and contact details removed.
"""
from __future__ import annotations

import json
from datetime import date, datetime

from fastapi import APIRouter, Depends, Response
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

import auth  # noqa: F401  registers the session and credential tables on Base
from database import AuditLog, Base, User

from .deps import COOKIE, REFRESH_COOKIE, current_user, db

router = APIRouter(prefix="/api", tags=["accounts"])

SECRET_TABLES = {"user_credentials", "user_sessions", "password_reset_tokens", "session_refresh_tokens"}
# Records that belong to someone else too: kept, with the buyer's own details scrubbed.
SHARED = {"leads", "lead_activities", "catalog_enquiries", "audit_logs", "channel_partner_profiles"}
CONTACT_COLUMNS = {"catalog_enquiries": {"contact_name": "Deleted account", "phone": "", "email": "", "message": ""}}


def _links() -> list[tuple]:
    """Every (table, column) that points at users.id."""
    out = []
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            if any(fk.column.table.name == "users" for fk in column.foreign_keys):
                out.append((table, column))
    return out


def _plain(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return None
    return value


@router.get("/me/export")
def export(user: User = Depends(current_user), session: Session = Depends(db)) -> Response:
    account = {c.name: _plain(getattr(user, c.name)) for c in User.__table__.columns}
    records: dict[str, list[dict]] = {}
    for table, column in _links():
        if table.name in SECRET_TABLES or column.name in ("approved_by", "assigned_to"):
            continue
        rows = session.execute(select(table).where(column == user.id)).mappings().all()
        if rows:
            records.setdefault(table.name, []).extend({k: _plain(v) for k, v in row.items()} for row in rows)
    body = json.dumps({"exported_at": datetime.utcnow().isoformat() + "Z", "account": account, "records": records},
                      indent=2, default=str)
    session.add(AuditLog(actor_id=user.id, action="data_exported", detail="{}"))
    session.commit()
    return Response(body, media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="propclue-my-data.json"'})


@router.post("/me/delete")
def delete_account(response: Response, user: User = Depends(current_user), session: Session = Depends(db)) -> dict:
    import account_roles
    from fastapi import HTTPException
    account_roles.lock_changes(session)
    session.refresh(user)
    if user.role == "admin" and not account_roles.other_admins(session, user.id):
        session.rollback()
        raise HTTPException(409, "Keep another registered admin before deleting this admin account.")
    user_id = user.id
    previous_role = user.role
    for table, column in _links():
        if table.name in SHARED:
            scrub = CONTACT_COLUMNS.get(table.name)
            if scrub:
                session.execute(update(table).where(column == user_id).values(**scrub))
            continue
        if column.name in ("approved_by", "assigned_to"):
            session.execute(update(table).where(column == user_id).values(**{column.name: None}))
            continue
        session.execute(delete(table).where(column == user_id))
    session.execute(update(User).where(User.id == user_id).values(
        name="Deleted account", email=f"deleted-{user_id}@deleted.propclue.invalid", city="", locality="", role="buyer"))
    if previous_role != "buyer":
        session.add(AuditLog(actor_id=user_id, action="account_role_changed", detail=json.dumps({
            "actor_id": user_id, "actor_name": "Deleted account", "target_user_id": user_id,
            "target_name": "Deleted account", "from_role": previous_role, "to_role": "buyer",
            "reason": "Account deleted by its owner", "builder_id": None})))
    session.add(AuditLog(actor_id=user_id, action="account_deleted", detail="{}"))
    session.commit()
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/api")
    return {"ok": True}

