"""Drive times on the OSM road graph (T105), on a small made-up grid.

    .venv/bin/python -m unittest tests.test_routing
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from pipelines import routing

# A 3 x 3 grid of nodes about 1.1 km apart, slots 0..8, row by row from the south west.
LAT = np.array([12.90, 12.90, 12.90, 12.91, 12.91, 12.91, 12.92, 12.92, 12.92])
LON = np.array([77.60, 77.61, 77.62, 77.60, 77.61, 77.62, 77.60, 77.61, 77.62])
ALL = np.ones(3, dtype=bool)


def build(folder: Path, extra=()):
    edges = routing.EdgeCollector()
    for row in range(3):
        edges.add({"highway": "residential"}, np.arange(row * 3, row * 3 + 3), ALL)
    for col in range(3):
        edges.add({"highway": "residential"}, np.array([col, col + 3, col + 6]), ALL)
    for tags, slots, found in extra:
        edges.add(tags, slots, found)
    path = folder / "osm_test" / routing.GRAPH_FILE
    size = edges.save(path, LAT, LON)
    return routing.Graph(path), size


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_minutes_follow_the_roads(self):
        graph, size = build(self.folder)
        self.assertEqual(size["nodes"], 9)
        reach = graph.from_point(12.90, 77.60)
        trip = reach.to(12.92, 77.62)  # opposite corner: two blocks up, two across, about 4.4 km
        self.assertAlmostEqual(trip["road_km"], 4.4, delta=0.2)
        self.assertAlmostEqual(trip["minutes"], 4.4 / routing.SPEEDS["residential"] * 60, delta=1.5)

    def test_one_way_roads_are_one_way(self):
        # A fast one-way primary from the south-west corner straight to the north-east one.
        fast = ({"highway": "primary", "oneway": "yes"}, np.array([0, 8]), np.ones(2, dtype=bool))
        graph, _ = build(self.folder, [fast])
        there = graph.from_point(12.90, 77.60).to(12.92, 77.62)
        back = graph.from_point(12.92, 77.62).to(12.90, 77.60)
        self.assertLess(there["minutes"], back["minutes"])

    def test_parallel_roads_keep_the_quickest(self):
        slow = ({"highway": "living_street"}, np.array([0, 1]), np.ones(2, dtype=bool))
        graph, _ = build(self.folder, [slow])
        trip = graph.from_point(12.90, 77.60).to(12.90, 77.61)
        self.assertAlmostEqual(trip["minutes"], 1.1 / routing.SPEEDS["residential"] * 60, delta=1)

    def test_roads_leaving_the_cut_do_not_jump_the_gap(self):
        jump = ({"highway": "motorway"}, np.array([0, 4, 8]), np.array([True, False, True]))
        graph, _ = build(self.folder, [jump])
        trip = graph.from_point(12.90, 77.60).to(12.92, 77.62)
        self.assertAlmostEqual(trip["road_km"], 4.4, delta=0.2)

    def test_private_and_unknown_ways_are_left_out(self):
        edges = routing.EdgeCollector()
        edges.add({"highway": "footway"}, np.array([0, 1]), np.ones(2, dtype=bool))
        edges.add({"highway": "residential", "access": "private"}, np.array([0, 1]), np.ones(2, dtype=bool))
        self.assertEqual(edges.save(self.folder / "g.npz", LAT, LON), {"nodes": 0, "edges": 0})

    def test_far_from_any_road_is_not_routed(self):
        graph, _ = build(self.folder)
        self.assertIsNone(graph.from_point(13.10, 77.90))

    def test_reach_from_finds_the_region_graph(self):
        build(self.folder)
        with mock.patch("pipelines.db.RAW_ROOT", self.folder):
            self.assertIsNotNone(routing.reach_from(12.91, 77.61))
            self.assertIsNone(routing.reach_from(19.0, 72.8))


if __name__ == "__main__":
    unittest.main()
