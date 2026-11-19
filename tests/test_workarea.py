import unittest

from shapely.geometry import box
from shapely.ops import unary_union

import workarea as wa


class BoundaryFileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = wa.load_boundaries()

    def test_every_state_and_district_is_present(self):
        self.assertEqual(len(self.b.states), 36)
        self.assertEqual(len(self.b.districts), 641)
        self.assertTrue(all(d["state_id"] in self.b.states for d in self.b.districts.values()))

    def test_census_2011_districts_land_in_telangana(self):
        telangana = [d["name"] for d in self.b.districts.values() if d["state_id"] == "state-telangana"]
        self.assertIn("Hyderabad", telangana)

    def test_places_a_bengaluru_point_in_bangalore_district(self):
        placed = wa.place_areas(self.b, [{"slug": "hsr", "latitude": 12.9116, "longitude": 77.6474},
                                          {"slug": "dubai", "latitude": 25.2048, "longitude": 55.2708}])
        self.assertEqual(self.b.districts[placed["hsr"]]["name"], "Bangalore")
        self.assertNotIn("dubai", placed)


class AreaCellTests(unittest.TestCase):
    def test_cells_cover_the_district_without_gaps_or_overlaps(self):
        district = box(0, 0, 10, 10)
        areas = [{"slug": f"a{i}", "latitude": lat, "longitude": lon}
                 for i, (lon, lat) in enumerate([(2, 2), (8, 2), (5, 8), (5, 5), (1, 9)])]
        cells = wa.area_cells(district, areas)
        self.assertEqual(set(cells), {a["slug"] for a in areas})
        union = unary_union(list(cells.values()))
        self.assertAlmostEqual(union.area, district.area, places=6)
        self.assertAlmostEqual(sum(c.area for c in cells.values()), district.area, places=6)
        for area in areas:
            self.assertTrue(cells[area["slug"]].buffer(1e-9).contains(
                box(area["longitude"], area["latitude"], area["longitude"], area["latitude"])))

    def test_two_areas_on_one_point_both_get_a_cell(self):
        cells = wa.area_cells(box(0, 0, 4, 4), [{"slug": "x", "latitude": 2, "longitude": 2},
                                                {"slug": "y", "latitude": 2, "longitude": 2}])
        self.assertEqual(set(cells), {"x", "y"})

    def test_single_area_gets_the_whole_district(self):
        district = box(0, 0, 3, 3)
        self.assertEqual(wa.area_cells(district, [{"slug": "only", "latitude": 1, "longitude": 1}])["only"], district)


class TemplateTests(unittest.TestCase):
    def test_averages_skip_missing_values(self):
        stats = wa.aggregate([{"overall": 8, "price_psf": 10000, "projects": 2},
                              {"overall": None, "price_psf": "12000", "projects": 1},
                              {"overall": "6", "price_psf": None}])
        self.assertEqual((stats["areas"], stats["areas_with_data"], stats["projects"]), (3, 2, 3))
        self.assertAlmostEqual(stats["overall"], 7.0)
        self.assertAlmostEqual(stats["price_psf"], 11000.0)

    def test_region_template_marks_gaps_as_not_available(self):
        sections = wa.region_template(wa.aggregate([]), "district")
        rows = dict(row for _, items in sections for row in items)
        self.assertIsNone(rows["Overall score"])
        self.assertIsNone(rows["Population"])
        self.assertIsNone(rows["PropClue areas covered"])

    def test_templates_change_with_level(self):
        area_titles = {t for _, rows in wa.area_template({"overall": 8}) for t, _ in rows}
        project_titles = {t for _, rows in wa.project_template({"builder": "Sobha"}) for t, _ in rows}
        self.assertIn("Lifestyle", area_titles)
        self.assertNotIn("Survey number", area_titles)
        self.assertIn("Survey number", project_titles)
        self.assertIn("Owner on RTC", project_titles)


if __name__ == "__main__":
    unittest.main()
