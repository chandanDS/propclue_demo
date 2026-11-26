"""On-demand work: facts the app needs that no scheduled run has produced yet.

The app queues a job when a project page lacks its location facts. A worker takes jobs one at
a time: it fetches OpenStreetMap places around the project if none are loaded there, works out
the nearest place in each category, and writes the facts and the mart row. Each step is a
normal recorded run, marked as triggered on demand, with the job id.
"""
from __future__ import annotations

import json
import math
import time

from shapely.geometry import LineString, Point
from sqlalchemy import text

from . import db, runner
from .runner import Fact, Mapping, Output, Source
from .sources.osm import OSM_NEARBY

CATEGORIES = ["school", "hospital", "mall", "dining", "office", "park"]
RADIUS_DEG = 0.08     # about 9 km of latitude; enough to find the nearest of each kind
ROAD_FACTOR = 1.35    # roads are longer than the straight line
CITY_SPEED_KMPH = 22  # a typical Bengaluru daytime average; the fallback when routing can't reach (T105)
METHOD_NOTE = f"Straight line x {ROAD_FACTOR} at {CITY_SPEED_KMPH} km/h. An estimate, used where road routing isn't available."


def method_note(nearest: dict) -> str:
    """How the times were worked out, in words for the page."""
    from .routing import METHOD_NOTE as ROUTED
    methods = {item.get("method") for item in nearest.values() if item.get("minutes")}
    if methods == {"routed"}:
        return ROUTED
    if "routed" in methods:
        return f"{ROUTED} Where a place couldn't be routed: {METHOD_NOTE}"
    return METHOD_NOTE


def enqueue(kind: str, subject_id: str, requested_by: str | None = None) -> int | None:
    """Queue a job unless the same one is already waiting or running. Returns its id."""
    with db.engine().begin() as conn:
        job_id = conn.execute(text(
            "INSERT INTO jobs.queue (kind, subject_id, requested_by) VALUES (:k, :s, :r) "
            "ON CONFLICT (kind, subject_id) WHERE status IN ('queued', 'running') DO NOTHING RETURNING id"),
            {"k": kind, "s": subject_id, "r": requested_by}).scalar()
        if job_id is None:
            job_id = conn.execute(text(
                "SELECT id FROM jobs.queue WHERE kind = :k AND subject_id = :s AND status IN ('queued', 'running')"),
                {"k": kind, "s": subject_id}).scalar()
    return job_id


def project_context(project_id: str) -> dict | None:
    """The mart row for a project, or None when it has not been worked out yet."""
    with db.engine().connect() as conn:
        row = conn.execute(text("SELECT context, method, computed_at FROM mart.project_context WHERE project_id = :p"),
                           {"p": project_id}).first()
    return {"context": row.context, "method": row.method, "computed_at": row.computed_at} if row else None


def _km(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def _minutes(km: float) -> int:
    return max(1, round(km * ROAD_FACTOR / CITY_SPEED_KMPH * 60))


def _nearby(conn, lat: float, lon: float, types: tuple[str, ...]):
    return conn.execute(text(
        "SELECT entity_type, entity_id, name, lat, lon, geometry, attrs FROM core.entities "
        "WHERE entity_type = ANY(:t) AND lat BETWEEN :s AND :n AND lon BETWEEN :w AND :e"),
        {"t": list(types), "s": lat - RADIUS_DEG, "n": lat + RADIUS_DEG,
         "w": lon - RADIUS_DEG, "e": lon + RADIUS_DEG}).all()


CANDIDATES = 8  # routed: try this many of the straight-line nearest, and keep the quickest


def nearest_to(conn, lat: float, lon: float, within_km: float = 1.0, route: bool = False) -> tuple[dict, dict]:
    """Nearest place of each kind to a point, and how many of each lie within `within_km`.

    With `route`, the place kept is the quickest to drive to on the OSM road graph, with routed
    minutes and road km. Without it, or where the graph doesn't reach, it is the nearest in a
    straight line with estimated minutes. Each item's `method` says which."""
    found: dict[str, list[dict]] = {}
    counts: dict[str, int] = {}
    for row in _nearby(conn, lat, lon, ("poi", "metro_station")):
        kind = "metro" if row.entity_type == "metro_station" else (row.attrs or {}).get("category")
        if kind is None or (kind == "metro" and (row.attrs or {}).get("status") == "planned"):
            continue  # the nearest metro means one you can ride today
        km = _km(lat, lon, row.lat, row.lon)
        if km <= within_km:
            counts[kind] = counts.get(kind, 0) + 1
        found.setdefault(kind, []).append({"name": row.name or "Unnamed", "km": round(km, 2), "osm_id": row.entity_id,
                                            "lat": row.lat, "lon": row.lon})
    # Distance to a road line, in km, on a local flat projection; the target is its closest point.
    scale = math.cos(math.radians(lat))
    here = Point(lon * scale * 111.32, lat * 110.57)
    for row in _nearby(conn, lat, lon, ("road",)):
        coords = (row.geometry or {}).get("coordinates") or []
        if len(coords) < 2:
            continue
        line = LineString([(x * scale * 111.32, y * 110.57) for x, y in coords])
        km = line.distance(here)
        point = line.interpolate(line.project(here))
        found.setdefault("major_road", []).append({
            "name": row.name or (row.attrs or {}).get("class", "Major road"), "km": round(km, 2),
            "road_class": (row.attrs or {}).get("class"), "osm_id": row.entity_id,
            "lat": point.y / 110.57, "lon": point.x / scale / 111.32})

    reach = None
    if route:
        from . import routing
        try:
            reach = routing.reach_from(lat, lon)
        except Exception:  # a missing or broken graph falls back to the estimate, never fails the page
            reach = None
    nearest: dict[str, dict] = {}
    for kind, items in found.items():
        items.sort(key=lambda item: item["km"])
        best = None
        if reach is not None:
            for item in items[:CANDIDATES]:
                trip = reach.to(item["lat"], item["lon"])
                if trip and (best is None or trip["seconds"] < best[1]["seconds"]):
                    best = (item, trip)
        if best:
            item, trip = best
            nearest[kind] = {**item, "minutes": trip["minutes"], "road_km": trip["road_km"], "method": "routed"}
        else:
            item = items[0]
            nearest[kind] = {**item, "method": "estimated"}
            if kind != "major_road":
                nearest[kind]["minutes"] = _minutes(item["km"])
        if kind == "major_road":
            nearest[kind].pop("lat", None)
            nearest[kind].pop("lon", None)
    return nearest, counts


def compute(conn, project_id: str) -> dict:
    project = conn.execute(text("SELECT name, lat, lon FROM core.entities WHERE entity_type = 'project' "
                                "AND entity_id = :p"), {"p": project_id}).first()
    if project is None or project.lat is None:
        raise ValueError(f"{project_id} has no location, so nothing nearby can be worked out")
    nearest, _counts = nearest_to(conn, project.lat, project.lon, route=True)
    for item in nearest.values():
        item.pop("lat", None)
        item.pop("lon", None)
    return {"project_id": project_id, "project": project.name, "lat": project.lat, "lon": project.lon,
            "nearest": nearest, "method": method_note(nearest)}


def _to_schema(records: list[dict], _params: dict) -> Output:
    out = Output()
    for record in records:
        for kind, item in record["nearest"].items():
            method = "derived" if item.get("method") == "routed" else "estimated"
            out.facts.append(Fact("project", record["project_id"], f"nearest_{kind}", item, method, "km"))
    return out


CONTEXT = Source(
    id="project_context", name="On demand: nearest places to a project", owner="PropClue pipeline",
    url="Worked out from loaded OpenStreetMap places", licence="Ours, built on ODbL data",
    access="Runs when a project page asks", levels="Project", cycle_hours=None, status="active",
    notes=METHOD_NOTE,
    maps=[Mapping(f"nearest {kind}", f"project.nearest_{kind}", "Name, km, and minutes routed on OSM roads (estimated where routing can't reach)")
          for kind in CATEGORIES + ["metro"]]
    + [Mapping("nearest motorway, trunk or primary road", "project.nearest_major_road", "Name and km")],
    fetch=lambda params: (json.dumps(params["computed"], sort_keys=True).encode(), "json"),
    parse=lambda payload, _p: [json.loads(payload)], check=None, to_schema=_to_schema, partial=True)


def handle(job) -> dict:
    if job.kind != "project_context":
        raise ValueError(f"Unknown job kind {job.kind}")
    with db.engine().connect() as conn:
        project = conn.execute(text("SELECT lat, lon FROM core.entities WHERE entity_type = 'project' "
                                    "AND entity_id = :p"), {"p": job.subject_id}).first()
        if project is None or project.lat is None:
            raise ValueError(f"{job.subject_id} has no location yet")
        loaded = len(_nearby(conn, project.lat, project.lon, ("poi",)))
    steps = []
    if loaded < 10:
        result = runner.run(OSM_NEARBY, trigger="on-demand", job_id=job.id,
                            params={"lat": project.lat, "lon": project.lon, "radius_m": 4000})
        steps.append(f"fetched OpenStreetMap around it: {result.get('facts_new', 0)} new facts")
    with db.engine().connect() as conn:
        computed = compute(conn, job.subject_id)
    result = runner.run(CONTEXT, trigger="on-demand", job_id=job.id,
                        params={"project_id": job.subject_id, "computed": computed})
    with db.engine().begin() as conn:
        conn.execute(text("""
            INSERT INTO mart.project_context (project_id, context, method, computed_at, job_id)
            VALUES (:p, CAST(:c AS jsonb), :m, now(), :j)
            ON CONFLICT (project_id) DO UPDATE SET context = EXCLUDED.context, method = EXCLUDED.method,
                computed_at = now(), job_id = EXCLUDED.job_id
        """), {"p": job.subject_id, "c": json.dumps(computed["nearest"]), "m": computed["method"], "j": job.id})
    steps.append(f"worked out {len(computed['nearest'])} nearest places")
    return {"steps": steps, "nearest": len(computed["nearest"]), "run": result.get("run_id")}


def take_one() -> bool:
    """Run the oldest queued job. Returns False when the queue is empty."""
    with db.engine().begin() as conn:
        job = conn.execute(text("""
            UPDATE jobs.queue SET status = 'running', started_at = now()
            WHERE id = (SELECT id FROM jobs.queue WHERE status = 'queued' ORDER BY requested_at
                        FOR UPDATE SKIP LOCKED LIMIT 1)
            RETURNING id, kind, subject_id
        """)).first()
    if job is None:
        return False
    try:
        result = handle(job)
        status, message = "done", "; ".join(result["steps"])
    except Exception as error:
        result, status, message = {}, "failed", f"{type(error).__name__}: {error}"[:500]
    with db.engine().begin() as conn:
        conn.execute(text("UPDATE jobs.queue SET status = :s, finished_at = now(), message = :m, "
                          "result = CAST(:r AS jsonb) WHERE id = :id"),
                     {"s": status, "m": message, "r": json.dumps(result, default=str), "id": job.id})
    return True


def recover() -> int:
    """After a restart, put back jobs a previous worker left half done, and close its runs."""
    # One worker takes on-demand jobs, so when it starts nothing on demand can still be running.
    with db.engine().begin() as conn:
        jobs = conn.execute(text("UPDATE jobs.queue SET status = 'queued', started_at = NULL "
                                 "WHERE status = 'running'")).rowcount
        conn.execute(text("UPDATE registry.runs SET status = 'failed', finished_at = now(), "
                          "message = 'Stopped: the worker restarted before the run finished' "
                          "WHERE status = 'running' AND (trigger = 'on-demand' "
                          "OR started_at < now() - interval '3 hours')"))
    return jobs


def work(once: bool = False, poll_seconds: float = 3.0) -> None:
    recover()
    while True:
        busy = take_one()
        if once and not busy:
            return
        if not busy:
            time.sleep(poll_seconds)


def queue_missing(requested_by: str = "schedule", stale_days: int = 7) -> int:
    """Queue every located project with no context, or one older than the places it was worked out from."""
    with db.engine().connect() as conn:
        ids = [row.entity_id for row in conn.execute(text(
            "SELECT e.entity_id FROM core.entities e LEFT JOIN mart.project_context c ON c.project_id = e.entity_id "
            "WHERE e.entity_type = 'project' AND e.lat IS NOT NULL AND (c.project_id IS NULL "
            "OR c.computed_at < now() - make_interval(days => :d) "
            "OR c.computed_at < (SELECT max(finished_at) FROM registry.runs "
            "                    WHERE source_id LIKE 'osm_%' AND trigger <> 'on-demand' AND status = 'ok'))"), {"d": stale_days})]
    for project_id in ids:
        enqueue("project_context", project_id, requested_by)
    return len(ids)


def latest_job(kind: str, subject_id: str) -> dict | None:
    with db.engine().connect() as conn:
        row = conn.execute(text("SELECT id, status, message, requested_at, finished_at FROM jobs.queue "
                                "WHERE kind = :k AND subject_id = :s ORDER BY requested_at DESC LIMIT 1"),
                           {"k": kind, "s": subject_id}).first()
    return dict(row._mapping) if row else None
