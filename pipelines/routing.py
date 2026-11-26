"""Drive times on the OpenStreetMap road graph (T105).

The OSM extract run (sources/osm.py) also saves each region's drivable roads as a compact graph:
node positions, and one-way edges with seconds to drive them at a typical daytime speed for the
road type. Here we load that graph, snap points to it and run Dijkstra from a project to the
places around it. Live traffic isn't included, and the method says so.

No routing server is needed: scipy's shortest-path code handles a city-sized graph in well
under a second.
"""
from __future__ import annotations

import math
import threading
from pathlib import Path

import numpy as np

# Typical daytime speeds in km/h per OSM highway type, below free flow to allow for signals and
# traffic. Links run a little slower than their road.
SPEEDS = {
    "motorway": 45, "motorway_link": 30, "trunk": 32, "trunk_link": 25, "primary": 25, "primary_link": 20,
    "secondary": 22, "secondary_link": 18, "tertiary": 20, "tertiary_link": 16, "unclassified": 16,
    "residential": 14, "living_street": 8, "service": 10, "road": 14,
}
ONEWAY_BY_DEFAULT = {"motorway", "motorway_link"}
SNAP_MAX_KM = 0.8      # further than this from any road, we don't pretend to route
ACCESS_KMPH = 10       # getting from the point to the road: a slow crawl down a lane or a walk
LIMIT_SECONDS = 3600   # search an hour out from the start; anything further isn't "nearby"
METHOD = "routed"
METHOD_NOTE = ("Fastest route on OpenStreetMap roads at typical daytime speeds for each road type. "
               "Live traffic isn't included.")
GRAPH_FILE = "road-graph.npz"
MIN_COMPONENT = 1000   # nodes; smaller strongly connected pieces aren't snapped to


def _metres(lat1, lon1, lat2, lon2):
    """Haversine distance in metres; works on numpy arrays."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 6371000 * 2 * np.arcsin(np.sqrt(a))


class EdgeCollector:
    """Collects drivable ways during the extract's way pass, as pairs of node slots."""

    def __init__(self):
        self.src: list[np.ndarray] = []
        self.dst: list[np.ndarray] = []
        self.kmph: list[np.ndarray] = []

    def add(self, tags: dict, slots: np.ndarray, found: np.ndarray) -> None:
        """A way's node slots, and which of them lie inside the cut. Only segments with both
        ends inside become edges, so a road leaving the box doesn't jump the gap."""
        highway = tags.get("highway")
        speed = SPEEDS.get(highway)
        if speed is None or len(slots) < 2 or tags.get("area") == "yes" or tags.get("access") in ("no", "private"):
            return
        if tags.get("motor_vehicle") in ("no", "private") or tags.get("service") in ("parking_aisle", "driveway"):
            return
        oneway = tags.get("oneway")
        if oneway is None and (highway in ONEWAY_BY_DEFAULT or tags.get("junction") in ("roundabout", "circular")):
            oneway = "yes"
        both = found[:-1] & found[1:]
        a, b = slots[:-1][both], slots[1:][both]
        if not len(a):
            return
        if oneway == "-1":
            a, b = b, a
        pairs = [(a, b)] if oneway in ("yes", "true", "1", "-1") else [(a, b), (b, a)]
        for u, v in pairs:
            self.src.append(u)
            self.dst.append(v)
            self.kmph.append(np.full(len(u), speed, dtype=np.float32))

    def save(self, path: Path, lat_arr: np.ndarray, lon_arr: np.ndarray) -> dict:
        """Keep only the nodes the roads use, and write the graph. Returns its size."""
        if not self.src:
            return {"nodes": 0, "edges": 0}
        src, dst = np.concatenate(self.src), np.concatenate(self.dst)
        kmph = np.concatenate(self.kmph)
        used, inverse = np.unique(np.concatenate([src, dst]), return_inverse=True)
        u, v = inverse[: len(src)].astype(np.int32), inverse[len(src):].astype(np.int32)
        lat, lon = lat_arr[used], lon_arr[used]
        metres = _metres(lat[u], lon[u], lat[v], lon[v]).astype(np.float32)
        seconds = (metres / (kmph * 1000 / 3600)).astype(np.float32)
        keep = u != v
        u, v, seconds, metres = u[keep], v[keep], seconds[keep], metres[keep]
        # One edge per node pair, the quickest: a sparse matrix would add duplicates together.
        order = np.lexsort((seconds, v, u))
        u, v, seconds, metres = u[order], v[order], seconds[order], metres[order]
        first = np.ones(len(u), dtype=bool)
        first[1:] = (u[1:] != u[:-1]) | (v[1:] != v[:-1])
        u, v, seconds, metres = u[first], v[first], seconds[first], metres[first]
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.parent / (path.stem + ".tmp.npz")
        np.savez_compressed(tmp, lat=lat.astype(np.float64), lon=lon.astype(np.float64), u=u, v=v,
                            seconds=seconds, metres=metres)
        tmp.replace(path)
        return {"nodes": int(len(used)), "edges": int(len(u))}


class Graph:
    def __init__(self, path: Path):
        from scipy.sparse import csr_matrix
        data = np.load(path)
        self.lat, self.lon = data["lat"], data["lon"]
        n = len(self.lat)
        self.time = csr_matrix((data["seconds"].astype(np.float64), (data["u"], data["v"])), shape=(n, n))
        self._u, self._v, self._m = data["u"], data["v"], data["metres"]
        # Snap only to the main road network of each city: small strongly connected pieces are
        # dead ends of one-way streets, gated lanes or roads cut at the edge of the extract.
        from scipy.sparse.csgraph import connected_components
        _count, labels = connected_components(self.time, directed=True, connection="strong")
        sizes = np.bincount(labels)
        routable = np.flatnonzero(sizes[labels] >= min(MIN_COMPONENT, int(sizes.max())))
        self.order = routable[np.argsort(self.lat[routable])]
        self.lat_sorted = self.lat[self.order]
        self.south, self.north = float(self.lat.min()), float(self.lat.max())
        self.west, self.east = float(self.lon.min()), float(self.lon.max())
        self._metres_csr = None

    def covers(self, lat: float, lon: float) -> bool:
        return self.south <= lat <= self.north and self.west <= lon <= self.east

    def snap(self, lat: float, lon: float) -> tuple[int, float] | None:
        """Nearest road node and its distance in km, or None when no road is close."""
        span = SNAP_MAX_KM / 110.57
        lo, hi = np.searchsorted(self.lat_sorted, [lat - span, lat + span])
        if lo >= hi:
            return None
        idx = self.order[lo:hi]
        near = np.abs(self.lon[idx] - lon) <= span / max(math.cos(math.radians(lat)), 0.2)
        idx = idx[near]
        if not len(idx):
            return None
        km = _metres(lat, lon, self.lat[idx], self.lon[idx]) / 1000
        best = int(np.argmin(km))
        return (int(idx[best]), float(km[best])) if km[best] <= SNAP_MAX_KM else None

    def from_point(self, lat: float, lon: float):
        """Seconds and predecessors from a point to every road node within the limit."""
        from scipy.sparse.csgraph import dijkstra
        start = self.snap(lat, lon)
        if start is None:
            return None
        node, km = start
        seconds, previous = dijkstra(self.time, indices=node, limit=LIMIT_SECONDS, return_predecessors=True)
        return Reach(self, node, km, seconds, previous)

    def edge_metres(self):
        if self._metres_csr is None:
            from scipy.sparse import csr_matrix
            n = len(self.lat)
            # Parallel edges keep the shortest, which is what Dijkstra on time used in practice.
            self._metres_csr = csr_matrix((self._m.astype(np.float64), (self._u, self._v)), shape=(n, n))
        return self._metres_csr


class Reach:
    """Everything reachable from one starting point."""

    def __init__(self, graph: Graph, node: int, access_km: float, seconds, previous):
        self.graph, self.node, self.access_km = graph, node, access_km
        self.seconds, self.previous = seconds, previous

    def to(self, lat: float, lon: float) -> dict | None:
        """Minutes and road km to a point, or None when it can't be reached within the limit."""
        end = self.graph.snap(lat, lon)
        if end is None:
            return None
        node, km = end
        seconds = self.seconds[node]
        if not np.isfinite(seconds):
            return None
        access = (self.access_km + km) / ACCESS_KMPH * 3600
        return {"minutes": max(1, round((seconds + access) / 60)), "road_km": round(self._road_km(node) + self.access_km + km, 2),
                "seconds": float(seconds + access)}

    def _road_km(self, node: int) -> float:
        metres = self.graph.edge_metres()
        total, here, steps = 0.0, node, 0
        while here != self.node and here >= 0 and steps < 100000:
            back = int(self.previous[here])
            if back < 0:
                break
            total += float(metres[back, here])
            here, steps = back, steps + 1
        return total / 1000


_GRAPHS: dict[str, Graph] = {}
_LOADED: dict[str, float] = {}
_LOCK = threading.Lock()


def graphs() -> list[Graph]:
    """Every region's graph on disk, loaded once and reloaded when the file changes."""
    from . import db
    found = []
    for path in sorted(Path(db.RAW_ROOT).glob(f"*/{GRAPH_FILE}")):
        key, stamp = str(path), path.stat().st_mtime
        with _LOCK:
            if _LOADED.get(key) != stamp:
                _GRAPHS[key] = Graph(path)
                _LOADED[key] = stamp
            found.append(_GRAPHS[key])
    return found


def reach_from(lat: float, lon: float) -> Reach | None:
    for graph in graphs():
        if graph.covers(lat, lon):
            reach = graph.from_point(lat, lon)
            if reach is not None:
                return reach
    return None
