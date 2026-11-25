"""Run one source: fetch, keep the raw file, parse, check, map to the schema, store, roll up.

Every run is recorded in registry.runs with a row per step, so the dashboard can show what
was read and what changed. Facts are never overwritten: a changed value retires the old row
and adds a new one.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Callable

import h3
from sqlalchemy import text
from sqlalchemy.engine import Connection

from . import db
from .schema import is_target


@dataclass
class Mapping:
    source_field: str
    target: str  # "entity.field" in the target schema
    how: str     # plain words: what the transform does


@dataclass
class Fact:
    entity_type: str
    entity_id: str
    field: str
    value: Any
    method: str
    unit: str | None = None
    as_of: date | None = None


@dataclass
class Entity:
    entity_type: str
    entity_id: str
    name: str | None = None
    lat: float | None = None
    lon: float | None = None
    geometry: dict | None = None
    attrs: dict = field(default_factory=dict)


@dataclass
class Output:
    entities: list[Entity] = field(default_factory=list)
    facts: list[Fact] = field(default_factory=list)


@dataclass
class Source:
    id: str
    name: str
    owner: str
    url: str
    licence: str
    access: str
    levels: str
    cycle_hours: int | None
    status: str  # active, blocked, planned
    notes: str = ""
    maps: list[Mapping] = field(default_factory=list)
    fetch: Callable[[dict], tuple[bytes, str]] | None = None
    parse: Callable[[bytes, dict], list[dict]] | None = None
    check: Callable[[dict], str | None] | None = None
    to_schema: Callable[[list[dict], dict], Output] | None = None
    partial: bool = False  # a partial source never retires facts it did not see


class RunLog:
    """Writes the run row and its steps as the run goes."""

    def __init__(self, source_id: str, trigger: str, job_id: int | None):
        # Its own connection, so the steps survive when the run's data transaction rolls back.
        self.conn = db.engine().connect()
        self.step_no = 0
        self.run_id = self.conn.execute(
            text("INSERT INTO registry.runs (source_id, trigger, job_id, status) "
                 "VALUES (:s, :t, :j, 'running') RETURNING id"),
            {"s": source_id, "t": trigger, "j": job_id}).scalar_one()
        self.conn.commit()

    def step(self, name: str, rows_in: int | None, rows_out: int | None, note: str = "") -> None:
        self.step_no += 1
        self.conn.execute(
            text("INSERT INTO registry.run_steps (run_id, step_no, step, rows_in, rows_out, note) "
                 "VALUES (:r, :n, :s, :i, :o, :note)"),
            {"r": self.run_id, "n": self.step_no, "s": name, "i": rows_in, "o": rows_out, "note": note})
        self.conn.commit()

    def finish(self, status: str, **values: Any) -> None:
        sets = ", ".join(f"{key} = :{key}" for key in values)
        self.conn.execute(
            text(f"UPDATE registry.runs SET status = :status, finished_at = now()"
                 f"{', ' + sets if sets else ''} WHERE id = :id"),
            {"status": status, "id": self.run_id, **values})
        self.conn.commit()
        self.conn.close()


def _cells(lat: float | None, lon: float | None) -> tuple[str | None, str | None]:
    if lat is None or lon is None or not (math.isfinite(lat) and math.isfinite(lon)):
        return None, None
    return h3.latlng_to_cell(lat, lon, 8), h3.latlng_to_cell(lat, lon, 9)


def _normal(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def store_raw(source_id: str, run_id: int, payload: bytes, ext: str) -> str:
    folder = db.RAW_ROOT / source_id / date.today().isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"run-{run_id}.{ext}"
    path.write_bytes(payload)
    return str(path)


def upsert_entities(conn: Connection, source_id: str, entities: list[Entity]) -> int:
    rows = []
    for entity in {(e.entity_type, e.entity_id): e for e in entities}.values():
        h8, h9 = _cells(entity.lat, entity.lon)
        rows.append({"t": entity.entity_type, "i": entity.entity_id, "n": entity.name,
                     "lat": entity.lat, "lon": entity.lon, "h8": h8, "h9": h9,
                     "g": json.dumps(entity.geometry) if entity.geometry else None,
                     "a": json.dumps(entity.attrs, default=str), "s": source_id})
    if rows:
        conn.execute(text("""
            INSERT INTO core.entities (entity_type, entity_id, name, lat, lon, h3_8, h3_9, geometry, attrs, source_id)
            VALUES (:t, :i, :n, :lat, :lon, :h8, :h9, CAST(:g AS jsonb), CAST(:a AS jsonb), :s)
            ON CONFLICT (entity_type, entity_id) DO UPDATE SET
                name = COALESCE(EXCLUDED.name, core.entities.name),
                lat = COALESCE(EXCLUDED.lat, core.entities.lat),
                lon = COALESCE(EXCLUDED.lon, core.entities.lon),
                h3_8 = COALESCE(EXCLUDED.h3_8, core.entities.h3_8),
                h3_9 = COALESCE(EXCLUDED.h3_9, core.entities.h3_9),
                place_id = CASE WHEN EXCLUDED.lat IS DISTINCT FROM core.entities.lat
                                  OR EXCLUDED.lon IS DISTINCT FROM core.entities.lon
                                THEN NULL ELSE core.entities.place_id END,
                geometry = COALESCE(EXCLUDED.geometry, core.entities.geometry),
                attrs = core.entities.attrs || EXCLUDED.attrs,
                last_seen = now()
        """), rows)
    return len(rows)


def store_facts(conn: Connection, source_id: str, run_id: int, facts: list[Fact],
                retire_unseen: bool) -> dict[str, int]:
    """Compare with this source's current facts. New and changed values get new rows."""
    incoming: dict[tuple, Fact] = {}
    for fact in facts:
        if fact.value is None or fact.value == "" or fact.value == []:
            continue
        incoming[(fact.entity_type, fact.entity_id, fact.field)] = fact
    current = {
        (row.entity_type, row.entity_id, row.field): (row.id, row.value)
        for row in conn.execute(text(
            "SELECT id, entity_type, entity_id, field, value FROM obs.facts "
            "WHERE source_id = :s AND is_current"), {"s": source_id})
    }
    to_insert, retire, touch = [], [], []
    counts = {"facts_new": 0, "facts_changed": 0, "facts_unchanged": 0, "facts_retired": 0}
    for key, fact in incoming.items():
        value = _normal(fact.value)
        if key in current:
            old_id, old_value = current[key]
            if old_value == value:
                touch.append(old_id)
                counts["facts_unchanged"] += 1
                continue
            retire.append(old_id)
            counts["facts_changed"] += 1
        else:
            counts["facts_new"] += 1
        to_insert.append({"t": fact.entity_type, "i": fact.entity_id, "f": fact.field,
                          "v": json.dumps(value), "u": fact.unit, "m": fact.method, "s": source_id,
                          "r": run_id, "d": fact.as_of or date.today()})
    if retire_unseen:
        unseen = [old_id for key, (old_id, _) in current.items() if key not in incoming]
        retire.extend(unseen)
        counts["facts_retired"] = len(unseen)
    if retire:
        conn.execute(text("UPDATE obs.facts SET is_current = false WHERE id = ANY(:ids)"), {"ids": retire})
    if touch:
        conn.execute(text("UPDATE obs.facts SET last_seen_at = now() WHERE id = ANY(:ids)"), {"ids": touch})
    if to_insert:
        conn.execute(text("""
            INSERT INTO obs.facts (entity_type, entity_id, field, value, unit, method, source_id, run_id, as_of)
            VALUES (:t, :i, :f, CAST(:v AS jsonb), :u, :m, :s, :r, :d)
        """), to_insert)
    return counts


def register(conn: Connection, sources: list[Source]) -> None:
    for source in sources:
        for mapping in source.maps:
            if not is_target(mapping.target):
                raise ValueError(f"{source.id}: {mapping.target} is not in the target schema")
        conn.execute(text("""
            INSERT INTO registry.sources (id, name, owner, url, licence, access, levels, cycle_hours, status, notes)
            VALUES (:id, :name, :owner, :url, :licence, :access, :levels, :cycle, :status, :notes)
            ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, owner = EXCLUDED.owner, url = EXCLUDED.url,
                licence = EXCLUDED.licence, access = EXCLUDED.access, levels = EXCLUDED.levels,
                cycle_hours = EXCLUDED.cycle_hours, status = EXCLUDED.status, notes = EXCLUDED.notes,
                updated_at = now()
        """), {"id": source.id, "name": source.name, "owner": source.owner, "url": source.url,
               "licence": source.licence, "access": source.access, "levels": source.levels,
               "cycle": source.cycle_hours, "status": source.status, "notes": source.notes})
    conn.commit()


def run(source: Source, trigger: str = "schedule", job_id: int | None = None, force: bool = False,
        params: dict | None = None) -> dict:
    """Run one source end to end. Returns the run's counts."""
    from . import marts

    if source.status != "active" or not source.fetch:
        raise ValueError(f"{source.name} is {source.status}; it has no fetch step yet.")
    params = params or {}
    with db.engine().connect() as conn:
        log = RunLog(source.id, trigger, job_id)
        try:
            payload, ext = source.fetch(params)
            checksum = hashlib.sha256(payload).hexdigest()
            previous = conn.execute(text(
                "SELECT checksum, raw_path FROM registry.runs WHERE source_id = :s AND status IN ('ok', 'unchanged') "
                "AND checksum IS NOT NULL ORDER BY started_at DESC LIMIT 1"), {"s": source.id}).first()
            if previous and previous.checksum == checksum and not force and not source.partial:
                log.step("Fetch", None, None, f"{len(payload):,} bytes, same checksum as the last run")
                log.step("Stop", None, None, "Nothing changed at the source, so nothing was written")
                log.finish("unchanged", checksum=checksum, bytes=len(payload), raw_path=previous.raw_path)
                return {"status": "unchanged", "run_id": log.run_id}
            raw_path = store_raw(source.id, log.run_id, payload, ext)
            log.step("Fetch", None, None, f"{len(payload):,} bytes kept as {raw_path.split('/raw/')[-1]}")

            records = source.parse(payload, params)
            log.step("Parse", None, len(records), f"{len(records):,} records read")

            kept, rejected, reasons = [], 0, {}
            for record in records:
                reason = source.check(record) if source.check else None
                if reason:
                    rejected += 1
                    reasons[reason] = reasons.get(reason, 0) + 1
                else:
                    kept.append(record)
            note = "; ".join(f"{count} {reason}" for reason, count in sorted(reasons.items())) or "all passed"
            log.step("Check", len(records), len(kept), note)

            output = source.to_schema(kept, params)
            log.step("Map to schema", len(kept), len(output.facts),
                     f"{len(output.entities):,} entities, {len(output.facts):,} facts")

            entity_count = upsert_entities(conn, source.id, output.entities)
            counts = store_facts(conn, source.id, log.run_id, output.facts, retire_unseen=not source.partial)
            log.step("Store", len(output.facts), counts["facts_new"] + counts["facts_changed"],
                     f"{entity_count:,} entities upserted; {counts['facts_new']:,} new, {counts['facts_changed']:,} changed, "
                     f"{counts['facts_unchanged']:,} unchanged, {counts['facts_retired']:,} retired")
            conn.commit()

            rolled = marts.rebuild(conn)
            log.step("Roll up", None, None, rolled)
            log.finish("ok", checksum=checksum, bytes=len(payload), raw_path=raw_path,
                       rows_read=len(records), rows_rejected=rejected, **counts)
            return {"status": "ok", "run_id": log.run_id, **counts}
        except Exception as error:  # the run row records the failure; the last good load stays live
            conn.rollback()
            log.step("Failed", None, None, f"{type(error).__name__}: {error}"[:500])
            log.finish("failed", message=f"{type(error).__name__}: {error}"[:1000])
            raise


def due(conn: Connection, sources: list[Source]) -> list[Source]:
    """Active sources whose cycle has passed since their last good run."""
    last = {row.source_id: row.finished for row in conn.execute(text(
        "SELECT source_id, max(finished_at) AS finished FROM registry.runs "
        "WHERE status IN ('ok', 'unchanged') AND trigger <> 'on-demand' GROUP BY source_id"))}
    now = datetime.now(timezone.utc)
    result = []
    for source in sources:
        if source.status != "active" or not source.fetch or source.partial or not source.cycle_hours:
            continue
        finished = last.get(source.id)
        if finished is None or (now - finished).total_seconds() >= source.cycle_hours * 3600:
            result.append(source)
    return result
