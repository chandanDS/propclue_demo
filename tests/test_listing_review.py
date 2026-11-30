"""Isolated review lifecycle and public visibility tests. No local or source DB writes."""
import copy
import json
import unittest
from unittest.mock import patch

import pandas as pd
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import auth
import enquiries
from database import Base, Builder, User
from portfolio_editor import PortfolioListing
from api import buyer_data, deps, listing_review
from api.main import app
from api.models import ListingPublication, ListingRevision, BuilderProjectClaim, BuilderProjectAssignment
from pipelines.sources import portfolio

HEADERS = {"X-PropClue": "1"}


class ListingReviewTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        @event.listens_for(self.engine, "connect")
        def enforce_foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.factory() as session:
            builder = Builder(name="Review Builder", city="Bengaluru", segment="Mid")
            other = Builder(name="Other Builder", city="Bengaluru", segment="Mid")
            session.add_all([builder, other]); session.flush()
            users = [User(role="builder", name="Builder", email="builder@review.test", builder_id=builder.id),
                     User(role="admin", name="PropClue staff", email="staff@review.test"),
                     User(role="buyer", name="Buyer", email="buyer@review.test"),
                     User(role="builder", name="Other", email="other@review.test", builder_id=other.id)]
            session.add_all(users); session.commit()
            self.builder_id = builder.id
            self.clients = []
            for user in users:
                client = TestClient(app)
                client.cookies.set(deps.COOKIE, auth.start_session(session, user, "review test"))
                self.clients.append(client)
        self.builder, self.staff, self.buyer, self.other = self.clients
        def test_db():
            with self.factory() as session:
                yield session
        app.dependency_overrides[deps.db] = test_db
        localities = pd.DataFrame([{"slug": "bangalore-hebbal", "name": "Hebbal", "city_slug": "bangalore", "city": "Bengaluru"}])
        frame = pd.DataFrame([{"id": 55, "project_name": "Catalogue original", "city_slug": "bangalore", "builder_name": "Review Builder",
            "locality_slug": "hebbal", "locality_match_slug": "bangalore-hebbal", "rera_number": "BASE-RERA", "demo_details": {}, "demo_fields": []}])
        self.patches = [patch.object(listing_review, "SessionLocal", self.factory),
                        patch("database.SessionLocal", self.factory),
                        patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "0"}),
                        patch.object(buyer_data, "_source_catalogue", return_value=(localities, frame, {}, {}, {})),
                        patch("api.builder_work.photos_by_listing", return_value={}),
                        patch("api.builder_work.pe._activity", return_value={}),
                        patch("api.builder_work.catalog", return_value=(localities, frame, True)),
                        patch("api.builder_common.catalog", return_value=(localities, frame, True)),
                        patch("api.project_claims.catalog", return_value=(localities, frame, True)),
                        patch.object(portfolio, "_engine", return_value=self.engine)]
        for item in self.patches: item.start()
        self.data = {"name": "Review Towers", "rera": "PRM/KA/REAL-123", "locality": "Hebbal", "address": "12 Main Road",
                     "units": [{"Configuration": "2 BHK", "Price from (₹ L)": 80, "Carpet area (sq ft)": 900}], "documents": {}}

    def tearDown(self):
        app.dependency_overrides.clear()
        for item in reversed(self.patches): item.stop()
        for client in self.clients: client.close()
        self.engine.dispose()

    def upload(self, client=None):
        from api.models import ListingDocument, ListingDocumentOwner
        import uuid
        owner_id = 4 if client is self.other else 1
        with self.factory() as session:
            owner = session.get(User, owner_id)
            doc = ListingDocument(id=str(uuid.uuid4()), builder_id=owner.builder_id, kind="RERA certificate",
                filename="legacy-rera.pdf", content_type="application/pdf", content=b"%PDF-1.4\nreview document")
            session.add(doc); session.flush()
            session.add(ListingDocumentOwner(document_id=doc.id, user_id=owner_id)); session.commit()
            return "/api/listing-documents/" + doc.id

    def create(self, submit=True, linked=False):
        data = copy.deepcopy(self.data)
        data["documents"]["RERA certificate"] = self.upload()
        response = self.builder.post("/api/builder/listings", json={"status": "Active" if submit else "Draft", "data": data}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()
        if linked:
            with self.factory() as session:
                session.get(PortfolioListing, item["id"]).listing_id = 55
                claim = BuilderProjectClaim(builder_id=self.builder_id, catalogue_id=55, project_name="Catalogue original",
                    evidence="Confirmed test project", status="approved", submitted_by=1, reviewed_by=2)
                session.add(claim); session.flush()
                session.add(BuilderProjectAssignment(catalogue_id=55, builder_id=self.builder_id, claim_id=claim.id, approved_by=2))
                session.commit()
        return item

    def decision(self, revision_id, decision="approved", note=""):
        return self.staff.post(f"/api/admin/listing-reviews/{revision_id}/decision", json={"decision": decision, "note": note,
                               "rera_checked": True, "documents_checked": True}, headers=HEADERS)

    def test_new_listing_hidden_until_approval_and_documents_private(self):
        item = self.create()
        lid = -item["id"]
        doc = item["data"]["documents"]["RERA certificate"]
        self.assertEqual(self.buyer.get(f"/api/listings/{lid}").status_code, 404)
        self.assertEqual(self.buyer.get(doc).status_code, 404)
        self.assertEqual(self.other.get(doc).status_code, 404)
        self.assertEqual(self.staff.get(doc).status_code, 200)
        self.assertEqual(self.decision(item["review"]["revision_id"]).status_code, 200)
        detail = self.buyer.get(f"/api/listings/{lid}")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["name"], "Review Towers")
        self.assertEqual(detail.json()["price_min"], 8_000_000)
        self.assertTrue(detail.json()["approved_at"])
        self.assertEqual(self.buyer.get(doc).status_code, 200)
        with patch("api.buyer_compare.source_data.load_area_highlights", return_value={}):
            compare = self.buyer.get(f"/api/compare/projects?ids={lid}")
        self.assertEqual(compare.status_code, 200, compare.text)
        self.assertEqual(compare.json()["projects"][0]["name"], "Review Towers")

    def test_edits_and_send_back_keep_last_approved_then_resubmit(self):
        item = self.create(linked=True)
        self.assertEqual(self.buyer.get("/api/listings/55").json()["name"], "Catalogue original")
        self.assertEqual(self.decision(item["review"]["revision_id"]).status_code, 200)
        edited = {**item["data"], "name": "Changed Towers", "rera": "CORRECTED-456"}
        response = self.builder.put(f"/api/builder/listings/{item['id']}", json={"status": "Active", "data": edited}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        revision = response.json()["review"]["revision_id"]
        self.assertEqual(self.buyer.get("/api/listings/55").json()["rera_number"], self.data["rera"])
        self.assertEqual(self.decision(revision, "sent_back", "Please correct the RERA number.").status_code, 200)
        self.assertEqual(self.buyer.get("/api/listings/55").json()["name"], "Review Towers")
        with self.factory() as session:
            self.assertEqual(listing_review.summary(session, session.get(PortfolioListing, item["id"]))["note"], "Please correct the RERA number.")
            self.assertTrue(session.scalar(select(enquiries.Notification).where(enquiries.Notification.body == "Please correct the RERA number.")))
        sent = self.builder.post(f"/api/builder/listings/{item['id']}/submit", headers=HEADERS)
        self.assertEqual(self.decision(sent.json()["review"]["revision_id"]).status_code, 200)
        self.assertEqual(self.buyer.get("/api/listings/55").json()["name"], "Changed Towers")
        self.assertEqual(self.buyer.get("/api/catalogue?q=Changed").json()["items"][0]["name"], "Changed Towers")
        self.assertEqual(buyer_data.raw_listing(55)["project_name"], "Changed Towers")

    def test_staff_permissions_required_checks_and_note(self):
        item = self.create()
        path = f"/api/admin/listing-reviews/{item['review']['revision_id']}/decision"
        for client in (self.builder, self.buyer, self.other):
            self.assertEqual(client.get("/api/admin/listing-reviews").status_code, 403)
            self.assertEqual(client.post(path, json={"decision": "approved"}, headers=HEADERS).status_code, 403)
        self.assertEqual(TestClient(app).get("/api/admin/listing-reviews").status_code, 401)
        self.assertEqual(self.staff.post(path, json={"decision": "approved"}, headers=HEADERS).status_code, 400)
        self.assertEqual(self.decision(item["review"]["revision_id"], "sent_back", " ").status_code, 400)
        self.assertEqual(self.staff.post(path, json={"decision": "approved"}).status_code, 403)

    def test_stale_review_cannot_publish_replaced_or_decided_submission(self):
        item = self.create()
        old = item["review"]["revision_id"]
        response = self.builder.put(f"/api/builder/listings/{item['id']}", json={"status": "Draft", "data": {**item["data"], "name": "New draft"}}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.decision(old).status_code, 409)
        sent = self.builder.post(f"/api/builder/listings/{item['id']}/submit", headers=HEADERS)
        current = sent.json()["review"]["revision_id"]
        self.assertEqual(self.decision(current).status_code, 200)
        self.assertEqual(self.decision(current, "sent_back", "Too late").status_code, 409)

    def test_replacement_documents_only_become_public_after_approval(self):
        item = self.create()
        old = item["data"]["documents"]["RERA certificate"]
        self.decision(item["review"]["revision_id"])
        new = self.upload()
        edited = {**item["data"], "documents": {"RERA certificate": new}}
        response = self.builder.put(f"/api/builder/listings/{item['id']}", json={"status": "Active", "data": edited}, headers=HEADERS)
        revision = response.json()["review"]["revision_id"]
        self.assertEqual(self.buyer.get(old).status_code, 200)
        self.assertEqual(self.buyer.get(new).status_code, 404)
        self.assertEqual(self.buyer.get(f"/api/listings/{-item['id']}").json()["documents"]["RERA certificate"], old)
        self.decision(revision)
        self.assertEqual(self.buyer.get(old).status_code, 404)
        self.assertEqual(self.buyer.get(new).status_code, 200)

    def test_no_live_bypass_and_document_validation(self):
        response = self.builder.post("/api/builder/listings", json={"status": "Active", "data": self.data}, headers=HEADERS)
        self.assertEqual(response.status_code, 400)
        draft = self.builder.post("/api/builder/listings", json={"status": "Draft", "data": self.data}, headers=HEADERS).json()
        self.assertEqual(self.builder.patch(f"/api/builder/listings/{draft['id']}/live", json={"live": True}, headers=HEADERS).status_code, 400)
        self.assertEqual(self.other.put(f"/api/builder/listings/{draft['id']}", json={"data": self.data}, headers=HEADERS).status_code, 404)
        forged = {**self.data, "documents": {"RERA certificate": self.upload(self.other)}}
        self.assertEqual(self.builder.put(f"/api/builder/listings/{draft['id']}", json={"data": forged}, headers=HEADERS).status_code, 400)
        self.assertEqual(self.builder.post("/api/builder/listing-documents", data={"kind": "RERA certificate", "listing_id": draft["id"]},
            files={"file": ("fake.pdf", b"<script>alert(1)</script>", "application/pdf")}, headers=HEADERS).status_code, 400)

    def test_pipeline_and_map_only_use_approved_copy_and_hide_immediately(self):
        item = self.create(linked=True)
        payload, _ = portfolio._fetch({})
        self.assertEqual(json.loads(payload)["rows"], [])
        self.decision(item["review"]["revision_id"])
        changed = {**item["data"], "name": "Pending project", "units": [{"Price from (₹ L)": 999}]}
        self.builder.put(f"/api/builder/listings/{item['id']}", json={"status": "Active", "data": changed}, headers=HEADERS)
        payload, _ = portfolio._fetch({})
        self.assertEqual(json.loads(json.loads(payload)["rows"][0]["data_json"])["name"], "Review Towers")
        collection = {"features": [{"properties": {"id": "listing-55", "name": "Stale cache", "price_min": 0}}]}
        visible = listing_review.map_collection(collection)
        self.assertEqual(visible["features"][0]["properties"]["name"], "Review Towers")
        self.assertEqual(visible["features"][0]["properties"]["price_min"], 8_000_000)
        related = {"projects": [{"id": "listing-55", "name": "Stale cache"}]}
        self.assertEqual(listing_review.map_related(related)["projects"][0]["name"], "Review Towers")
        self.builder.patch(f"/api/builder/listings/{item['id']}/live", json={"live": False}, headers=HEADERS)
        self.assertEqual(self.buyer.get("/api/listings/55").status_code, 404)
        self.assertEqual(listing_review.map_collection(collection)["features"], [])
        self.assertEqual(listing_review.map_related(related)["projects"], [])
        self.assertEqual(self.decision(self.staff.get("/api/admin/listing-reviews?status=all").json()["items"][0]["id"]).status_code, 409)


if __name__ == "__main__":
    unittest.main()
