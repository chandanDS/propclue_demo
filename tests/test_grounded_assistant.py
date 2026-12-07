"""Grounded QA: no model-generated values are ever rendered. Groq is mocked here."""
import json
import unittest
from unittest.mock import Mock, patch

import httpx
from fastapi.testclient import TestClient

from api import assistant_routes, grounded_assistant as qa, geo
from api.main import app
from tests import test_listing_review
from tests.test_listing_review import HEADERS


def response(content, status=200, finish="stop"):
    return Mock(status_code=status, json=lambda: {"choices": [{"finish_reason": finish, "message": {"content": json.dumps(content)}}]})


def row():
    return {"id": "test-area", "name": "Test Area", "kind": "locality", "point": [12.9, 77.6],
        "href": "/map?at=locality%3Atest-area", "search": "Bengaluru", "price": 6200,
        "facts": [{"key": "price_psf", "field": "Apartment price per sq ft (INR)", "value": 6200,
                   "source": "PropClue / recorded-source", "method": "generated"},
                  {"key": "school", "field": "School count", "value": None,
                   "source": "PropClue / source", "method": "not available"}]}


class GroundedAssistantTests(unittest.TestCase):
    def setUp(self):
        assistant_routes._limits.clear()
        self.client = TestClient(app)
        self.settings = patch.object(qa, "settings", return_value=("test-secret", "openai/gpt-oss-20b"))
        self.settings.start()
        self.context = patch.object(qa, "records", return_value=([row()], []))
        self.context_mock = self.context.start()
        self.transport = patch.object(qa.httpx, "post", return_value=response({"available": True, "fact_ids": ["F0"], "missing": False}))
        self.post = self.transport.start()

    def tearDown(self):
        self.transport.stop(); self.context.stop(); self.settings.stop()
        assistant_routes._limits.clear()
        self.client.close()

    def ask(self, path="/api/ask", **body):
        return self.client.post(path, json={"question": "What does a square foot cost in Test Area?", **body}, headers=HEADERS)

    def test_both_boxes_call_groq_and_render_exact_values_and_sources(self):
        for path in ("/api/ask", "/api/assistant/ask"):
            result = self.ask(path)
            self.assertEqual(result.status_code, 200, result.text)
            reply = result.json()
            self.assertIn("6200", reply["text"])
            self.assertIn("recorded-source (generated)", reply["text"])
            self.assertEqual(reply["sources"][0]["href"], row()["href"])
            self.assertEqual(reply["ranked"][0]["id"], "test-area")
            self.assertIn("Indian rupees", reply["speech"])
        payload = self.post.call_args.kwargs["json"]
        self.assertNotIn("test-secret", json.dumps(payload))
        self.assertTrue(payload["response_format"]["json_schema"]["strict"])
        self.assertEqual(payload["response_format"]["json_schema"]["schema"]["properties"]["fact_ids"]["items"]["enum"], ["F0", "F1"])

    def test_missing_and_partial_evidence_says_not_available(self):
        self.post.return_value = response({"available": False, "fact_ids": [], "missing": True})
        reply = self.ask(question="How safe is it? Give the crime rate.").json()
        self.assertEqual(reply["text"], "Not available in the supplied PropClue data.")
        self.assertEqual(reply["sources"], [])
        self.post.return_value = response({"available": True, "fact_ids": ["F0"], "missing": True})
        reply = self.ask().json()
        self.assertIn("Other requested details: Not available", reply["text"])

    def test_fabricated_ids_prose_numbers_and_extra_fields_fail_closed(self):
        for choice in ({"available": True, "fact_ids": ["F999"], "missing": False},
                       {"available": True, "fact_ids": ["F0"], "missing": False, "answer": "A made-up price is 9999999"},
                       {"available": True, "fact_ids": [9999999], "missing": False},
                       {"available": "yes", "fact_ids": ["F0"], "missing": False}):
            self.post.return_value = response(choice)
            result = self.ask()
            self.assertEqual(result.status_code, 502)
            self.assertNotIn("9999999", result.text)
        self.post.return_value = response({"available": True, "fact_ids": ["F0"], "missing": False}, finish="length")
        self.assertEqual(self.ask().status_code, 502)

    def test_empty_data_never_calls_groq_or_old_rules(self):
        self.context_mock.return_value = ([], ["Project data is unavailable right now."])
        result = self.ask().json()
        self.assertEqual(result["status"], "not_available")
        self.assertIn("unavailable right now", result["note"])
        self.post.assert_not_called()

    def test_provider_errors_are_actionable_and_never_echo_provider_body(self):
        for code, expected in ((401, 503), (403, 503), (429, 429), (500, 503)):
            self.post.return_value = response({"secret": "private-provider-body"}, status=code)
            result = self.ask()
            self.assertEqual(result.status_code, expected)
            self.assertNotIn("private-provider-body", result.text)
            self.assertNotIn("test-secret", result.text)
        self.post.side_effect = httpx.ConnectError("secret-in-low-level-error")
        self.assertEqual(self.ask().status_code, 503)

    def test_input_validation_csrf_and_rate_limit(self):
        self.assertEqual(self.ask(question=" ").status_code, 422)
        self.assertEqual(self.ask(question="x" * 1201).status_code, 422)
        self.assertEqual(self.ask(bbox=[0, 0, 2]).status_code, 422)
        self.assertEqual(self.ask(bbox=[180, 0, -180, 0]).status_code, 422)
        self.assertEqual(self.ask(workplace={"lat": 200, "lon": 1}).status_code, 422)
        self.assertEqual(self.client.post("/api/ask", json={"question": "test"}).status_code, 403)
        for _ in range(12):
            self.assertEqual(self.ask().status_code, 200)
        self.assertEqual(self.ask().status_code, 429)

    def test_context_budget_is_bounded(self):
        records = [{**row(), "id": str(i), "facts": row()["facts"] * 100} for i in range(100)]
        found = qa.retrieve("question", records)
        self.assertLessEqual(len(found), qa.MAX_FACTS)
        self.assertLessEqual(sum(len(json.dumps(f, ensure_ascii=False).encode()) for f in found), qa.MAX_CONTEXT_BYTES)

    def test_null_evidence_is_not_available_and_duplicates_do_not_invent_facts(self):
        self.post.return_value = response({"available": True, "fact_ids": ["F1", "F1"], "missing": True})
        reply = self.ask(question="How many schools are there?").json()
        self.assertEqual(reply["status"], "not_available")
        self.assertEqual(reply["text"].count("School count:"), 1)
        self.assertIn("School count: Not available", reply["text"])


class PublicContextTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_listing_review.ListingReviewTests()
        self.fixture.setUp()
        self.builder, self.staff, self.buyer, self.other = self.fixture.clients
        self.patch = patch.object(geo, "localities", return_value={"features": []})
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.fixture.tearDown()

    def test_only_approved_builder_data_and_price_controls_reach_model_context(self):
        item = self.fixture.create()
        rows, _ = qa.records("Review Towers", listing_id=-item["id"])
        self.assertEqual(rows, [])
        self.fixture.decision(item["review"]["revision_id"])
        rows, _ = qa.records("Review Towers", listing_id=-item["id"])
        self.assertEqual(rows[0]["name"], "Review Towers")
        self.assertTrue(any(f["key"] == "price_min" and f["value"] == 8000000 for f in rows[0]["facts"]))
        changed = {**item["data"], "name": "Private draft title", "show_price": False}
        self.builder.put(f"/api/builder/listings/{item['id']}", json={"data": changed, "status": "Draft"}, headers=HEADERS)
        rows, _ = qa.records("Review Towers", listing_id=-item["id"])
        payload = json.dumps(qa.retrieve("Review Towers", rows))
        self.assertNotIn("Private draft title", payload)
        self.assertNotIn("8000000", payload)
        self.assertNotIn("builder@review.test", payload)
        self.assertNotIn("listing-documents", payload)
        self.builder.patch(f"/api/builder/listings/{item['id']}/live", json={"live": False}, headers=HEADERS)
        rows, _ = qa.records("Review Towers", listing_id=-item["id"])
        self.assertEqual(rows, [])

    def test_locality_provenance_scope_and_straight_line_distance(self):
        feature = {"properties": {"id": "test-area", "name": "Test Area", "city": "Bangalore"},
                   "geometry": {"coordinates": [77.6, 12.9]}}
        self.patch.stop()
        self.patch = patch.object(geo, "localities", return_value={"features": [feature]})
        self.patch.start()
        current = {"test-area": {"price_psf": {"value": 6200, "source": "generated-v1", "method": "generated"}}}
        with patch.object(geo, "_current", return_value=current):
            rows, _ = qa.records("Test Area", city="Bengaluru", workplace={"lat": 12.91, "lon": 77.61})
            area = next(r for r in rows if r["id"] == "test-area")
            self.assertEqual(area["facts"][0]["value"], 6200)
            self.assertIn("generated-v1", area["facts"][0]["source"])
            self.assertEqual(area["facts"][1]["value"], None)
            self.assertIn("not commute time", area["facts"][-1]["field"])
            rows, _ = qa.records("Test Area", bbox=[0, 0, 1, 1])
            self.assertFalse(any(r["id"] == "test-area" for r in rows))
            rows, _ = qa.records("Test Area", city="Bengaluru", bbox=[0, 0, 1, 1])
            self.assertTrue(any(r["id"] == "test-area" for r in rows))

    def test_locality_facts_are_scoped_before_pipeline_query(self):
        features = [{"properties": {"id": name, "name": name, "city": city},
                     "geometry": {"coordinates": [77.6, 12.9]}} for name, city in (("local", "Bangalore"), ("other", "Mumbai"))]
        with patch.object(geo, "localities", return_value={"features": features}), patch.object(geo, "_current", return_value={}) as current:
            selected, _ = qa.locality_context("Bengaluru", None, None, [])
            self.assertEqual([f["properties"]["id"] for f in selected], ["local"])
            current.assert_called_once_with("locality", ["local"])


class OfflineAssistantTests(unittest.TestCase):
    def test_snapshot_context_never_connects_to_optional_pipeline(self):
        from api import buyer_data
        from pipelines import db
        with patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "1", "PROPCLUE_SOURCE_SNAPSHOT": "seed/propclue_catalogue.sql.gz", "PROPCLUE_DATA_DATABASE_URL": ""}), \
                patch.object(db, "engine", side_effect=AssertionError("Offline context must not connect to Postgres")):
            self.assertEqual(buyer_data._pipeline(), ({}, {}))
            features, facts = qa.locality_context("Bengaluru", None, None, [])
            whitefield = facts["bangalore-whitefield"]["price_psf"]
            self.assertEqual(whitefield["value"], 13000)
            self.assertEqual(whitefield["method"], "generated")
            self.assertIn("snapshot", whitefield["source"])
            self.assertTrue(features)

    def test_pipeline_connection_wait_is_bounded(self):
        from pipelines import db
        with patch.object(db, "create_engine") as create:
            db._engine.__wrapped__("postgresql+psycopg://user:password@localhost:5433/test")
            self.assertEqual(create.call_args.kwargs["connect_args"]["connect_timeout"], 3)
            self.assertEqual(create.call_args.kwargs["pool_timeout"], 3)
