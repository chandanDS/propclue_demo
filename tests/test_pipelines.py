"""Pipeline tests. The database tests use a throwaway `propclue_data_test` database and are
skipped when no local Postgres is reachable."""
from __future__ import annotations

import json
import os
import unittest
from datetime import datetime, timedelta, timezone

TEST_URL = os.environ.get("PROPCLUE_DATA_TEST_URL",
                          "postgresql+psycopg://postgres:postgres@localhost:5433/propclue_data_test")
os.environ["PROPCLUE_DATA_DATABASE_URL"] = TEST_URL

from sqlalchemy import text  # noqa: E402

from pipelines import db, marts, ondemand, runner, status  # noqa: E402
from pipelines.runner import Entity, Fact, Mapping, Output, Source  # noqa: E402
from pipelines.schema import TARGET, is_target  # noqa: E402
from pipelines.sources import ALL  # noqa: E402
from pipelines.sources.osm import _wanted, category, station_status  # noqa: E402


class PureTests(unittest.TestCase):
  def test_every_mapping_lands_in_the_target_schema(self):
      for source in ALL + [ondemand.CONTEXT]:
          for mapping in source.maps:
              assert is_target(mapping.target), f"{source.id} maps to {mapping.target}"


  def test_osm_categories(self):
      assert category({"amenity": "school"}) == "school"
      assert category({"station": "subway", "name": "MG Road"}) == "metro_station"
      assert category({"amenity": "bench"}) is None
      assert _wanted({"highway": "primary"}) == "road"
      assert _wanted({"highway": "residential"}) is None
      assert _wanted({"amenity": "restaurant"}) is None  # unnamed restaurants are skipped
      assert _wanted({"amenity": "restaurant", "name": "Meghana Foods"}) == "place"
      assert category({"leisure": "park"}) == "park" and _wanted({"leisure": "park"}) == "place"
      assert _wanted({"leisure": "garden"}) is None  # private gardens are skipped unless named
      assert _wanted({"leisure": "garden", "name": "Lalbagh Botanical Garden"}) == "place"
      assert station_status({"station": "subway", "name": "Nagawara (Proposed)"}) == "planned"
      assert station_status({"station": "subway", "name": "MG Road"}) == "open"


  def test_freshness_states(self):
      now = datetime.now(timezone.utc)
      source = Source("s", "S", "o", "u", "l", "a", "v", 24, "active")
      assert status.freshness(source, None, now)["state"] == "never"
      assert status.freshness(source, now - timedelta(hours=5), now)["state"] == "fresh"
      assert status.freshness(source, now - timedelta(hours=30), now)["state"] == "due"
      assert status.freshness(source, now - timedelta(hours=60), now)["state"] == "stale"
      blocked = Source("b", "B", "o", "u", "l", "a", "v", 24, "blocked")
      assert status.freshness(blocked, None, now)["state"] == "blocked"


  def test_estimated_minutes(self):
      assert ondemand._minutes(0.1) == 1
      assert ondemand._minutes(10) == round(10 * 1.35 / 22 * 60)


def _database_ready() -> str | None:
    try:
        db.ensure_database(TEST_URL)
        db.init(TEST_URL)
    except Exception as error:  # no local Postgres
        return str(error)
    with db.engine(TEST_URL).begin() as conn:
        conn.execute(text("TRUNCATE registry.sources, registry.runs, registry.run_steps, core.entities, obs.facts, "
                          "mart.place_summary, mart.project_card, mart.project_context, jobs.queue CASCADE"))
    return None


def _source(records: list[dict]) -> Source:
    def to_schema(rows, _params):
        out = Output()
        for row in rows:
            out.entities.append(Entity("project", row["id"], row["name"], row.get("lat"), row.get("lon")))
            out.facts.append(Fact("project", row["id"], "name", row["name"], "unverified"))
            out.facts.append(Fact("project", row["id"], "price_min", row["price"], "unverified", "INR"))
        return out
    return Source("test_projects", "Test projects", "Tests", "memory", "ours", "none", "Project", 24, "active",
                  maps=[Mapping("name", "project.name", "As given")],
                  fetch=lambda _p: (json.dumps(records, sort_keys=True).encode(), "json"),
                  parse=lambda payload, _p: json.loads(payload),
                  check=lambda row: None if row.get("name") else "without a name", to_schema=to_schema)


class DatabaseTests(unittest.TestCase):
  """Run in name order: each test builds on the one before."""

  @classmethod
  def setUpClass(cls):
      problem = _database_ready()
      if problem:
          raise unittest.SkipTest(f"No test database: {problem}")

  def test_1_run_detects_new_changed_unchanged_and_retired(self):
      with db.engine().connect() as conn:
          runner.register(conn, [_source([])])
      first = runner.run(_source([{"id": "p1", "name": "One", "price": 100}, {"id": "p2", "name": "Two", "price": 200},
                                  {"id": "bad", "name": "", "price": 1}]))
      assert first["status"] == "ok"
      assert first["facts_new"] == 4

      again = runner.run(_source([{"id": "p1", "name": "One", "price": 100}, {"id": "p2", "name": "Two", "price": 200},
                                  {"id": "bad", "name": "", "price": 1}]))
      assert again["status"] == "unchanged"

      third = runner.run(_source([{"id": "p1", "name": "One", "price": 150}]))
      assert third["facts_changed"] == 1      # p1 price
      assert third["facts_unchanged"] == 1    # p1 name
      assert third["facts_retired"] == 2      # p2 name and price
      with db.engine().connect() as conn:
          history = conn.execute(text("SELECT value FROM obs.facts WHERE entity_id = 'p1' AND field = 'price_min' "
                                      "ORDER BY id")).scalars().all()
          assert history == [100, 150]        # the old value is kept, not overwritten
          steps = conn.execute(text("SELECT step, note FROM registry.run_steps WHERE run_id = :r ORDER BY step_no"),
                               {"r": first["run_id"]}).all()
          assert [s.step for s in steps] == ["Fetch", "Parse", "Check", "Map to schema", "Store", "Roll up"]
          assert "1 without a name" in steps[2].note
          card = conn.execute(text("SELECT card FROM mart.project_card WHERE project_id = 'p1'")).scalar()
          assert card["price_min"]["value"] == 150


  def test_2_failed_run_keeps_its_steps_and_last_good_load(self):
      def broken(_rows, _params):
          raise RuntimeError("source changed its format")
      source = _source([{"id": "p9", "name": "Nine", "price": 9}])
      source.to_schema = broken
      with self.assertRaises(RuntimeError):
          runner.run(source, force=True)
      with db.engine().connect() as conn:
          run = conn.execute(text("SELECT id, status, message FROM registry.runs ORDER BY id DESC LIMIT 1")).first()
          assert run.status == "failed" and "format" in run.message
          steps = conn.execute(text("SELECT step FROM registry.run_steps WHERE run_id = :r ORDER BY step_no"),
                               {"r": run.id}).scalars().all()
          assert steps[-1] == "Failed" and "Parse" in steps
          assert conn.execute(text("SELECT count(*) FROM obs.facts WHERE entity_id = 'p1' AND is_current")).scalar() == 2


  def test_3_on_demand_job_is_queued_once_and_worked(self):
      with db.engine().begin() as conn:
          conn.execute(text("INSERT INTO core.entities (entity_type, entity_id, name, lat, lon, source_id, attrs) VALUES "
                            "('project', 'near', 'Near', 12.97, 77.59, 'tests', '{}'),"
                            "('poi', 'osm-node-1', 'A school', 12.975, 77.59, 'tests', '{\"category\": \"school\"}')"))
          conn.execute(text("INSERT INTO core.entities (entity_type, entity_id, name, lat, lon, source_id, attrs) "
                            "SELECT 'poi', 'osm-node-' || g, 'Cafe ' || g, 12.97 + g * 0.0001, 77.6, 'tests', "
                            "'{\"category\": \"dining\"}' FROM generate_series(2, 12) g"))
      with db.engine().connect() as conn:
          runner.register(conn, [ondemand.CONTEXT])
      first = ondemand.enqueue("project_context", "near", "test")
      assert ondemand.enqueue("project_context", "near", "test") == first
      assert ondemand.take_one() is True
      context = ondemand.project_context("near")
      assert context["context"]["school"]["name"] == "A school"
      assert 0.5 < context["context"]["school"]["km"] < 0.6
      assert context["context"]["dining"]["minutes"] >= 1
      with db.engine().connect() as conn:
          job = conn.execute(text("SELECT status, message FROM jobs.queue WHERE id = :i"), {"i": first}).first()
          assert job.status == "done"
          run = conn.execute(text("SELECT trigger, job_id FROM registry.runs WHERE source_id = 'project_context'")).first()
          assert run.trigger == "on-demand" and run.job_id == first
      assert ondemand.take_one() is False


  def test_4_status_export_shapes(self):
      document = status.export([_source([]), ondemand.CONTEXT])
      assert {s["id"] for s in document["sources"]} == {"test_projects", "project_context"}
      project = next(e for e in document["schema"] if e["entity"] == "project")
      assert len(project["fields"]) == len(TARGET["project"]["fields"])
      assert document["jobs"] and document["jobs"][0]["status"] == "done"


if __name__ == "__main__":
    unittest.main()
