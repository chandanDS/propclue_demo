"""Offline catalogue reads must be explicit, read-only and disabled in production mode."""
import os
import unittest
from unittest.mock import patch

import app_config
from catalogue_snapshot import TABLES, _value, configured


class CatalogueSnapshotTests(unittest.TestCase):
    def setUp(self):
        mode = patch.dict(os.environ, {"PROPCLUE_DEMO_MODE": "1", "PROPCLUE_SOURCE_SNAPSHOT": "seed/propclue_catalogue.sql.gz"})
        mode.start(); self.addCleanup(mode.stop)

    def test_snapshot_contains_catalogue_only_and_decodes_project_data(self):
        snapshot = configured()
        self.assertEqual(set(snapshot.tables), TABLES)
        self.assertNotIn("users", snapshot.tables)
        areas, listings = snapshot.catalogue()
        self.assertEqual(len(areas), 1782)
        self.assertEqual(len(listings), 56)
        self.assertTrue(areas["latitude"].notna().any())
        self.assertIsInstance(listings.iloc[0]["demo_fields"], list)
        self.assertIsInstance(listings.iloc[0]["demo_details"], dict)
        self.assertTrue(snapshot.photos())
        self.assertTrue(snapshot.dna("bangalore-whitefield"))
        self.assertIn("bangalore-whitefield", snapshot.highlights(["bangalore-whitefield"]))

    def test_production_setting_disables_snapshot_even_when_local_file_enables_it(self):
        with patch.dict(os.environ, {"PROPCLUE_DEMO_MODE": "0"}), patch.object(app_config, "dotenv_values", return_value={"PROPCLUE_DEMO_MODE": "1"}):
            self.assertFalse(app_config.demo_mode())
            self.assertIsNone(configured())

    def test_copy_escapes_preserve_unicode_and_nulls(self):
        self.assertEqual(_value(r"Bengaluru\t₹80 L\nTower\\A"), "Bengaluru\t₹80 L\nTower\\A")
        self.assertIsNone(_value(r"\N"))

    def test_source_reads_snapshot_without_connecting_to_postgres(self):
        import source_data
        source_data.clear_source_cache()
        source_data.load_listing_photos.clear()
        source_data.load_cover_images.clear()
        source_data.load_area_highlights.clear()
        self.addCleanup(source_data.clear_source_cache)
        with patch.object(source_data, "_pg_engine", side_effect=AssertionError("Unexpected PostgreSQL connection")):
            areas, listings = source_data.load_catalog()
            self.assertIn("locality_match_slug", listings)
            self.assertEqual(len(source_data.load_listing_photos()), 56)
            self.assertTrue(source_data.load_cover_images())
            self.assertTrue(source_data.load_area_dna("bangalore-whitefield"))
            self.assertTrue(source_data.load_area_highlights(("bangalore-whitefield",)))
            self.assertFalse(source_data.load_builder_directory("bangalore").empty)

    def test_process_settings_override_local_development_file(self):
        with patch.object(app_config, "dotenv_values", return_value={"TEST_SETTING": "local"}):
            with patch.dict(os.environ, {"TEST_SETTING": "process"}):
                self.assertEqual(app_config.local_setting("TEST_SETTING"), "process")
            self.assertEqual(app_config.local_setting("TEST_SETTING"), "local")
