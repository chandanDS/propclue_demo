"""Copy MongoDB area_dna documents into PostgreSQL, so the app can run without MongoDB.

Reads a mongodump file (``area_dna.bson`` or ``area_dna.bson.gz``) and writes each document
into ``public.area_dna_documents`` as JSONB. Running it again replaces the table's rows.

    python deploy/scripts/load_area_dna_to_postgres.py path/to/area_dna.bson.gz \
        --database-url postgresql+psycopg://postgres:postgres@localhost:5433/propcluev1

The app reads this table first and falls back to MongoDB when the table is missing.
"""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

import bson
from bson import json_util
from sqlalchemy import create_engine, text

DDL = """
CREATE TABLE IF NOT EXISTS public.area_dna_documents (
    mongo_id   text PRIMARY KEY,
    slug       text NOT NULL,
    doc        jsonb NOT NULL,
    loaded_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS area_dna_documents_slug_idx ON public.area_dna_documents (slug);
"""


def read_documents(path: Path) -> list[dict]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as handle:
        return list(bson.decode_file_iter(handle))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dump", type=Path, help="area_dna.bson or area_dna.bson.gz from mongodump")
    parser.add_argument("--database-url", required=True, help="SQLAlchemy URL with write access")
    args = parser.parse_args()

    documents = read_documents(args.dump)
    rows = []
    for document in documents:
        mongo_id = str(document.pop("_id"))
        slug = str((document.get("meta") or {}).get("slug") or "")
        if not slug:
            continue
        # Relaxed extended JSON turns ObjectIds and dates into plain JSON values.
        rows.append({"mongo_id": mongo_id, "slug": slug,
                     "doc": json.dumps(json.loads(json_util.dumps(document, json_options=json_util.RELAXED_JSON_OPTIONS)))})

    engine = create_engine(args.database_url)
    with engine.begin() as connection:
        connection.execute(text(DDL))
        connection.execute(text("DELETE FROM public.area_dna_documents"))
        connection.execute(text("INSERT INTO public.area_dna_documents (mongo_id, slug, doc) "
                                "VALUES (:mongo_id, :slug, CAST(:doc AS jsonb))"), rows)
    print(f"Loaded {len(rows)} of {len(documents)} area_dna documents.")


if __name__ == "__main__":
    main()
