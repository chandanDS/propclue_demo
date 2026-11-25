import unittest

from compare_ui import compare_rows, source_label


def area(name, overall=None, price=None, aqi=None, flood=None, grade=None, listings=0):
    return {"name": name, "listing_count": listings, "locality": {"composite_score": None},
            "doc": {"composite_scores": {"overall": overall},
                    "real_estate": {"avg_sale_psf_apartment": price},
                    "social_signals": {"air_quality_index_avg": aqi},
                    "infrastructure": {"flood_risk": flood},
                    "gap_analysis": {"overall_investment_grade": grade},
                    "meta": {"data_sources": ["ai_generated"], "last_updated": "2026-Q2"}}}


def row(sections, label):
    for _, rows in sections:
        for item in rows:
            if item["label"] == label:
                return [cell["mark"] for cell in item["cells"]], [cell["text"] for cell in item["cells"]]
    return None


class CompareTests(unittest.TestCase):
    def test_higher_score_is_best(self):
        marks, _ = row(compare_rows([area("A", overall=8.0), area("B", overall=9.0), area("C", overall=7.0)]), "Overall")
        self.assertEqual(marks, [None, "best", "worst"])

    def test_lower_price_and_cleaner_air_are_best(self):
        sections = compare_rows([area("A", price=9000, aqi=120), area("B", price=12000, aqi=80)])
        self.assertEqual(row(sections, "Apartment price per sq ft")[0], ["best", "worst"])
        self.assertEqual(row(sections, "Air quality index")[0], ["worst", "best"])

    def test_text_levels_and_grades_rank_correctly(self):
        sections = compare_rows([area("A", flood="Low", grade="A"), area("B", flood="High", grade="A+")])
        self.assertEqual(row(sections, "Flood risk")[0], ["best", "worst"])
        self.assertEqual(row(sections, "Investment grade")[0], ["worst", "best"])

    def test_ties_and_missing_values_are_not_coloured(self):
        sections = compare_rows([area("A", overall=8.0), area("B", overall=8.0), area("C")])
        marks, texts = row(sections, "Overall")
        self.assertEqual(marks, [None, None, None])
        self.assertEqual(texts[2], "Not available")

    def test_rows_with_no_data_are_dropped(self):
        self.assertIsNone(row(compare_rows([area("A"), area("B")]), "Rental yield"))

    def test_ai_generated_source_is_labelled(self):
        self.assertEqual(source_label(area("A")["doc"]), "AI-generated estimate · 2026-Q2")


if __name__ == "__main__":
    unittest.main()
