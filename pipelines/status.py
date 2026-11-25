"""Everything the pipeline dashboard shows, as one JSON document.

Sources with their freshness, last runs and steps; how each maps onto the target schema; the
schema with coverage per field; recent on-demand jobs.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import text

from . import db
from .runner import Source
from .schema import METHODS, TARGET


def freshness(source: Source, last_ok: datetime | None, now: datetime) -> dict:
    if source.status != "active":
        return {"state": source.status, "age_hours": None}
    if last_ok is None:
        return {"state": "never", "age_hours": None}
    age = (now - last_ok).total_seconds() / 3600
    if not source.cycle_hours:
        return {"state": "on-demand", "age_hours": round(age, 1)}
    state = "fresh" if age <= source.cycle_hours else "due" if age <= 2 * source.cycle_hours else "stale"
    return {"state": state, "age_hours": round(age, 1)}


def _who(requested_by: str | None) -> str:
    """Never put a person's email on the dashboard."""
    if not requested_by:
        return "unknown"
    return "a signed-in user" if "@" in requested_by else requested_by


def _iso(value) -> str | None:
    return value.isoformat(timespec="seconds") if value else None


def export(sources: list[Source], runs_per_source: int = 8, jobs: int = 40) -> dict:
    now = datetime.now(timezone.utc)
    with db.engine().connect() as conn:
        runs = defaultdict(list)
        for row in conn.execute(text("""
            SELECT * FROM (
              SELECT r.*, row_number() OVER (PARTITION BY source_id ORDER BY started_at DESC) AS k
              FROM registry.runs r) x WHERE k <= :n ORDER BY started_at DESC"""), {"n": runs_per_source}):
            runs[row.source_id].append(row)
        run_ids = [row.id for rows in runs.values() for row in rows]
        steps = defaultdict(list)
        if run_ids:
            for row in conn.execute(text("SELECT * FROM registry.run_steps WHERE run_id = ANY(:ids) ORDER BY step_no"),
                                    {"ids": run_ids}):
                steps[row.run_id].append({"step": row.step, "in": row.rows_in, "out": row.rows_out, "note": row.note})
        last_ok = {row.source_id: row.last for row in conn.execute(text(
            "SELECT source_id, max(finished_at) AS last FROM registry.runs WHERE status IN ('ok', 'unchanged') GROUP BY 1"))}
        current = defaultdict(int)
        for row in conn.execute(text("SELECT source_id, count(*) AS n FROM obs.facts WHERE is_current GROUP BY 1")):
            current[row.source_id] = row.n
        entities = {row.entity_type: row.n for row in conn.execute(text(
            "SELECT entity_type, count(*) AS n FROM core.entities GROUP BY 1"))}
        filled = defaultdict(lambda: defaultdict(lambda: {"entities": 0, "sources": defaultdict(int),
                                                           "methods": defaultdict(int), "newest": None}))
        for row in conn.execute(text("""
            SELECT entity_type, field, source_id, method, count(DISTINCT entity_id) AS n, max(as_of) AS newest
            FROM obs.facts WHERE is_current GROUP BY 1, 2, 3, 4""")):
            cell = filled[row.entity_type][row.field]
            cell["sources"][row.source_id] += row.n
            cell["methods"][row.method] += row.n
            cell["newest"] = max(filter(None, [cell["newest"], row.newest]), default=None)
        for row in conn.execute(text("""
            SELECT entity_type, field, count(DISTINCT entity_id) AS n FROM obs.facts WHERE is_current GROUP BY 1, 2""")):
            filled[row.entity_type][row.field]["entities"] = row.n
        job_rows = conn.execute(text("SELECT * FROM jobs.queue ORDER BY requested_at DESC LIMIT :n"), {"n": jobs}).all()
        job_counts = {row.status: row.n for row in conn.execute(text(
            "SELECT status, count(*) AS n FROM jobs.queue GROUP BY 1"))}

    def run_json(row) -> dict:
        return {"id": row.id, "trigger": row.trigger, "job": row.job_id, "status": row.status,
                "started": _iso(row.started_at), "finished": _iso(row.finished_at),
                "seconds": round((row.finished_at - row.started_at).total_seconds(), 1) if row.finished_at else None,
                "bytes": row.bytes, "read": row.rows_read, "rejected": row.rows_rejected, "new": row.facts_new,
                "changed": row.facts_changed, "unchanged": row.facts_unchanged, "retired": row.facts_retired,
                "message": row.message, "steps": steps.get(row.id, [])}

    source_list = []
    for source in sources:
        source_list.append({
            "id": source.id, "name": source.name, "owner": source.owner, "url": source.url, "licence": source.licence,
            "access": source.access, "levels": source.levels, "cycle_hours": source.cycle_hours,
            "status": source.status, "notes": source.notes, "on_demand": source.partial,
            "freshness": {**freshness(source, last_ok.get(source.id), now), "last_ok": _iso(last_ok.get(source.id))},
            "current_facts": current.get(source.id, 0),
            "maps": [{"from": m.source_field, "to": m.target, "how": m.how} for m in source.maps],
            "runs": [run_json(row) for row in runs.get(source.id, [])],
        })
    schema = []
    for entity, spec in TARGET.items():
        total = entities.get(entity, 0)
        fields = []
        for key, label, kind, required in spec["fields"]:
            cell = filled[entity].get(key)
            fields.append({
                "key": key, "label": label, "type": kind, "required": required,
                "filled": cell["entities"] if cell else 0,
                "pct": round(100 * cell["entities"] / total) if cell and total else 0,
                "sources": dict(cell["sources"]) if cell else {},
                "methods": dict(cell["methods"]) if cell else {},
                "newest": str(cell["newest"]) if cell and cell["newest"] else None,
            })
        schema.append({"entity": entity, "label": spec["label"], "count": total, "fields": fields})
    return {
        "generated_at": _iso(now), "methods": METHODS, "sources": source_list, "schema": schema,
        "jobs": [{"id": j.id, "kind": j.kind, "subject": j.subject_id, "status": j.status, "by": _who(j.requested_by),
                  "requested": _iso(j.requested_at), "started": _iso(j.started_at), "finished": _iso(j.finished_at),
                  "seconds": round((j.finished_at - j.started_at).total_seconds(), 1) if j.finished_at and j.started_at else None,
                  "message": j.message} for j in job_rows],
        "job_counts": job_counts,
    }
