"""T96: actual API/workflow and isolated DB; no real messages or external calls."""
import json
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import select

import auth
import enquiries
import transactional_email as mail
from api.main import app
from database import User
from tests import test_listing_review
from tests.test_listing_review import HEADERS

CONFIG = {"PROPCLUE_EMAIL_ENABLED": "1", "RESEND_API_KEY": "test-provider-key",
          "PROPCLUE_EMAIL_TOKEN_SECRET": "test-only-secret-which-is-over-32-characters",
          "PROPCLUE_EMAIL_DOMAIN_VERIFIED": "1", "PROPCLUE_EMAIL_DOMAIN": "mail.propftx.com",
          "PROPCLUE_EMAIL_FROM": "PropClue <notifications@mail.propftx.com>",
          "PROPCLUE_EMAIL_APP_URL": "https://demo.propclue.com"}


class TransactionalEmailTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_listing_review.ListingReviewTests()
        self.fixture.setUp()
        self.builder, self.staff, self.buyer, self.other = self.fixture.clients
        self.config = patch.dict("os.environ", CONFIG)
        self.config.start()
        self.http = patch.object(mail.httpx, "post", return_value=Mock(status_code=200, json=lambda: {"id": "provider-test-id"}))
        self.post = self.http.start()
        self.item = self.fixture.create(submit=False)
        with self.fixture.factory() as session:
            session.add(auth.UserCredential(user_id=3, password_hash=auth.hash_password("test-old-password")))
            session.commit()

    def tearDown(self):
        self.http.stop()
        self.config.stop()
        self.fixture.tearDown()

    def rows(self):
        with self.fixture.factory() as session:
            return session.scalars(select(mail.EmailOutbox).order_by(mail.EmailOutbox.created_at)).all()

    def request(self):
        with self.fixture.factory() as session:
            buyer = session.get(User, 3)
            return enquiries.submit(session, buyer, {"id": -self.item["id"], "project_name": "Real Towers",
                "builder_name": "Review Builder", "Locality": "Hebbal"}, "enquiry", name="Buyer",
                phone="9876543210", email="untrusted-form@different.test", message="Please share details")

    def test_reset_queues_without_logging_or_leaking_token_and_delivers_once(self):
        with patch("api.accounts.log.warning") as logger:
            known = self.buyer.post("/api/auth/forgot", json={"email": "buyer@review.test"},
                headers={**HEADERS, "Origin": "https://attacker.test"})
            unknown = self.buyer.post("/api/auth/forgot", json={"email": "unknown@review.test"}, headers=HEADERS)
        self.assertEqual(known.status_code, 200)
        self.assertEqual(known.json(), unknown.json())
        self.assertNotIn("dev_link", known.json())
        logger.assert_not_called()
        self.post.assert_not_called()
        jobs = self.rows()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].template, "reset")
        self.assertNotIn("token", jobs[0].payload_json)
        self.assertEqual(mail.deliver_batch(self.fixture.factory), 1)
        payload = self.post.call_args.kwargs["json"]
        self.assertEqual(payload["to"], ["buyer@review.test"])
        self.assertIn("Reset password", payload["text"])
        self.assertNotIn("attacker.test", payload["text"])
        self.assertNotIn("List-Unsubscribe", str(payload.get("headers")))
        url = next(line.split("Reset password: ")[1] for line in payload["text"].splitlines() if line.startswith("Reset password: "))
        token = parse_qs(urlsplit(url).query)["token"][0]
        with self.fixture.factory() as session:
            self.assertTrue(auth.reset_token_is_valid(session, token))
            auth.complete_password_reset(session, token, "new-correct-password")
            self.assertFalse(auth.reset_token_is_valid(session, token))
        self.assertEqual(self.rows()[0].payload_json, "{}")
        self.assertEqual(self.rows()[0].state, "sent")
        self.assertEqual(mail.deliver_batch(self.fixture.factory), 0)
        self.assertEqual(self.post.call_count, 1)

    def test_request_and_status_templates_use_owner_and_account_inbox(self):
        request = self.request()
        rows = self.rows()
        self.assertEqual([(r.template, r.recipient) for r in rows], [("new_request", "builder@review.test")])
        with self.fixture.factory() as session:
            row = session.get(enquiries.CatalogEnquiry, request.id)
            enquiries.advance(session, row, "We can help <script>bad()</script>")
        self.assertEqual(self.rows()[-1].recipient, "buyer@review.test")
        self.assertEqual(mail.deliver_batch(self.fixture.factory), 2)
        messages = [c.kwargs["json"] for c in self.post.call_args_list]
        self.assertIn("New enquiry", messages[0]["subject"])
        self.assertIn("Status: Contacted", messages[1]["text"])
        self.assertIn("&lt;script&gt;", messages[1]["html"])
        self.assertNotIn("<script>", messages[1]["html"])
        for message in messages:
            self.assertIn("List-Unsubscribe", message["headers"])
            self.assertIn("Unsubscribe", message["html"])

    def test_unsubscribe_works_without_login_and_suppresses_queued_optional_mail(self):
        self.request()
        with self.fixture.factory() as session:
            token = mail.preference(session, 1).unsubscribe_token
        path = "/api/email/unsubscribe/" + token
        from fastapi.testclient import TestClient
        anonymous = TestClient(app)
        try:
            self.assertEqual(anonymous.get(path).status_code, 200)
            self.assertTrue(self.builder.get("/api/me/email-preferences").json()["request_updates"])
            self.assertEqual(anonymous.post(path, data={"List-Unsubscribe": "One-Click"}).status_code, 200)
            self.assertEqual(anonymous.post(path).status_code, 200)
            self.assertEqual(anonymous.post("/api/email/unsubscribe/" + "x" * 43).status_code, 404)
            self.assertEqual(anonymous.get("/api/me/email-preferences").status_code, 401)
        finally:
            anonymous.close()
        self.assertFalse(self.builder.get("/api/me/email-preferences").json()["request_updates"])
        mail.deliver_batch(self.fixture.factory)
        self.post.assert_not_called()
        self.assertEqual(self.rows()[0].state, "suppressed")
        # Authenticated opt-in restores optional mail; token alone cannot opt in.
        self.assertEqual(self.builder.put("/api/me/email-preferences", json={"request_updates": True}, headers=HEADERS).status_code, 200)
        self.request()
        self.assertEqual(len(self.rows()), 2)

    def test_password_resets_remain_available_after_opt_out_and_are_throttled(self):
        self.buyer.put("/api/me/email-preferences", json={"request_updates": False}, headers=HEADERS)
        for _ in range(2):
            self.buyer.post("/api/auth/forgot", json={"email": "buyer@review.test"}, headers=HEADERS)
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(mail.deliver_batch(self.fixture.factory), 1)
        self.assertEqual(self.rows()[0].state, "sent")

    def test_retry_reuses_provider_idempotency_and_lease_prevents_duplicate_send(self):
        self.request()
        row = self.rows()[0]
        self.post.return_value = Mock(status_code=429)
        mail.process_one(self.fixture.factory, row.id)
        self.assertEqual(self.rows()[0].state, "pending")
        first_key = self.post.call_args.kwargs["headers"]["Idempotency-Key"]
        first_payload = self.post.call_args.kwargs["json"]
        with self.fixture.factory() as session:
            job = session.get(mail.EmailOutbox, row.id)
            job.next_attempt_at = datetime.utcnow() - timedelta(seconds=1)
            session.commit()
        self.post.return_value = Mock(status_code=200, json=lambda: {"id": "ok"})
        mail.process_one(self.fixture.factory, row.id)
        self.assertEqual(self.post.call_args.kwargs["headers"]["Idempotency-Key"], first_key)
        self.assertEqual(self.post.call_args.kwargs["json"], first_payload)
        self.assertEqual(self.rows()[0].state, "sent")
        self.assertFalse(mail.process_one(self.fixture.factory, row.id))
        self.assertEqual(self.post.call_count, 2)

    def test_configuration_expiry_and_permanent_failure(self):
        self.request()
        with patch.dict("os.environ", {"PROPCLUE_EMAIL_DOMAIN_VERIFIED": "0"}):
            with self.assertRaises(mail.DeliveryError):
                mail.deliver_batch(self.fixture.factory)
        self.assertEqual(self.rows()[0].attempts, 0)
        row = self.rows()[0]
        with self.fixture.factory() as session:
            session.get(mail.EmailOutbox, row.id).expires_at = datetime.utcnow() - timedelta(seconds=1)
            session.commit()
        mail.process_one(self.fixture.factory, row.id)
        self.assertEqual(self.rows()[0].state, "expired")
        self.post.assert_not_called()
        self.request()
        self.post.return_value = Mock(status_code=422)
        mail.deliver_batch(self.fixture.factory)
        self.assertEqual(self.rows()[-1].state, "failed")
        self.assertEqual(self.rows()[-1].last_error, "provider_http_422")

    def test_new_request_is_suppressed_after_builder_loses_ownership(self):
        from api.models import PortfolioListingOwner
        self.request()
        with self.fixture.factory() as session:
            session.get(PortfolioListingOwner, self.item["id"]).user_id = 4
            session.commit()
        mail.deliver_batch(self.fixture.factory)
        self.assertEqual(self.rows()[0].state, "suppressed")
        self.post.assert_not_called()

    def test_close_also_queues_buyer_status_change_atomically(self):
        request = self.request()
        with self.fixture.factory() as session:
            enquiries.close(session, session.get(enquiries.CatalogEnquiry, request.id), "Project unavailable")
        self.assertEqual(json.loads(self.rows()[-1].payload_json)["status"], "Closed")
        self.assertEqual(self.rows()[-1].template, "status_change")
        self.assertEqual(self.buyer.get("/api/admin/email-status").status_code, 403)
        self.assertEqual(self.staff.get("/api/admin/email-status").json()["outbox"]["pending"], 2)

    def test_failed_request_transaction_never_leaves_an_email_job(self):
        with patch.object(mail, "queue_request", side_effect=RuntimeError("test rollback")):
            with self.assertRaises(RuntimeError):
                self.request()
        self.assertEqual(self.rows(), [])
        with self.fixture.factory() as session:
            self.assertEqual(session.scalars(select(enquiries.CatalogEnquiry)).all(), [])

    def test_active_lease_blocks_duplicate_and_stale_lease_recovers(self):
        self.request()
        row = self.rows()[0]
        with self.fixture.factory() as session:
            job = session.get(mail.EmailOutbox, row.id)
            job.state, job.claim_token = "sending", "old-worker"
            job.lease_until = datetime.utcnow() + timedelta(minutes=2)
            session.commit()
        self.assertFalse(mail.process_one(self.fixture.factory, row.id))
        self.post.assert_not_called()
        with self.fixture.factory() as session:
            session.get(mail.EmailOutbox, row.id).lease_until = datetime.utcnow() - timedelta(seconds=1)
            session.commit()
        self.assertTrue(mail.process_one(self.fixture.factory, row.id))
        self.assertEqual(self.rows()[0].state, "sent")
        self.assertEqual(self.post.call_count, 1)

    def test_token_unsubscribe_exception_does_not_disable_general_csrf_checks(self):
        self.assertEqual(self.builder.put("/api/me/email-preferences", json={"request_updates": False}).status_code, 403)
        self.assertEqual(self.buyer.post("/api/auth/forgot", json={"email": "buyer@review.test"}).status_code, 403)
        self.assertEqual(self.builder.put("/api/me/email-preferences", json={"request_updates": "false"}, headers=HEADERS).status_code, 422)


class DomainVerificationTests(unittest.TestCase):
    def test_spf_and_dkim_must_both_be_verified(self):
        from api.email_worker import check_domain
        data = {"name": "mail.propftx.com", "status": "verified", "records": [
            {"record": "SPF", "status": "verified"}, {"record": "DKIM", "status": "pending"}]}
        with patch.dict("os.environ", {**CONFIG, "RESEND_DOMAIN_ID": "domain-test-id"}), \
                patch("api.email_worker.httpx.get", return_value=Mock(status_code=200, json=lambda: data)), patch("builtins.print"):
            with self.assertRaises(SystemExit):
                check_domain()
            data["records"][1]["status"] = "verified"
            check_domain()
