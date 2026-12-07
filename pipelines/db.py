"""The pipeline database: connection, tables and small helpers.

The pipelines write to their own PostgreSQL database, kept apart from the app's workflow
database and from the read-only catalogue. Set PROPCLUE_DATA_DATABASE_URL to point at it.
Locally it defaults to `propclue_data` on the PropClue Postgres at localhost:5433.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url

DEFAULT_URL = "postgresql+psycopg://postgres:postgres@localhost:5433/propclue_data"
RAW_ROOT = Path(os.environ.get("PROPCLUE_RAW_ROOT", Path(__file__).resolve().parents[1] / "data" / "raw"))

DDL = """
CREATE SCHEMA IF NOT EXISTS registry;
CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS obs;
CREATE SCHEMA IF NOT EXISTS mart;
CREATE SCHEMA IF NOT EXISTS jobs;

CREATE TABLE IF NOT EXISTS registry.sources (
    id text PRIMARY KEY,
    name text NOT NULL,
    owner text,
    url text,
    licence text,
    access text,
    levels text,
    cycle_hours integer,
    status text NOT NULL,
    notes text,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS registry.runs (
    id bigserial PRIMARY KEY,
    source_id text NOT NULL REFERENCES registry.sources(id),
    trigger text NOT NULL,
    job_id bigint,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    status text NOT NULL,
    raw_path text,
    checksum text,
    bytes bigint,
    rows_read integer DEFAULT 0,
    rows_rejected integer DEFAULT 0,
    facts_new integer DEFAULT 0,
    facts_changed integer DEFAULT 0,
    facts_unchanged integer DEFAULT 0,
    facts_retired integer DEFAULT 0,
    message text
);
CREATE INDEX IF NOT EXISTS runs_source_idx ON registry.runs (source_id, started_at DESC);

CREATE TABLE IF NOT EXISTS registry.run_steps (
    run_id bigint NOT NULL REFERENCES registry.runs(id) ON DELETE CASCADE,
    step_no integer NOT NULL,
    step text NOT NULL,
    rows_in integer,
    rows_out integer,
    note text,
    PRIMARY KEY (run_id, step_no)
);

CREATE TABLE IF NOT EXISTS core.entities (
    entity_type text NOT NULL,
    entity_id text NOT NULL,
    name text,
    lat double precision,
    lon double precision,
    h3_8 text,
    h3_9 text,
    place_id text,
    geometry jsonb,
    attrs jsonb NOT NULL DEFAULT '{}'::jsonb,
    source_id text NOT NULL,
    first_seen timestamptz NOT NULL DEFAULT now(),
    last_seen timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (entity_type, entity_id)
);
CREATE INDEX IF NOT EXISTS entities_h3_idx ON core.entities (entity_type, h3_8);
CREATE INDEX IF NOT EXISTS entities_place_idx ON core.entities (entity_type, place_id);

CREATE TABLE IF NOT EXISTS obs.facts (
    id bigserial PRIMARY KEY,
    entity_type text NOT NULL,
    entity_id text NOT NULL,
    field text NOT NULL,
    value jsonb NOT NULL,
    unit text,
    method text NOT NULL,
    source_id text NOT NULL,
    run_id bigint REFERENCES registry.runs(id),
    as_of date,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    is_current boolean NOT NULL DEFAULT true
);
CREATE UNIQUE INDEX IF NOT EXISTS facts_current_idx
    ON obs.facts (entity_type, entity_id, field, source_id) WHERE is_current;
CREATE INDEX IF NOT EXISTS facts_field_idx ON obs.facts (entity_type, field) WHERE is_current;

CREATE TABLE IF NOT EXISTS mart.place_summary (
    place_id text PRIMARY KEY,
    level text NOT NULL,
    name text,
    parent_id text,
    figures jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS mart.project_card (
    project_id text PRIMARY KEY,
    card jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS mart.locality_area (
    locality_id text PRIMARY KEY,
    city text,
    geometry jsonb NOT NULL,
    method text NOT NULL,
    note text,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS mart.project_context (
    project_id text PRIMARY KEY,
    context jsonb NOT NULL,
    method text NOT NULL,
    computed_at timestamptz NOT NULL DEFAULT now(),
    job_id bigint
);

CREATE TABLE IF NOT EXISTS jobs.queue (
    id bigserial PRIMARY KEY,
    kind text NOT NULL,
    subject_id text NOT NULL,
    status text NOT NULL DEFAULT 'queued',
    requested_by text,
    requested_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    message text,
    result jsonb
);
CREATE UNIQUE INDEX IF NOT EXISTS jobs_open_idx ON jobs.queue (kind, subject_id)
    WHERE status IN ('queued', 'running');
"""

# One-off renames, safe to run every time.
MIGRATIONS = """
DO $$
BEGIN
  -- The Bengaluru map source became the south India region (Bengaluru and Hyderabad).
  IF EXISTS (SELECT 1 FROM registry.sources WHERE id = 'osm_bengaluru') THEN
    INSERT INTO registry.sources (id, name, status) VALUES ('osm_india_south', 'OpenStreetMap: South India', 'active')
      ON CONFLICT (id) DO NOTHING;
    UPDATE registry.runs SET source_id = 'osm_india_south' WHERE source_id = 'osm_bengaluru';
    UPDATE obs.facts SET source_id = 'osm_india_south' WHERE source_id = 'osm_bengaluru';
    UPDATE core.entities SET source_id = 'osm_india_south' WHERE source_id = 'osm_bengaluru';
    DELETE FROM registry.sources WHERE id = 'osm_bengaluru';
  END IF;
END $$
"""


def data_url() -> str:
    return os.environ.get("PROPCLUE_DATA_DATABASE_URL", DEFAULT_URL)


def engine(url: str | None = None) -> Engine:
    # Resolve the URL before the cache: caching on None would pin whichever database the
    # process happened to reach first, even after PROPCLUE_DATA_DATABASE_URL changes.
    return _engine(url or data_url())


@lru_cache(maxsize=4)
def _engine(url: str) -> Engine:
    # A missing optional map database must not hold buyer requests until the OS TCP timeout.
    args = {"connect_timeout": 3} if make_url(url).get_backend_name() == "postgresql" else {}
    return create_engine(url, pool_pre_ping=True, future=True,
                         **({"pool_timeout": 3, "connect_args": args} if args else {}))


def ensure_database(url: str | None = None) -> None:
    """Create the database if it is missing. Only used locally; production creates it at install."""
    target = make_url(url or data_url())
    admin = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT", future=True)
    with admin.connect() as connection:
        exists = connection.execute(text("SELECT 1 FROM pg_database WHERE datname = :name"),
                                    {"name": target.database}).scalar()
        if not exists:
            connection.execute(text(f'CREATE DATABASE "{target.database}"'))
    admin.dispose()


def init(url: str | None = None) -> None:
    with engine(url).begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(84270002)"))
        for statement in DDL.split(";\n"):
            if statement.strip():
                connection.execute(text(statement))
        connection.execute(text(MIGRATIONS))
