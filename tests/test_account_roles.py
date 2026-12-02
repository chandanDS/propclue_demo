"""Buyer-only registration, administrator-only grants, audit and review regressions."""
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
import auth
import account_roles
import database
from database import AuditLog, Base, Builder, User, ChannelPartnerProfile
from api import deps, listing_review
from api.main import app
from tests import test_listing_review as fixtures

HEADERS = {"X-PropClue": "1"}
PASSWORD = "Registered-account-2026!"


class AccountRolesTests(unittest.TestCase):
    tearDown = fixtures.ListingReviewTests.tearDown
    create = fixtures.ListingReviewTests.create
    upload = fixtures.ListingReviewTests.upload
    decision = fixtures.ListingReviewTests.decision

    def setUp(self):
        fixtures.ListingReviewTests.setUp(self)
        with self.factory() as session:
            hashed = auth.hash_password(PASSWORD)
            for user_id in range(1, 5):
                session.add(auth.UserCredential(user_id=user_id, password_hash=hashed))
            session.get(User, 2).email = "existing.admin@propclue-qa.in"
            session.commit()

    def change(self, target=3, role="builder", expected="buyer", client=None, **extra):
        return (client or self.staff).put(f"/api/admin/accounts/{target}/role", headers=HEADERS,
            json={"role": role, "expected_role": expected, "reason": "Verified by the existing administrator", **extra})

    def events(self):
        with self.factory() as session:
            return session.scalars(select(AuditLog).where(AuditLog.action == "account_role_changed")).all()

    def login(self, user_id):
        with self.factory() as session: email = session.get(User, user_id).email
        client = TestClient(app); self.clients.append(client)
        response = client.post("/api/auth/signin", json={"email": email, "password": PASSWORD}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        return client

    def test_signup_always_creates_buyer_even_for_forged_admin_and_builder_input(self):
        for mode in ("0", "1"):
            with patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": mode, "PROPCLUE_ADMIN_EMAIL": "admin@propclue-qa.in"}):
                for index, role in enumerate(("Admin", "Builder", "Channel partner", "buyer")):
                    response = self.buyer.post("/api/auth/signup", headers=HEADERS, json={
                        "name": "New account", "email": f"role-{mode}-{index}@propclue-qa.in", "password": PASSWORD,
                        "role": role, "builder_id": 1, "builder_company": "Untrusted company", "is_admin": True,
                        "approved": True, "roles": ["admin"], "partner_company": "Untrusted partner"})
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(response.json()["user"]["role"], "buyer")
                    self.assertIsNone(response.json()["user"]["builder"])
                    self.assertEqual(self.buyer.get("/api/admin/accounts").status_code, 403)
                    self.assertEqual(self.buyer.get("/api/builder/enquiries").status_code, 403)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count(Builder.id))), 2)
            self.assertEqual(session.scalar(select(func.count(ChannelPartnerProfile.id))), 0)

    def test_an_admin_email_cannot_replace_or_gain_control_of_an_existing_admin(self):
        with self.factory() as session: before = session.get(auth.UserCredential, 2).password_hash
        response = self.buyer.post("/api/auth/signup", headers=HEADERS, json={
            "name": "Impersonator", "email": " EXISTING.ADMIN@PROPCLUE-QA.IN ", "password": "wrong-password", "role": "Admin"})
        self.assertEqual(response.status_code, 400)
        with self.factory() as session:
            self.assertEqual(session.get(User, 2).role, "admin")
            self.assertEqual(session.get(auth.UserCredential, 2).password_hash, before)
        response = self.buyer.post("/api/auth/signup", headers=HEADERS, json={
            "name": "Admin-looking name", "email": "admin@propclue-qa.in", "password": PASSWORD, "role": "Admin"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["user"]["role"], "buyer")

    def test_only_existing_admin_can_list_accounts_read_history_or_change_roles(self):
        anonymous = TestClient(app); self.clients.append(anonymous)
        for client, status in ((anonymous, 401), (self.buyer, 403), (self.builder, 403), (self.other, 403)):
            self.assertEqual(client.get("/api/admin/accounts").status_code, status)
            self.assertEqual(client.get("/api/admin/role-changes").status_code, status)
            for role in ("admin", "builder"):
                response = self.change(client=client, role=role, builder_company="No permission")
                self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(self.events(), [])
        with self.factory() as session: self.assertEqual(session.get(User, 3).role, "buyer")

    def test_admin_can_grant_builder_with_private_workspace_and_logged_actor_time(self):
        response = self.change(builder_company="Review Builder")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["user"]["role"], "builder")
        self.assertNotEqual(body["user"]["builder"]["id"], self.builder_id)
        self.assertTrue(body["changed_at"].endswith("Z"))
        events = self.events(); self.assertEqual(len(events), 1)
        event = events[0]; detail = json.loads(event.detail)
        self.assertEqual(event.actor_id, 2)
        self.assertEqual(detail["target_user_id"], 3)
        self.assertEqual((detail["from_role"], detail["to_role"]), ("buyer", "builder"))
        self.assertTrue(event.created_at)
        self.assertEqual(self.buyer.get("/api/me").json()["user"], None)
        fresh = self.login(3)
        self.assertEqual(fresh.get("/api/builder/enquiries").json()["items"], [])
        history = self.staff.get("/api/admin/role-changes").json()["items"][0]
        self.assertEqual(history["actor_id"], 2)
        self.assertEqual(history["target_user_id"], 3)

    def test_admin_can_grant_admin_but_old_buyer_tokens_never_gain_admin_access(self):
        old = self.login(3)
        response = self.change(role="admin")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(old.get("/api/admin/accounts").status_code, 401)
        self.assertEqual(old.post("/api/auth/refresh", headers=HEADERS).status_code, 401)
        self.assertEqual(self.login(3).get("/api/admin/accounts").status_code, 200)

    def test_missing_reason_company_stale_update_and_forged_actor_do_not_change_role(self):
        self.assertEqual(self.change(reason=" ").status_code, 400)
        self.assertEqual(self.change().status_code, 400)
        self.assertEqual(self.change(expected="admin", builder_company="Company").status_code, 409)
        self.assertEqual(self.change(builder_company="Company", actor_id=999).status_code, 422)
        response = self.staff.put("/api/admin/accounts/3/role", json={"role": "admin", "expected_role": "buyer", "reason": "Missing CSRF"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.events(), [])

    def test_role_demotion_revokes_builder_and_preserves_workspace_without_access(self):
        self.assertEqual(self.change(builder_company="Verified builder").status_code, 200)
        builder = self.login(3)
        with self.factory() as session: workspace = session.get(User, 3).builder_id
        response = self.change(role="buyer", expected="builder")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(builder.get("/api/builder/enquiries").status_code, 401)
        self.assertEqual(self.login(3).get("/api/builder/enquiries").status_code, 403)
        with self.factory() as session: self.assertEqual(session.get(User, 3).builder_id, workspace)
        self.assertEqual(len(self.events()), 2)

    def test_last_registered_admin_cannot_demote_or_delete_their_account(self):
        self.assertEqual(self.change(target=2, role="buyer", expected="admin").status_code, 409)
        self.assertEqual(self.staff.post("/api/me/delete", headers=HEADERS).status_code, 409)
        self.assertEqual(self.events(), [])

    def test_self_demotion_with_another_admin_requires_fresh_signin(self):
        self.assertEqual(self.change(role="admin").status_code, 200)
        response = self.change(target=2, role="buyer", expected="admin")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["reauthenticate"])
        self.assertEqual(self.staff.get("/api/admin/accounts").status_code, 401)

    def test_stale_actor_cannot_use_old_admin_authority_in_service(self):
        with self.factory() as session:
            session.get(User, 2).role = "buyer"; session.commit()
            with self.assertRaises(account_roles.RoleChangeError) as caught:
                account_roles.change(session, 2, 3, "admin", "buyer", "Stale authority")
            self.assertEqual(caught.exception.status, 403)
            session.rollback()
        self.assertEqual(self.events(), [])

    def test_demo_helpers_cannot_create_or_activate_privileged_accounts_in_production(self):
        import enquiries
        with self.factory() as session:
            before = session.scalar(select(func.count(User.id)))
            enquiries.ensure_demo_builder(session)
            self.assertEqual(session.scalar(select(func.count(User.id))), before)
            fake = User(role="admin", name="Unactivated seed", email="demo.admin@propclue.test")
            session.add(fake); session.commit()
            auth.ensure_demo_credentials(session, "known-demo-password")
            self.assertIsNone(session.get(auth.UserCredential, fake.id))

    def test_account_search_is_paginated_and_treats_wildcards_as_text(self):
        response = self.staff.get("/api/admin/accounts?q=Buyer").json()
        self.assertEqual([u["id"] for u in response["items"]], [3])
        self.assertEqual(self.staff.get("/api/admin/accounts?q=%25").json()["items"], [])
        self.assertEqual(self.staff.get("/api/admin/accounts?page=0").status_code, 422)

    def test_builder_content_changes_return_for_review_and_keep_last_approved_copy(self):
        item = self.create(linked=True)
        self.assertEqual(self.decision(item["review"]["revision_id"]).status_code, 200)
        changed = {**item["data"], "name": "Unapproved builder edit", "review_status": "approved"}
        response = self.builder.put(f"/api/builder/listings/{item['id']}", headers=HEADERS,
            json={"status": "Active", "data": changed})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["review"]["status"], "pending")
        self.assertEqual(self.buyer.get("/api/listings/55").json()["name"], "Review Towers")
        self.assertEqual(self.builder.get("/api/admin/listing-reviews").status_code, 403)

    def test_production_demo_reset_cannot_erase_role_audit_or_reseed_admin_accounts(self):
        self.assertEqual(self.change(role="admin").status_code, 200)
        response = self.staff.post("/api/admin/reset-demo", headers=HEADERS, json={"confirm": "RESET"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(len(self.events()), 1)


class RoleConcurrencyTests(unittest.TestCase):
    def test_competing_admin_demotions_cannot_remove_all_admins(self):
        with tempfile.TemporaryDirectory() as folder:
            engine = create_engine("sqlite:///" + str(Path(folder) / "roles.db"), connect_args={"timeout": 20})
            Base.metadata.create_all(engine)
            factory = sessionmaker(bind=engine, expire_on_commit=False)
            with factory() as session:
                hashed = auth.hash_password(PASSWORD)
                for index in (1, 2):
                    session.add(User(id=index, role="admin", name=f"Admin {index}", email=f"admin{index}@roles.test"))
                    session.flush(); session.add(auth.UserCredential(user_id=index, password_hash=hashed))
                session.commit()
            def demote(actor):
                with factory() as session:
                    try:
                        account_roles.change(session, actor, 3 - actor, "buyer", "admin", "Competing role change")
                        return 200
                    except account_roles.RoleChangeError as exc:
                        session.rollback(); return exc.status
            with ThreadPoolExecutor(max_workers=2) as pool: statuses = list(pool.map(demote, [1, 2]))
            self.assertEqual(sorted(statuses), [200, 403])
            with factory() as session:
                self.assertEqual(session.scalar(select(func.count(User.id)).where(User.role == "admin")), 1)
                self.assertEqual(session.scalar(select(func.count(AuditLog.id)).where(AuditLog.action == "account_role_changed")), 1)
            engine.dispose()

    def test_empty_production_database_never_seeds_admin_or_builder_identities(self):
        engine = create_engine("sqlite://")
        factory = sessionmaker(bind=engine)
        with patch.object(database, "engine", engine), patch.object(database, "SessionLocal", factory), patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "0"}):
            database.init_db()
            with factory() as session: self.assertEqual(session.scalar(select(func.count(User.id))), 0)
        engine.dispose()
