"""Isolated consent, real-provider adapter, timing and recovery tests. No outbound traffic."""
import json
import unittest
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from sqlalchemy import select

import care_services as care
import care_delivery as delivery
import care_providers as providers
import enquiries
import transactional_email as mail
from database import ConsentRecord, User
from tests import test_listing_review
from tests.test_listing_review import HEADERS
from tests.test_transactional_email import CONFIG as EMAIL_CONFIG

CONFIG = {**EMAIL_CONFIG,
    "PROPCLUE_CAB_PARTNER_NAME": "Test Cab Partner", "PROPCLUE_CAB_PARTNER_URL": "https://cab.test/api", "PROPCLUE_CAB_PARTNER_TOKEN": "test-token",
    "PROPCLUE_LOAN_PARTNER_NAME": "Test Loan Partner", "PROPCLUE_LOAN_PARTNER_URL": "https://loan.test/api", "PROPCLUE_LOAN_PARTNER_TOKEN": "test-token",
    "TWILIO_ACCOUNT_SID": "AC" + "1" * 32, "TWILIO_AUTH_TOKEN": "test-twilio-token", "TWILIO_WHATSAPP_FROM": "whatsapp:+14155238886",
    "PROPCLUE_WHATSAPP_CARE_TEMPLATE_SID": "HX" + "2" * 32}
FIXED = datetime(2030, 1, 1)


class CareFlowTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_listing_review.ListingReviewTests()
        self.fixture.setUp()
        self.builder, self.staff, self.buyer, self.other = self.fixture.clients
        self.config = patch.dict("os.environ", CONFIG); self.config.start()
        self.clock = patch.object(care, "now", return_value=FIXED); self.clock.start()
        self.item = self.fixture.create()
        self.fixture.decision(self.item["review"]["revision_id"])
        with self.fixture.factory() as session:
            self.request = enquiries.submit(session, session.get(User, 3),
                {"id": -self.item["id"], "project_name": "Review Towers", "builder_name": "Review Builder", "Locality": "Hebbal"},
                "visit", name="Buyer", phone="9876543210", email="form-contact@unverified.test",
                visit_date=(FIXED + timedelta(days=2)).date(), visit_slot=enquiries.SLOTS[0], visitors=2)
            enquiries.advance(session, self.request)
        self.path = f"/api/builder/enquiries/{self.request.id}/care"
        self.consent_path = f"/api/me/requests/{self.request.id}/care-consent"
        self.read_path = f"/api/me/requests/{self.request.id}/care"
        self.transport = patch.object(providers, "send", side_effect=lambda job, payload:
            {"id": "real-provider-reference", "status": "cancelled" if job.action == "cancel_cab" else "confirmed" if job.action == "cab" else "accepted"})
        self.send_mock = self.transport.start()

    def tearDown(self):
        self.transport.stop(); self.clock.stop(); self.config.stop(); self.fixture.tearDown()

    def grant(self, **overrides):
        current = self.buyer.get(self.read_path).json()["consent"]
        body = {"expected_version": current["version"], "email": True, "whatsapp": True, "cab": True, "loan": True,
            "reminders": False, "cab_partner": care.partner("cab")["key"], "loan_partner": care.partner("loan")["key"],
            "pickup": "Buyer's actual pickup address", **overrides}
        response = self.buyer.put(self.consent_path, json=body, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def action(self, action, **body):
        return self.builder.post(self.path, json={"action": action, "idempotency_key": str(uuid.uuid4()), **body}, headers=HEADERS)

    def jobs(self, action=None):
        with self.fixture.factory() as session:
            query = select(care.CareJob).where(care.CareJob.request_id == self.request.id)
            if action:
                query = query.where(care.CareJob.action == action)
            return session.scalars(query.order_by(care.CareJob.created_at, care.CareJob.id)).all()

    def test_only_buyer_can_consent_and_only_owner_builder_can_act(self):
        response = self.action("location")
        self.assertEqual(response.status_code, 403)
        for client, expected in ((self.other, 404), (self.staff, 403), (self.buyer, 403)):
            self.assertEqual(client.post(self.path, json={"action": "location", "idempotency_key": str(uuid.uuid4())}, headers=HEADERS).status_code, expected)
        self.assertEqual(self.builder.put(self.consent_path, json={"expected_version": 0}, headers=HEADERS).status_code, 403)
        self.assertEqual(self.staff.put(self.consent_path, json={"expected_version": 0}, headers=HEADERS).status_code, 404)
        self.send_mock.assert_not_called()
        self.assertEqual(self.jobs(), [])

    def test_stale_consent_cannot_reenable_withdrawn_permissions(self):
        self.grant()
        current = self.buyer.get(self.read_path).json()["consent"]
        self.buyer.put(self.consent_path, json={"expected_version": current["version"]}, headers=HEADERS)
        stale = self.buyer.put(self.consent_path, json={"expected_version": current["version"], "email": True}, headers=HEADERS)
        self.assertEqual(stale.status_code, 409)
        self.assertFalse(self.buyer.get(self.read_path).json()["consent"]["email"])

    def test_docket_sends_real_materials_and_tracks_actual_delivery(self):
        self.grant()
        response = self.action("docket", items=["RERA certificate", "Price sheet", "Location map"])
        self.assertEqual(response.status_code, 200, response.text)
        job_id = response.json()["jobs"][0]["id"]
        self.assertEqual(response.json()["jobs"][0]["state"], "queued")
        self.send_mock.assert_not_called()
        delivery.process_one(self.fixture.factory, job_id)
        job = self.jobs("docket")[0]
        self.assertEqual(job.state, "accepted")
        dispatch = self.send_mock.call_args.args[1]
        self.assertEqual(dispatch["recipient"], "buyer@review.test")
        self.assertIn("80 lakh", dispatch["message"]["text"])
        self.assertIn("/api/listing-documents/", dispatch["message"]["text"])
        self.assertIn("google.com/maps", dispatch["message"]["text"])
        self.assertNotIn("form-contact@unverified.test", dispatch["message"]["text"])
        with self.fixture.factory() as session:
            session.get(care.CareJob, job_id).due_at = FIXED - timedelta(seconds=1); session.commit()
        with patch.object(providers, "poll", return_value={"status": "delivered"}):
            delivery.poll_one(self.fixture.factory, job_id)
        self.assertEqual(self.jobs("docket")[0].state, "delivered")

    def test_missing_documents_and_hidden_prices_are_not_sent(self):
        self.grant()
        self.assertEqual(self.action("docket", items=["Brochure"]).status_code, 409)
        self.builder.put(f"/api/builder/listings/{self.item['id']}", json={"data": {**self.item["data"], "show_price": False}, "status": "Draft"}, headers=HEADERS)
        self.assertEqual(self.action("docket", items=["Price sheet"]).status_code, 409)
        self.assertEqual(self.jobs(), [])

    def test_consent_and_email_unsubscribe_are_rechecked_before_dispatch(self):
        self.grant()
        job_id = self.action("location").json()["jobs"][0]["id"]
        self.grant(email=False)
        delivery.process_one(self.fixture.factory, job_id)
        self.send_mock.assert_not_called()
        self.assertEqual(self.jobs("location")[0].state, "cancelled")
        self.grant()
        job_id = self.action("location").json()["jobs"][0]["id"]
        with self.fixture.factory() as session:
            mail.set_preference(session, 3, False, "test"); session.commit()
        delivery.process_one(self.fixture.factory, job_id)
        self.assertEqual(next(j for j in self.jobs() if j.id == job_id).state, "cancelled")
        self.send_mock.assert_not_called()

    def test_cab_uses_consented_address_and_slot_time_without_fake_trip_details(self):
        self.grant()
        response = self.action("cab", cab_type="Sedan")
        self.assertEqual(response.status_code, 200, response.text)
        job = response.json()["jobs"][0]
        self.assertNotIn("trip", response.json())
        self.assertEqual(self.action("cab").json()["jobs"][0]["id"], job["id"])
        delivery.process_one(self.fixture.factory, job["id"])
        actual = self.send_mock.call_args.args[1]
        self.assertEqual(actual["pickup_address"], "Buyer's actual pickup address")
        self.assertEqual(actual["pickup_at"], "2030-01-03T03:45:00+00:00")  # 09:15 IST for 10:00 visit
        self.assertEqual(actual["customer"]["email"], "buyer@review.test")
        self.assertEqual(self.jobs("cab")[0].state, "confirmed")
        self.assertNotIn("plate", json.loads(self.jobs("cab")[0].result_json))
        self.assertEqual(self.action("cab", pickup="Builder-invented address").status_code, 400)

    def test_loan_referral_needs_exact_named_partner_and_deduplicates(self):
        self.grant(loan=False)
        self.assertEqual(self.action("loan").status_code, 403)
        self.grant()
        self.assertEqual(self.action("loan", partner="Unconsented lender").status_code, 400)
        job = self.action("loan").json()["jobs"][0]
        delivery.process_one(self.fixture.factory, job["id"])
        dispatch = self.send_mock.call_args.args[1]
        self.assertEqual(dispatch["consent"]["partner_key"], care.partner("loan")["key"])
        self.assertNotIn("pickup_address", dispatch)
        self.assertEqual(self.jobs("loan")[0].state, "accepted")
        self.assertEqual(self.action("loan").json()["jobs"][0]["id"], job["id"])
        self.assertEqual(self.send_mock.call_count, 1)

    def test_reminders_are_durable_at_24_and_2_hours_and_not_duplicated(self):
        self.grant(reminders=True)
        jobs = self.jobs("reminder")
        expected = {datetime(2030, 1, 2, 4, 30), datetime(2030, 1, 3, 2, 30)}
        self.assertEqual({j.scheduled_at for j in jobs}, expected)
        self.action("reminder"); self.action("reminder")
        self.grant(reminders=True, loan=False)  # An unrelated permission change must not duplicate reminders.
        self.assertEqual(len(self.jobs("reminder")), 2)
        delivery.process_one(self.fixture.factory, jobs[0].id)
        self.send_mock.assert_not_called()
        first = min(jobs, key=lambda j: j.scheduled_at)
        with patch.object(care, "now", return_value=first.scheduled_at):
            delivery.process_one(self.fixture.factory, first.id)
        self.assertEqual(self.send_mock.call_count, 1)
        self.assertEqual(next(j for j in self.jobs() if j.id == first.id).state, "accepted")

    def test_late_reminder_expires_and_rescheduling_cancels_old_times(self):
        self.grant(reminders=True)
        first = min(self.jobs("reminder"), key=lambda j: j.scheduled_at)
        with patch.object(care, "now", return_value=first.scheduled_at + timedelta(minutes=16)):
            delivery.process_one(self.fixture.factory, first.id)
        self.assertEqual(next(j for j in self.jobs() if j.id == first.id).state, "expired")
        with self.fixture.factory() as session:
            request = session.get(enquiries.CatalogEnquiry, self.request.id)
            request.visit_date += timedelta(days=1)
            care.cancel_stale(session, request); care.schedule_reminders(session, request); session.commit()
        self.assertEqual(len([j for j in self.jobs("reminder") if j.state == "queued"]), 2)
        self.send_mock.assert_not_called()

    def test_withdrawing_cab_requests_real_partner_cancellation(self):
        self.grant()
        job_id = self.action("cab").json()["jobs"][0]["id"]
        delivery.process_one(self.fixture.factory, job_id)
        self.grant(cab=False)
        self.assertEqual(self.jobs("cab")[0].state, "confirmed")
        cancel = self.jobs("cancel_cab")[0]
        delivery.process_one(self.fixture.factory, cancel.id)
        self.assertEqual(self.send_mock.call_args.args[1]["booking_id"], "real-provider-reference")
        self.assertNotIn("customer", self.send_mock.call_args.args[1])
        self.assertEqual(self.jobs("cab")[0].state, "cancelled")

    def test_unrelated_permission_update_does_not_cancel_a_confirmed_cab(self):
        self.grant()
        delivery.process_one(self.fixture.factory, self.action("cab").json()["jobs"][0]["id"])
        self.grant(loan=False)
        self.assertEqual(self.jobs("cab")[0].state, "confirmed")
        self.assertEqual(self.jobs("cancel_cab"), [])

    def test_transport_retry_reuses_frozen_payload_and_unknown_whatsapp_is_not_repeated(self):
        self.grant()
        job_id = self.action("location").json()["jobs"][0]["id"]
        self.send_mock.side_effect = providers.ProviderError("retry", retry=True)
        delivery.process_one(self.fixture.factory, job_id)
        frozen = self.send_mock.call_args.args[1]
        with self.fixture.factory() as session:
            session.get(care.CareJob, job_id).due_at = FIXED; session.commit()
        self.send_mock.side_effect = lambda j, d: {"id": "email-real", "status": "accepted"}
        delivery.process_one(self.fixture.factory, job_id)
        self.assertEqual(self.send_mock.call_args.args[1], frozen)
        wa = self.action("location", channel="whatsapp").json()["jobs"][0]["id"]
        self.send_mock.side_effect = providers.ProviderError("submission_unknown", unknown=True)
        delivery.process_one(self.fixture.factory, wa)
        count = self.send_mock.call_count
        self.assertFalse(delivery.process_one(self.fixture.factory, wa))
        self.assertEqual(self.send_mock.call_count, count)
        self.assertEqual(next(j for j in self.jobs() if j.id == wa).state, "unknown")

    def test_whatsapp_crash_after_attempt_marker_never_automatically_double_sends(self):
        self.grant()
        job_id = self.action("location", channel="whatsapp").json()["jobs"][0]["id"]
        self.send_mock.side_effect = RuntimeError("simulated crash")
        with self.assertRaises(RuntimeError):
            delivery.process_one(self.fixture.factory, job_id)
        with self.fixture.factory() as session:
            session.get(care.CareJob, job_id).lease_until = FIXED - timedelta(seconds=1); session.commit()
        self.send_mock.reset_mock()
        delivery.process_one(self.fixture.factory, job_id)
        self.send_mock.assert_not_called()
        self.assertEqual(next(j for j in self.jobs() if j.id == job_id).state, "unknown")

    def test_partner_and_global_contact_changes_block_pending_actions(self):
        self.grant()
        job_id = self.action("loan").json()["jobs"][0]["id"]
        with patch.dict("os.environ", {"PROPCLUE_LOAN_PARTNER_URL": "https://different.test/api"}):
            delivery.process_one(self.fixture.factory, job_id)
        self.send_mock.assert_not_called()
        self.assertEqual(self.jobs("loan")[0].state, "cancelled")
        job_id = self.action("location").json()["jobs"][0]["id"]
        with self.fixture.factory() as session:
            session.add(ConsentRecord(user_id=3, purpose="builder_contact", granted=False, source="test")); session.commit()
        delivery.process_one(self.fixture.factory, job_id)
        self.send_mock.assert_not_called()
        self.assertEqual(next(j for j in self.jobs() if j.id == job_id).state, "cancelled")

    def test_temporarily_removed_partner_credentials_block_then_resume(self):
        self.grant()
        job_id = self.action("loan").json()["jobs"][0]["id"]
        with patch.dict("os.environ", {"PROPCLUE_LOAN_PARTNER_TOKEN": ""}):
            delivery.process_one(self.fixture.factory, job_id)
        self.assertEqual(self.jobs("loan")[0].state, "blocked")
        self.send_mock.assert_not_called()
        with self.fixture.factory() as session:
            session.get(care.CareJob, job_id).due_at = FIXED; session.commit()
        delivery.process_one(self.fixture.factory, job_id)
        self.assertEqual(self.jobs("loan")[0].state, "accepted")

    def test_action_key_conflicts_and_vehicle_capacity_are_checked(self):
        self.grant()
        key = str(uuid.uuid4())
        first = self.action("location", idempotency_key=key)
        same = self.action("location", idempotency_key=key)
        self.assertEqual(first.json()["jobs"][0]["id"], same.json()["jobs"][0]["id"])
        self.assertEqual(self.action("docket", items=["RERA certificate"], idempotency_key=key).status_code, 409)
        with self.fixture.factory() as session:
            session.get(enquiries.CatalogEnquiry, self.request.id).visitors = 7; session.commit()
        self.assertEqual(self.action("cab", cab_type="SUV").status_code, 400)
        self.send_mock.assert_not_called()

    def test_cancellation_after_request_closure_can_notify_the_consented_buyer(self):
        self.grant()
        cab = self.action("cab").json()["jobs"][0]["id"]
        delivery.process_one(self.fixture.factory, cab)
        with self.fixture.factory() as session:
            enquiries.close(session, session.get(enquiries.CatalogEnquiry, self.request.id), "Visit cancelled")
        cancel = self.jobs("cancel_cab")[0]
        delivery.process_one(self.fixture.factory, cancel.id)
        with self.fixture.factory() as session:
            care.cancel_stale(session, session.get(enquiries.CatalogEnquiry, self.request.id)); session.commit()
        confirmations = [j for j in self.jobs("confirmation") if j.state == "queued"]
        self.assertEqual(len(confirmations), 1)
        delivery.process_one(self.fixture.factory, confirmations[0].id)
        self.assertEqual(next(j for j in self.jobs() if j.id == confirmations[0].id).state, "accepted")
        self.assertIn("cab cancellation", self.send_mock.call_args.args[1]["message"]["text"].lower())

    def test_declined_cancellation_never_marks_the_original_booking_cancelled(self):
        self.grant()
        cab = self.action("cab").json()["jobs"][0]["id"]
        delivery.process_one(self.fixture.factory, cab)
        self.grant(cab=False)
        self.send_mock.side_effect = lambda j, d: {"id": "real-provider-reference", "status": "declined"}
        delivery.process_one(self.fixture.factory, self.jobs("cancel_cab")[0].id)
        self.assertEqual(self.jobs("cab")[0].state, "confirmed")
        self.assertIn("Cancellation was not confirmed", self.jobs("cab")[0].last_error)


class ProviderAdapterTests(unittest.TestCase):
    def setUp(self):
        self.config = patch.dict("os.environ", CONFIG); self.config.start()

    def tearDown(self):
        self.config.stop()

    def test_whatsapp_uses_approved_template_and_handles_unknown_timeout(self):
        job = SimpleNamespace(id="job")
        dispatch = {"recipient": "98765 43210", "name": "Buyer", "project": "Project", "summary": "Docket ready", "link": "https://demo.propclue.com/me"}
        with patch.object(providers.httpx, "post", return_value=Mock(status_code=201, json=lambda: {"sid": "SM" + "3" * 32})) as post:
            self.assertEqual(providers.send_whatsapp(job, dispatch)["status"], "accepted")
            data = post.call_args.kwargs["data"]
            self.assertEqual(data["To"], "whatsapp:+919876543210")
            self.assertEqual(data["ContentSid"], CONFIG["PROPCLUE_WHATSAPP_CARE_TEMPLATE_SID"])
            self.assertNotIn("Body", data)
        with patch.object(providers.httpx, "post", side_effect=httpx.ReadTimeout("test")):
            with self.assertRaises(providers.ProviderError) as error:
                providers.send_whatsapp(job, dispatch)
            self.assertTrue(error.exception.unknown)
            self.assertFalse(error.exception.retry)

    def test_partner_contract_has_stable_idempotency_and_reports_only_actual_fields(self):
        job = SimpleNamespace(id="job-id", action="cab", partner_key=care.partner("cab")["key"])
        result = {"id": "booking-1", "status": "confirmed", "driver_name": "Provider supplied driver", "secret": "do-not-expose"}
        with patch.object(providers.httpx, "post", return_value=Mock(status_code=200, json=lambda: result)) as post:
            first = providers.partner_request(job, {"pickup_at": "2030-01-03T03:45:00+00:00"})
            providers.partner_request(job, {"pickup_at": "2030-01-03T03:45:00+00:00"})
            self.assertEqual(post.call_args.args[0], "https://cab.test/api/bookings")
            self.assertEqual(post.call_args.kwargs["headers"]["Idempotency-Key"], "propclue-care-job-id")
            self.assertNotIn("secret", first)
            self.assertEqual(first["driver_name"], "Provider supplied driver")

    def test_accepted_email_is_not_labelled_delivered_until_provider_confirms(self):
        job = SimpleNamespace(channel="email", provider_id="email-id")
        with patch.object(providers.httpx, "get", return_value=Mock(status_code=200, json=lambda: {"last_event": "sent"})):
            self.assertEqual(providers.poll(job)["status"], "accepted")
        with patch.object(providers.httpx, "get", return_value=Mock(status_code=200, json=lambda: {"last_event": "delivered"})):
            self.assertEqual(providers.poll(job)["status"], "delivered")
