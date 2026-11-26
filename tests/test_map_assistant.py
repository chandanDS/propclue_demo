import unittest

from map_assistant import answer
from map_pins import distance_km

AREAS = [
    {"slug": "whitefield", "name": "Whitefield", "lat": 12.97, "lon": 77.75, "price_psf": 9000, "lifestyle": 7.5, "connectivity": 8.2, "safety": 7.9},
    {"slug": "hsr", "name": "HSR Layout", "lat": 12.91, "lon": 77.64, "price_psf": 12000, "lifestyle": 8.6, "connectivity": 7.4, "safety": 8.4},
    {"slug": "sarjapur", "name": "Sarjapur", "lat": 12.86, "lon": 77.78, "price_psf": 6500, "lifestyle": 6.9, "connectivity": 6.1, "safety": None},
    {"slug": "hebbal", "name": "Hebbal", "lat": 13.04, "lon": 77.59, "price_psf": None, "lifestyle": 7.0, "connectivity": 8.8, "safety": 7.0},
]
WORK = [{"id": 1, "kind": "work", "label": "Office", "lat": 12.98, "lon": 77.74}]


def ask(q, pins=()):
    return answer(q, [dict(a) for a in AREAS], list(pins), "livability", "Bengaluru")


class MapAssistantTest(unittest.TestCase):
    def test_cheapest_ranks_by_price_ascending_and_skips_missing(self):
        r = ask("cheapest areas here")
        self.assertEqual(r["metric"], "price")
        self.assertEqual(r["ranked"], ["sarjapur", "whitefield", "hsr"])
        self.assertIn("Most affordable", r["text"])
        self.assertIn("6,500 rupees", r["speech"])

    def test_budget_cap(self):
        r = ask("areas under 10,000 per sq ft")
        self.assertEqual(r["ranked"], ["sarjapur", "whitefield"])

    def test_named_area_opens_it(self):
        r = ask("tell me about whitefield")
        self.assertEqual(r["focus"], "whitefield")
        self.assertIn("Whitefield:", r["text"])

    def test_a_question_about_one_area_opens_it_and_leads_with_what_was_asked(self):
        r = ask("How is Whitefield for families?")
        self.assertEqual(r["focus"], "whitefield")
        self.assertEqual(r["ranked"], [])
        self.assertTrue(r["text"].startswith("Whitefield: livability 7.5 / 10"))
        r = ask("is whitefield well connected?")
        self.assertTrue(r["text"].startswith("Whitefield: connectivity 8.2 / 10"))
        r = ask("what do flats cost in hsr layout")
        self.assertTrue(r["text"].startswith("HSR Layout: apartments"))

    def test_a_ranking_that_mentions_an_area_still_ranks(self):
        r = ask("which areas are cheaper than whitefield")
        self.assertEqual(r["focus"], None)
        self.assertTrue(r["ranked"])

    def test_near_work_needs_a_pin(self):
        self.assertIn("haven't dropped a work pin", ask("best connected near my office")["text"])

    def test_near_work_ranks_nearby_areas(self):
        r = ask("best connected areas near my office", WORK)
        self.assertEqual(r["metric"], "connectivity")
        self.assertEqual(r["ranked"][0], "hebbal")
        self.assertIn("km away", r["text"])

    def test_safety(self):
        self.assertEqual(ask("which areas are safest")["ranked"], ["hsr", "whitefield", "hebbal"])

    def test_unknown_question_offers_examples(self):
        r = ask("hello there")
        self.assertEqual(r["ranked"], [])
        self.assertIn("Try", r["text"])

    def test_distance(self):
        self.assertAlmostEqual(distance_km(12.97, 77.75, 12.97, 77.75), 0)
        self.assertAlmostEqual(distance_km(12.0, 77.0, 13.0, 77.0), 111.2, delta=0.5)


if __name__ == "__main__":
    unittest.main()
