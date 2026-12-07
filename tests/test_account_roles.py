"""Public account types, existing admin sign-in and project review regressions."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
import auth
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

    def login(self, user_id):
        with self.factory() as session: email = session.get(User, user_id).email
        client = TestClient(app); self.clients.append(client)
        response = client.post("/api/auth/signin", json={"email": email, "password": PASSWORD}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        return client

    def test_signup_supported_roles_never_grants_admin_or_existing_workspace(self):
        for mode in ("0", "1"):
            with patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": mode, "PROPCLUE_ADMIN_EMAIL": "admin@propclue-qa.in"}):
                for index, role in enumerate(("Admin", "Builder", "Channel partner", "buyer")):
                    response = self.buyer.post("/api/auth/signup", headers=HEADERS, json={
                        "name": "New account", "email": f"role-{mode}-{index}@propclue-qa.in", "password": PASSWORD,
                        "role": role, "builder_id": 1, "builder_company": "Untrusted company", "is_admin": True,
                        "approved": True, "roles": ["admin"], "partner_company": "Untrusted partner"})
                    self.assertEqual(response.status_code, 200, response.text)
                    expected = {"Builder": "builder", "Channel partner": "channel_partner"}.get(role, "buyer")
                    self.assertEqual(response.json()["user"]["role"], expected)
                    if expected == "builder":
                        self.assertNotIn(response.json()["user"]["builder"]["id"], (1, 2))
                        if mode == "0":  # Explicit demo mode may populate labelled sample enquiries.
                            self.assertEqual(self.buyer.get("/api/builder/enquiries").json()["items"], [])
                    else:
                        self.assertIsNone(response.json()["user"]["builder"])
                        self.assertEqual(self.buyer.get("/api/builder/enquiries").status_code, 403)
                    self.assertEqual(self.buyer.get("/api/admin/listing-reviews").status_code, 403)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count(Builder.id))), 4)
            self.assertEqual(session.scalar(select(func.count(ChannelPartnerProfile.id))), 2)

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

    def test_registered_builder_project_requires_review_and_rejection_comments(self):
        import uuid
        from api.models import ListingDocument, ListingDocumentOwner
        client = TestClient(app); self.clients.append(client)
        signup = client.post("/api/auth/signup", headers=HEADERS, json={
            "name": "New builder", "email": "new-builder@propclue-qa.in", "password": PASSWORD,
            "role": "builder", "builder_company": "New builder company", "builder_id": 1})
        self.assertEqual(signup.status_code, 200, signup.text)
        user = signup.json()["user"]
        self.assertEqual(client.get("/api/me").json()["user"]["role"], "builder")
        self.assertEqual(client.get("/api/builder/listings").json()["items"], [])
        with self.factory() as session:
            doc = ListingDocument(id=str(uuid.uuid4()), builder_id=user["builder"]["id"], kind="RERA certificate",
                filename="new-builder.pdf", content_type="application/pdf", content=b"%PDF-1.4\nreview document")
            session.add(doc); session.flush()
            session.add(ListingDocumentOwner(document_id=doc.id, user_id=user["id"])); session.commit()
            url = "/api/listing-documents/" + doc.id
        created = client.post("/api/builder/listings", headers=HEADERS, json={"status": "Active", "data": {
            **self.data, "documents": {"RERA certificate": url}}})
        self.assertEqual(created.status_code, 200, created.text)
        item = created.json(); lid = -item["id"]; revision = item["review"]["revision_id"]
        self.assertFalse(item["review"]["has_approved_version"])
        self.assertEqual(self.buyer.get(f"/api/listings/{lid}").status_code, 404)
        self.assertIn(revision, [r["id"] for r in self.staff.get("/api/admin/listing-reviews").json()["items"]])
        with self.factory() as session:
            self.assertTrue(session.scalar(select(fixtures.enquiries.Notification).where(
                fixtures.enquiries.Notification.user_id == 2,
                fixtures.enquiries.Notification.page == "admin/reviews")))
        self.assertEqual(self.decision(revision, "rejected", " ").status_code, 400)
        self.assertEqual(self.decision(revision, "rejected", "Please upload a clearer certificate.").status_code, 200)
        rejected = client.get("/api/builder/listings").json()["items"][0]
        self.assertEqual(rejected["review"]["status"], "rejected")
        self.assertIn("clearer certificate", rejected["review"]["note"])
        self.assertFalse(rejected["review"]["has_approved_version"])
        self.assertEqual(self.buyer.get(f"/api/listings/{lid}").status_code, 404)
        again = client.post(f"/api/builder/listings/{item['id']}/submit", headers=HEADERS).json()
        self.assertEqual(self.decision(again["review"]["revision_id"], "approved", "Documents verified.").status_code, 200)
        published = client.get("/api/builder/listings").json()["items"][0]
        self.assertTrue(published["review"]["has_approved_version"])
        self.assertTrue(published["review"]["live"])
        self.assertEqual(published["review"]["note"], "Documents verified.")
        self.assertEqual(self.buyer.get(f"/api/listings/{lid}").status_code, 200)

    def test_partner_signup_is_pending_and_cannot_refer_or_use_builder_admin_routes(self):
        response = self.buyer.post("/api/auth/signup", headers=HEADERS, json={
            "name": "New partner", "email": "new-partner@propclue-qa.in", "password": PASSWORD,
            "role": "channel_partner", "partner_company": "Partner company", "builder_id": 1, "approved": True})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["user"]["role"], "channel_partner")
        self.assertFalse(self.buyer.get("/api/partner").json()["approved"])
        self.assertEqual(self.buyer.get("/api/admin/listing-reviews").status_code, 403)
        self.assertEqual(self.buyer.get("/api/builder/listings").status_code, 403)

    def test_admin_signin_tab_requires_an_existing_admin_account(self):
        client = TestClient(app); self.clients.append(client)
        with self.factory() as session:
            buyer_email = session.get(User, 3).email
            admin_email = session.get(User, 2).email
        wrong = client.post("/api/auth/signin", headers=HEADERS, json={
            "email": buyer_email, "password": PASSWORD, "role": "admin"})
        self.assertEqual(wrong.status_code, 403, wrong.text)
        self.assertIsNone(client.get("/api/me").json()["user"])
        correct = client.post("/api/auth/signin", headers=HEADERS, json={
            "email": admin_email, "password": PASSWORD, "role": "admin"})
        self.assertEqual(correct.status_code, 200, correct.text)
        self.assertEqual(correct.json()["user"]["role"], "admin")
        self.assertEqual(client.get("/api/admin/listing-reviews").status_code, 200)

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

    def test_production_demo_reset_is_disabled(self):
        response = self.staff.post("/api/admin/reset-demo", headers=HEADERS, json={"confirm": "RESET"})
        self.assertEqual(response.status_code, 403)


class ProductionSeedTests(unittest.TestCase):

    def test_empty_production_database_never_seeds_admin_or_builder_identities(self):
        engine = create_engine("sqlite://")
        factory = sessionmaker(bind=engine)
        with patch.object(database, "engine", engine), patch.object(database, "SessionLocal", factory), patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "0"}):
            database.init_db()
            with factory() as session: self.assertEqual(session.scalar(select(func.count(User.id))), 0)
        engine.dispose()
