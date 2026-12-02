"""Only an existing administrator can change roles. Never infer authority from email."""
from __future__ import annotations
import json
from datetime import datetime
from sqlalchemy import Integer, String, select, func
from sqlalchemy.orm import Mapped, mapped_column
from database import AuditLog, Base, Builder, User
import auth

ROLES = ("buyer", "builder", "admin")


class RoleChangeGuard(Base):
    """Serialize role changes, including opposing admin demotions, across workers."""
    __tablename__ = "role_change_guard"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=0)


class RoleChangeError(ValueError):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def lock_changes(session):
    if session.get_bind().dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    elif session.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        raise RuntimeError("Role management requires SQLite or PostgreSQL")
    table = RoleChangeGuard.__table__
    session.execute(insert(table).values(id=1, version=0).on_conflict_do_update(
        index_elements=["id"], set_={"version": table.c.version + 1}))


def other_admins(session, user_id):
    return session.scalar(select(func.count(User.id)).join(auth.UserCredential).where(
        User.role == "admin", User.id != user_id)) or 0


def change(session, actor_id, target_id, new_role, expected_role, reason, company=""):
    if new_role not in ROLES:
        raise RoleChangeError(400, "Choose buyer, builder or admin.")
    if not reason.strip():
        raise RoleChangeError(400, "Add a reason for the role change.")
    lock_changes(session)
    # Recheck under the shared lock: a dependency checked before a concurrent demotion is insufficient.
    actor = session.scalar(select(User).where(User.id == actor_id).with_for_update()
        .execution_options(populate_existing=True))
    if not actor or actor.role != "admin":
        raise RoleChangeError(403, "Only an existing admin can change roles.")
    target = session.scalar(select(User).where(User.id == target_id).with_for_update()
        .execution_options(populate_existing=True))
    if not target or not session.get(auth.UserCredential, target_id):
        raise RoleChangeError(404, "Choose an existing registered account.")
    if target.role != expected_role:
        raise RoleChangeError(409, "This account's role changed. Reload the account before continuing.")
    if target.role == new_role:
        raise RoleChangeError(409, "This account already has that role.")
    if target.role == "admin" and new_role != "admin" and not other_admins(session, target.id):
        raise RoleChangeError(409, "Keep at least one other registered admin before removing this admin role.")
    previous = target.role
    if new_role == "builder" and not target.builder_id:
        company = company.strip()[:100]
        if not company:
            raise RoleChangeError(400, "Enter the builder company name for the new private workspace.")
        label, suffix = company, 1
        while session.scalar(select(Builder.id).where(Builder.name == label)):
            suffix += 1
            label = f"{company} ({suffix})"
        workspace = Builder(name=label, city=target.city or "Bengaluru", segment="Admin-granted workspace")
        session.add(workspace); session.flush()
        target.builder_id = workspace.id
    # A former builder keeps their workspace association for a possible future admin regrant;
    # every builder endpoint still requires the current builder role and project ownership.
    target.role = new_role
    now = datetime.utcnow()
    auth.end_all_sessions(session, target.id, reason="role_changed", commit=False)
    event = AuditLog(actor_id=actor.id, action="account_role_changed", created_at=now, detail=json.dumps({
        "actor_id": actor.id, "actor_name": actor.name, "target_user_id": target.id, "target_name": target.name,
        "from_role": previous, "to_role": new_role, "builder_id": target.builder_id, "reason": reason.strip()[:500]
    }))
    session.add(event)
    session.commit()
    return target, event
