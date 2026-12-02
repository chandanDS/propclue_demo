"""Administrative role grants and their audit trail."""
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from sqlalchemy import or_, select, func
from sqlalchemy.orm import Session
import auth
import account_roles
from database import AuditLog, Builder, User
from .deps import db, role
from .accounts import _clear_cookies

router = APIRouter()
ADMIN = role("admin")


def public_user(session, user):
    builder = session.get(Builder, user.builder_id) if user.builder_id else None
    return {"id": user.id, "name": user.name, "email": user.email, "role": user.role,
            "builder": {"id": builder.id, "name": builder.name} if builder else None}


@router.get("/admin/accounts")
def accounts(q: str = Query("", max_length=180), page: int = Query(1, ge=1),
             user: User = Depends(ADMIN), session: Session = Depends(db)):
    query = select(User).join(auth.UserCredential)
    if q.strip():
        term = "%" + q.strip().replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
        query = query.where(or_(User.name.ilike(term, escape="!"), User.email.ilike(term, escape="!")))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.order_by(User.id).offset((page - 1) * 25).limit(25)).all()
    return {"items": [public_user(session, row) for row in rows], "total": total, "page": page, "page_size": 25,
            "roles": list(account_roles.ROLES)}


class RoleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["buyer", "builder", "admin"]
    expected_role: str = Field(max_length=30)
    reason: str = Field(min_length=1, max_length=500)
    builder_company: str = Field("", max_length=100)


@router.put("/admin/accounts/{user_id}/role")
def change_role(user_id: int, body: RoleChange, response: Response,
                actor: User = Depends(ADMIN), session: Session = Depends(db)):
    try:
        target, event = account_roles.change(session, actor.id, user_id, body.role, body.expected_role,
                                             body.reason, body.builder_company)
    except account_roles.RoleChangeError as exc:
        session.rollback()
        raise HTTPException(exc.status, str(exc))
    if actor.id == target.id:
        _clear_cookies(response)
    return {"user": public_user(session, target), "audit_id": event.id,
            "changed_at": event.created_at.isoformat() + "Z", "reauthenticate": actor.id == target.id}


@router.get("/admin/role-changes")
def role_history(user: User = Depends(ADMIN), session: Session = Depends(db)):
    rows = session.scalars(select(AuditLog).where(AuditLog.action == "account_role_changed")
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(100)).all()
    import json
    return {"items": [{"id": row.id, "actor_id": row.actor_id, "at": row.created_at.isoformat() + "Z",
                        **json.loads(row.detail)} for row in rows]}
