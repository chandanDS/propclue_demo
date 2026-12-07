"""Isolated T100 capture, cohort suppression and public API tests."""
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
import pandas as pd
from sqlalchemy import select, func
from database import BuyerAreaActivity, ConsentRecord, User
import demand_measurement as dm
from tests import test_listing_review as review_fixture
from api import builder_sales, buyer

HEADERS = {"X-PropClue": "1"}
TODAY = date(2026, 11, 28)
YESTERDAY = datetime(2026, 11, 27, tzinfo=timezone.utc)


class DemandTests(unittest.TestCase):
    setUp = review_fixture.ListingReviewTests.setUp
    tearDown = review_fixture.ListingReviewTests.tearDown

    def cohort(self, session, count=10, area="bangalore-hebbal", kind="searches"):
        users = []
        for i in range(count):
            user = User(role="buyer", name="Private buyer", email=f"{area}-{kind}-{i}@demand.example")
            session.add(user); session.flush()
            session.add(ConsentRecord(user_id=user.id, purpose="analytics", granted=True))
            session.flush()
            dm.record(session, user, "bangalore", area, kind, now=YESTERDAY)
            users.append(user)
        session.commit()
        return users

    def test_repeated_actions_are_one_buyer_and_small_area_is_absent(self):
        with self.factory() as session:
            user = self.cohort(session, 1)[0]
            for _ in range(30):
                dm.record(session, user, "bangalore", "bangalore-hebbal", "searches", now=YESTERDAY)
            session.commit()
            self.assertEqual(session.scalar(select(func.count()).select_from(BuyerAreaActivity)), 1)
            result = dm.aggregate(session, "bangalore", ["bangalore-hebbal"], today=TODAY)
            self.assertEqual(result["figures"], {})
            self.assertTrue(all(v is None for v in result["totals"].values()))

    def test_each_signal_suppressed_and_totals_deduplicate_across_areas(self):
        with self.factory() as session:
            users = self.cohort(session, 10)
            for user in users:
                dm.record(session, user, "bangalore", "second", "searches", now=YESTERDAY)
            dm.record(session, users[0], "bangalore", "bangalore-hebbal", "visits", now=YESTERDAY)
            self.cohort(session, 9, "hidden")
            session.commit()
            result = dm.aggregate(session, "bangalore", ["bangalore-hebbal", "second", "hidden"], today=TODAY)
            self.assertEqual(set(result["figures"]), {"bangalore-hebbal", "second"})
            self.assertIsNone(result["figures"]["bangalore-hebbal"]["visits"])
            self.assertEqual(result["totals"]["interest"]["label"], "10–19")
            self.assertNotIn("user_id", str(result))
            self.assertNotIn("Private buyer", str(result))

    def test_latest_consent_opt_out_removes_contributor(self):
        with self.factory() as session:
            users = self.cohort(session, 10)
            session.add(ConsentRecord(user_id=users[0].id, purpose="analytics", granted=False,
                recorded_at=datetime.utcnow() + timedelta(seconds=1)))
            session.commit()
            self.assertEqual(dm.aggregate(session, "bangalore", ["bangalore-hebbal"], today=TODAY)["figures"], {})

    def test_window_excludes_today_old_and_other_city(self):
        with self.factory() as session:
            users = self.cohort(session, 10)
            for user in users:
                for stamp in [datetime(2026, 11, 28, tzinfo=timezone.utc), datetime(2026, 10, 28, tzinfo=timezone.utc)]:
                    dm.record(session, user, "bangalore", "excluded", "visits", now=stamp)
                dm.record(session, user, "delhi", "elsewhere", "saves", now=YESTERDAY)
            session.commit()
            result = dm.aggregate(session, "bangalore", ["bangalore-hebbal", "excluded", "elsewhere"], today=TODAY)
            self.assertEqual(set(result["figures"]), {"bangalore-hebbal"})

    def test_demo_admin_and_unconsented_actions_are_never_measured(self):
        with self.factory() as session:
            user = session.get(User, 3)
            dm.record(session, user, "bangalore", "a", "saves", now=YESTERDAY)
            session.add(ConsentRecord(user_id=user.id, purpose="analytics", granted=True)); session.flush()
            with patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "1"}):
                dm.record(session, user, "bangalore", "a", "saves", now=YESTERDAY)
            user.email = "demo.buyer@propclue.test"
            dm.record(session, user, "bangalore", "a", "saves", now=YESTERDAY)
            dm.record(session, session.get(User, 2), "bangalore", "a", "saves", now=YESTERDAY)
            session.commit()
            self.assertEqual(session.scalar(select(func.count()).select_from(BuyerAreaActivity)), 0)

    def test_server_floor_and_invalid_configuration(self):
        with patch.dict("os.environ", {"PROPCLUE_DEMAND_MIN_BUYERS": "1"}):
            self.assertEqual(dm.minimum(), 5)
        with patch.dict("os.environ", {"PROPCLUE_DEMAND_MIN_BUYERS": "oops"}):
            self.assertEqual(dm.minimum(), 10)

    def test_exact_and_explicit_area_intent_not_broad_impressions(self):
        data = {"areas": {"a": {"name": "Hebbal", "city_slug": "bangalore"}}, "items": [
            {"name": "Real Project", "city_slug": "bangalore", "area_slug": "a", "locality_slug": "hebbal", "area_note": None}]}
        self.assertEqual(dm.search_areas(data, "bangalore", [], "Real Project"), {("bangalore", "a")})
        self.assertEqual(dm.search_areas(data, "bangalore", ["hebbal"], ""), {("bangalore", "a")})
        self.assertEqual(dm.search_areas(data, "bangalore", [], "home"), set())
        data["items"][0]["area_note"] = "Approximate match"
        self.assertEqual(dm.search_areas(data, "bangalore", [], "Real Project"), set())

    def test_search_and_save_api_capture_consented_buyer(self):
        data = {"areas": {"a": {"name": "Hebbal", "city_slug": "bangalore"}}, "items": []}
        item = {"name": "Project", "city_slug": "bangalore", "area_slug": "a", "area_note": None}
        with self.factory() as session:
            session.add(ConsentRecord(user_id=3, purpose="analytics", granted=True)); session.commit()
        with patch.object(buyer, "_catalogue", return_value=data), patch.object(buyer, "_listing", return_value=item):
            for _ in range(2):
                response = self.buyer.post("/api/me/demand/search", json={"city": "bangalore", "areas": ["a"]}, headers=HEADERS)
                self.assertEqual(response.status_code, 200, response.text)
            response = self.buyer.put("/api/me/favourites/55", headers=HEADERS)
            self.assertEqual(response.status_code, 200, response.text)
            response = self.buyer.put("/api/me/saved-areas/a", headers=HEADERS)
            self.assertEqual(response.status_code, 200, response.text)
        with self.factory() as session:
            rows = session.scalars(select(BuyerAreaActivity)).all()
            self.assertEqual({r.kind for r in rows}, {"searches", "saves"})
            self.assertEqual(len(rows), 2)

    def test_successful_requests_capture_signals_but_validation_failure_does_not(self):
        import enquiries
        item = {"name": "Project", "builder": "Review Builder", "locality": "Hebbal", "city_slug": "bangalore",
            "area_slug": "bangalore-hebbal", "area_note": None, "take_visits": True, "take_enquiries": True}
        with self.factory() as session:
            session.add(ConsentRecord(user_id=3, purpose="analytics", granted=True)); session.commit()
        with patch.object(buyer, "_listing", return_value=item), patch.object(buyer, "catalog", side_effect=AssertionError("Demo catalogue routing must stay disabled")):
            for kind in ("enquiry", "visit"):
                payload = {"kind": kind, "name": "Buyer", "phone": "9876543210", "email": "buyer@demand.example",
                    "message": "Please share the floor plans", "consent": True,
                    "visit_date": (date.today() + timedelta(days=3)).isoformat(), "visit_slot": enquiries.SLOTS[0]}
                response = self.buyer.post("/api/listings/55/requests", json=payload, headers=HEADERS)
                self.assertEqual(response.status_code, 200, response.text)
            payload["consent"] = False
            response = self.buyer.post("/api/listings/55/requests", json=payload, headers=HEADERS)
            self.assertEqual(response.status_code, 400, response.text)
        with self.factory() as session:
            rows = session.scalars(select(BuyerAreaActivity)).all()
            self.assertEqual({r.kind for r in rows}, {"enquiries", "visits"})
            self.assertEqual(len(rows), 2)

    def test_public_api_exposes_bands_without_buyer_data(self):
        localities = pd.DataFrame([{"slug": "bangalore-hebbal", "name": "Hebbal", "city_slug": "bangalore",
            "city": "Bengaluru", "latitude": 13.0, "longitude": 77.6}])
        with self.factory() as session:
            self.cohort(session, 10)
            for row in session.scalars(select(BuyerAreaActivity)):
                row.day = datetime.now(timezone.utc).date() - timedelta(days=1)
            session.commit()
        with patch.object(builder_sales, "catalog", return_value=(localities, pd.DataFrame(columns=["city_slug"]), True)):
            response = self.builder.get("/api/builder/demand?age=any&budget=any&minimum_buyers=1")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["areas"][0]["counts"]["interest"]["label"], "10–19")
        self.assertEqual(body["minimum_buyers"], 10)
        for private in ("user_id", "@demand.example", "Private buyer", "mix", "budget_value"):
            self.assertNotIn(private, response.text)

    def test_public_api_default_is_measured_and_sample_is_explicit(self):
        localities = pd.DataFrame([{"slug": "bangalore-hebbal", "name": "Hebbal", "city_slug": "bangalore",
            "city": "Bengaluru", "latitude": 13.0, "longitude": 77.6}])
        listings = pd.DataFrame(columns=["city_slug"])
        with patch.object(builder_sales, "catalog", return_value=(localities, listings, True)):
            body = self.builder.get("/api/builder/demand").json()
            self.assertEqual(body["source"], "measured")
            self.assertEqual(body["areas"], [])
            self.assertFalse(body["sample_available"])
            self.assertEqual(self.builder.get("/api/builder/demand?source=sample").status_code, 403)
            self.assertEqual(self.builder.get("/api/builder/demand?source=other").status_code, 400)
            with patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "1"}):
                default = self.builder.get("/api/builder/demand").json()
                self.assertEqual(default["source"], "sample")
                self.assertTrue(default["areas"])
                explicit = self.builder.get("/api/builder/demand?source=measured").json()
                self.assertEqual(explicit["source"], "measured")
                self.assertEqual(explicit["areas"], [])
                sample = self.builder.get("/api/builder/demand?source=sample").json()
                self.assertEqual(sample["source"], "sample")
                self.assertTrue(sample["areas"])
            self.assertEqual(self.buyer.get("/api/builder/demand").status_code, 403)

    def test_autocomplete_selection_resolves_area_on_server_and_deduplicates(self):
        data = {"areas": {"a": {"name": "Hebbal", "city_slug": "bangalore"}}, "items": []}
        item = {"city_slug": "bangalore", "area_slug": "a", "area_note": None}
        with self.factory() as session:
            session.add(ConsentRecord(user_id=3, purpose="analytics", granted=True)); session.commit()
        with patch.object(buyer, "_catalogue", return_value=data), patch.object(buyer, "_listing", return_value=item):
            for body in ({"kind": "locality", "id": "a", "city": "delhi"}, {"kind": "locality", "id": "a"}, {"kind": "project", "id": "listing-55"}):
                result = self.buyer.post("/api/me/demand/selection", headers=HEADERS, json=body)
                self.assertEqual(result.status_code, 200, result.text)
                self.assertTrue(result.json()["recorded"])
            with self.factory() as session:
                rows = session.scalars(select(BuyerAreaActivity)).all()
                self.assertEqual(len(rows), 1)
                self.assertEqual((rows[0].city_slug, rows[0].area_slug, rows[0].kind), ("bangalore", "a", "searches"))
            item["area_note"] = "Approximate match"
            self.assertFalse(self.buyer.post("/api/me/demand/selection", headers=HEADERS, json={"kind": "project", "id": "listing-55"}).json()["recorded"])

    def test_autocomplete_selection_requires_consent_and_never_measures_demo_activity(self):
        data = {"areas": {"a": {"name": "Hebbal", "city_slug": "bangalore"}}, "items": []}
        with patch.object(buyer, "_catalogue", return_value=data):
            body = {"kind": "locality", "id": "a"}
            self.assertFalse(self.buyer.post("/api/me/demand/selection", headers=HEADERS, json=body).json()["recorded"])
            with self.factory() as session:
                session.add(ConsentRecord(user_id=3, purpose="analytics", granted=True)); session.commit()
            with patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "1"}):
                self.assertFalse(self.buyer.post("/api/me/demand/selection", headers=HEADERS, json=body).json()["recorded"])
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(BuyerAreaActivity)), 0)

    def test_synthetic_validation_is_labelled_sample_and_isolated_from_real_demand(self):
        import tempfile
        from pathlib import Path
        import demand_validation as validation
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fixture.db"
            validation.seed(path)
            localities = pd.DataFrame([{"slug": "bangalore-"+slug, "name": name, "city_slug": "bangalore", "city": "Bengaluru", "latitude": 13.0, "longitude": 77.6} for slug, name in validation.AREAS.items()])
            with patch.object(validation, "fixture_path", return_value=path), patch.object(builder_sales, "catalog", return_value=(localities, pd.DataFrame(columns=["city_slug"]), True)):
                self.assertEqual(self.builder.get("/api/builder/demand?source=validation").status_code, 403)
                with patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "1"}):
                    response = self.builder.get("/api/builder/demand?source=validation")
                    self.assertEqual(response.status_code, 200, response.text)
                    result = response.json()
                    self.assertEqual(result["source"], "sample")
                    self.assertTrue(result["validation_fixture"])
                    self.assertEqual(len(result["validation_cases"]), 8)
                    self.assertTrue(all(case["passed"] for case in result["validation_cases"]))
                    self.assertEqual(len(result["areas"]), 3)
                    self.assertEqual(result["totals"]["interest"]["label"], "20–29")
                    self.assertEqual(result["totals"]["visits"]["label"], "10–19")
                    self.assertNotIn("t100.invalid", response.text)
                with self.factory() as session:
                    self.assertEqual(session.scalar(select(func.count()).select_from(BuyerAreaActivity)), 0)
