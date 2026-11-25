"""Command line for the data pipelines.

    python -m pipelines init                 create the database tables and register sources
    python -m pipelines sources              list sources and their freshness
    python -m pipelines run <id> [--force]   run one source now
    python -m pipelines run due              run every source whose cycle has passed
    python -m pipelines queue-missing        queue on-demand context for projects without it
    python -m pipelines worker [--once]      take on-demand jobs
    python -m pipelines status [--out FILE]  write the dashboard JSON
"""
from __future__ import annotations

import argparse
import json
import sys

from sqlalchemy.engine import make_url

from . import db, ondemand, runner, status
from .sources import ALL, BY_ID

SOURCES = ALL + [ondemand.CONTEXT]
LOOKUP = {**BY_ID, ondemand.CONTEXT.id: ondemand.CONTEXT}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipelines")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("sources")
    run = sub.add_parser("run")
    run.add_argument("source")
    run.add_argument("--force", action="store_true")
    sub.add_parser("queue-missing")
    worker = sub.add_parser("worker")
    worker.add_argument("--once", action="store_true")
    out = sub.add_parser("status")
    out.add_argument("--out")
    args = parser.parse_args(argv)

    if args.command == "init":
        if make_url(db.data_url()).host in ("localhost", "127.0.0.1"):
            db.ensure_database()
        db.init()
        with db.engine().connect() as conn:
            runner.register(conn, SOURCES)
        print(f"Ready: {len(SOURCES)} sources registered.")
        return 0

    with db.engine().connect() as conn:
        runner.register(conn, SOURCES)

    if args.command == "sources":
        for item in status.export(SOURCES, runs_per_source=1, jobs=0)["sources"]:
            fresh = item["freshness"]
            print(f"{item['id']:22} {item['status']:8} {fresh['state']:10} {fresh.get('last_ok') or '':26} {item['name']}")
        return 0
    if args.command == "run":
        if args.source == "due":
            with db.engine().connect() as conn:
                todo = runner.due(conn, SOURCES)
            failed = 0
            for source in todo:
                try:
                    print(source.id, runner.run(source, force=args.force))
                except Exception as error:
                    failed += 1
                    print(source.id, "failed:", error, file=sys.stderr)
            print(f"{len(todo)} due, {failed} failed")
            return 1 if failed else 0
        source = LOOKUP.get(args.source)
        if source is None:
            print(f"No source called {args.source}. Try: python -m pipelines sources", file=sys.stderr)
            return 2
        print(runner.run(source, trigger="manual", force=args.force))
        return 0
    if args.command == "queue-missing":
        print(f"Queued {ondemand.queue_missing()} projects.")
        return 0
    if args.command == "worker":
        ondemand.work(once=args.once)
        return 0
    if args.command == "status":
        document = json.dumps(status.export(SOURCES), indent=1, default=str)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as handle:
                handle.write(document)
            print(f"Wrote {args.out} ({len(document) / 1024:.0f} KB)")
        else:
            print(document)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
