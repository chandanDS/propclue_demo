"""Checks for the map API (api/main.py) against the local pipeline database.

    .venv/bin/python -m unittest tests.test_api

Skipped when the pipeline database is not reachable or empty, so the rest of the suite still runs.
"""
from __future__ import annotations

import os
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import text

from api import geo
from api.main import app
from pipelines import db


# The pipeline tests point PROPCLUE_DATA_DATABASE_URL at a throwaway database for the whole
# run. These tests read the real local data, so they pin their own URL while they run.
DATA_URL = os.environ.get("PROPCLUE_API_TEST_DATA_URL") or db.DEFAULT_URL


def _have_data() -> bool:
    try:
        with db.engine(DATA_URL).connect() as conn:
            return bool(conn.execute(text("SELECT count(*) FROM core.entities WHERE entity_type = 'place'")).scalar())
    except Exception:
        return False


@unittest.skipUnless(_have_data(), "pipeline database not available")
class MapApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._previous = os.environ.get("PROPCLUE_DATA_DATABASE_URL")
        os.environ["PROPCLUE_DATA_DATABASE_URL"] = DATA_URL
        geo.clear_caches()
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        if cls._previous is None:
            os.environ.pop("PROPCLUE_DATA_DATABASE_URL", None)
        else:
            os.environ["PROPCLUE_DATA_DATABASE_URL"] = cls._previous
        geo.clear_caches()

    def test_health(self):
        self.assertEqual(self.client.get("/api/health").json(), {"ok": True})

    def test_states_are_geojson_with_ids(self):
        body = self.client.get("/api/places?level=state").json()
        self.assertEqual(body["type"], "FeatureCollection")
        self.assertGreater(len(body["features"]), 20)
        feature = body["features"][0]
        self.assertEqual(feature["id"], feature["properties"]["id"])
        self.assertIn(feature["geometry"]["type"], ("Polygon", "MultiPolygon"))

    def test_unknown_level_is_refused(self):
        self.assertEqual(self.client.get("/api/places?level=planet").status_code, 422)

    def test_place_has_chain_bbox_and_every_field(self):
        body = self.client.get("/api/places/state-karnataka").json()
        self.assertEqual([c["id"] for c in body["chain"]], ["india", "state-karnataka"])
        self.assertEqual(len(body["bbox"]), 4)
        keys = [f["key"] for f in body["fields"]]
        self.assertIn("population", keys)  # shown as Not available even with no value

    def test_missing_place_says_so(self):
        response = self.client.get("/api/places/state-atlantis")
        self.assertEqual(response.status_code, 404)
        self.assertIn("couldn't find", response.json()["error"])

    def test_locality_values_keep_their_method(self):
        features = self.client.get("/api/localities").json()["features"]
        self.assertTrue(features)
        locality = self.client.get(f"/api/localities/{features[0]['id']}").json()
        for field in locality["fields"]:
            if field["value"] is not None:
                self.assertIsNotNone(field["method"], field["key"])

    def test_project_detail(self):
        features = self.client.get("/api/projects").json()["features"]
        self.assertTrue(features)
        body = self.client.get(f"/api/projects/{features[0]['id']}").json()
        self.assertEqual(body["id"], features[0]["id"])
        self.assertIn("price_min", [f["key"] for f in body["fields"]])

    def test_search_ranks_prefix_matches_first(self):
        hits = self.client.get("/api/search?q=karna").json()
        self.assertTrue(hits)
        self.assertEqual(hits[0]["name"], "Karnataka")
        self.assertEqual(self.client.get("/api/search?q=k").json(), [])

    def test_pois_need_a_small_area(self):
        self.assertEqual(self.client.get("/api/pois?bbox=70,10,80,20").status_code, 400)
        self.assertEqual(self.client.get("/api/pois?bbox=nope").status_code, 400)
        ok = self.client.get("/api/pois?bbox=77.6,12.9,77.7,13.0&categories=school")
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(all(f["properties"]["category"] == "school" for f in ok.json()["features"]))

    def test_area_amenities_sit_inside_the_area(self):
        from shapely.geometry import Point, shape
        with db.engine(DATA_URL).connect() as conn:
            ward = conn.execute(text("SELECT entity_id, geometry FROM core.entities WHERE entity_type = 'place' "
                                     "AND attrs->>'level' = 'ward' AND geometry IS NOT NULL LIMIT 1")).first()
        if ward is None:
            self.skipTest("no ward boundaries loaded")
        found = self.client.get(f"/api/area-amenities?kind=place&id={ward.entity_id}&categories=school,hospital,park,metro")
        self.assertEqual(found.status_code, 200)
        body = found.json()
        self.assertEqual(body["reach"], "boundary")
        outline = shape(ward.geometry)
        for f in body["features"]:
            self.assertTrue(outline.contains(Point(f["geometry"]["coordinates"])))
            self.assertIn(f["properties"]["category"], {"school", "hospital", "park", "metro"})
        self.assertEqual(sum(body["counts"].values()), len(body["features"]))

    def test_unknown_area_and_address_answer_in_plain_words(self):
        missing = self.client.get("/api/area-amenities?kind=locality&id=nowhere")
        self.assertEqual(missing.status_code, 404)
        self.assertIn("couldn't find", missing.json()["error"])
        self.assertIn("nothing at this address", self.client.get("/api/nope").json()["error"])


if __name__ == "__main__":
    unittest.main()
