"""Synthetic T100 validation data, kept in a separate SQLite database.

Run: python -m demand_validation --report path/to/results.json
The preview uses the real aggregation code but is always labelled sample data.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone, date
from pathlib import Path

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

import demand_measurement as dm
from database import Base, ConsentRecord, User

ROOT = Path(__file__).resolve().parent
AREAS = {"hebbal": "Hebbal", "whitefield": "Whitefield", "hsr-layout": "HSR Layout",
         "koramangala": "Koramangala", "indiranagar": "Indiranagar",
         "electronic-city-phase-1-2": "Electronic City (Phase 1 & 2)", "yelahanka": "Yelahanka", "jayanagar": "Jayanagar"}


def fixture_path():
    from app_config import local_setting
    path = Path(local_setting("PROPCLUE_DEMAND_VALIDATION_DB", "data/t100-validation.db"))
    return path if path.is_absolute() else ROOT / path


def seed(path: Path):
    if path.exists():
        raise ValueError("Validation database already exists. Choose a new fixture path to preserve it.")
    if dm.demo_mode():
        raise ValueError("Run this seeder with PROPCLUE_DEMO_MODE=0 in its own process.")
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine("sqlite:///" + path.as_posix())
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    now = datetime.now(timezone.utc)
    yesterday = now - timedelta(days=1)
    k = dm.minimum()
    with factory() as session:
        serial = 0
        def cohort(area, count, kinds, stamp=yesterday, consent=True):
            nonlocal serial
            users = []
            for _ in range(count):
                serial += 1
                user = User(name=f"Synthetic T100 buyer {serial}", email=f"buyer-{serial}@t100.invalid", role="buyer", city="Bengaluru")
                session.add(user); session.flush()
                session.add(ConsentRecord(user_id=user.id, purpose="analytics", granted=consent)); session.flush()
                for kind in kinds:
                    dm.record(session, user, "bangalore", "bangalore-" + area, kind, now=stamp)
                users.append(user)
            return users
        buyers = cohort("hebbal", k + 2, dm.KINDS)
        for user in buyers:
            for kind in dm.KINDS:
                dm.record(session, user, "bangalore", "bangalore-jayanagar", kind, now=yesterday)
        for _ in range(20):
            for kind in dm.KINDS:
                dm.record(session, buyers[0], "bangalore", "bangalore-hebbal", kind, now=yesterday)
        whitefield = cohort("whitefield", k, ["searches"])
        for kind, count in (("saves", 3), ("enquiries", 2), ("visits", 1)):
            for user in whitefield[:count]:
                dm.record(session, user, "bangalore", "bangalore-whitefield", kind, now=yesterday)
        cohort("hsr-layout", k - 1, dm.KINDS)
        withdrawing = cohort("koramangala", k, ["searches"])
        session.add(ConsentRecord(user_id=withdrawing[0].id, purpose="analytics", granted=False,
                                  recorded_at=datetime.utcnow() + timedelta(seconds=1)))
        cohort("indiranagar", k, ["visits"], now)
        cohort("electronic-city-phase-1-2", k, ["saves"], now - timedelta(days=32))
        cohort("yelahanka", k, dm.KINDS, consent=False)
        band = f"{k}–{2*k-1}"
        cases = []
        descriptions = {
            "hebbal": "Minimum plus two buyers; repeated actions must not inflate counts.",
            "jayanagar": "Same buyers as Hebbal; totals must deduplicate across areas.",
            "whitefield": "Minimum search cohort, but only 3 saves, 2 enquiries and 1 visit.",
            "hsr-layout": "One buyer below the minimum; suppress the entire area.",
            "koramangala": "One buyer withdraws analytics consent; remaining group is below minimum.",
            "indiranagar": "Only today's activity; exclude the incomplete UTC day.",
            "electronic-city-phase-1-2": "Activity 32 days ago; exclude it from the window.",
            "yelahanka": "No analytics consent; record no demand activity.",
        }
        for slug, name in AREAS.items():
            expected = {key: band if slug in {"hebbal", "jayanagar"} or slug == "whitefield" and key in {"interest", "searches"} else None
                        for key in ("interest", *dm.KINDS)}
            cases.append({"slug": "bangalore-" + slug, "name": name, "scenario": descriptions[slug], "expected": expected})
        meta = {"label": "T100 synthetic validation — not real buyer demand", "as_of": now.date().isoformat(),
                "minimum_buyers": k, "synthetic_buyers": serial, "cases": cases}
        session.execute(text("CREATE TABLE t100_validation_meta (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)"))
        session.execute(text("INSERT INTO t100_validation_meta VALUES (1, :payload)"), {"payload": json.dumps(meta)})
        session.commit()
    engine.dispose()


def aggregate_fixture(market="bangalore", slugs=None):
    path = fixture_path().resolve()
    if not path.is_file():
        raise ValueError("The T100 validation dataset has not been created.")
    uri = path.as_uri() + "?mode=ro"
    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    factory = sessionmaker(bind=engine)
    try:
        with factory() as session:
            meta = json.loads(session.execute(text("SELECT payload FROM t100_validation_meta WHERE id=1")).scalar_one())
            if meta["minimum_buyers"] != dm.minimum():
                raise ValueError("The validation dataset uses a different privacy threshold. Create a fresh dataset.")
            wanted = set(slugs) if slugs is not None else {case["slug"] for case in meta["cases"]}
            result = dm.aggregate(session, market, wanted, today=date.fromisoformat(meta["as_of"]))
            cases = []
            for case in meta["cases"]:
                if case["slug"] not in wanted:
                    continue
                actual = {key: (value or {}).get("label") for key, value in result["figures"].get(case["slug"],
                          {key: None for key in ("interest", *dm.KINDS)}).items()}
                cases.append({**case, "actual": actual, "passed": actual == case["expected"]})
            return {**result, "validation_cases": cases, "validation_as_of": meta["as_of"],
                    "synthetic_buyers": meta["synthetic_buyers"], "validation_label": meta["label"]}
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    os.environ["PROPCLUE_DEMO_MODE"] = "0"  # Only this standalone seeder; never the running app.
    path = fixture_path()
    if not path.exists():
        seed(path)
    result = aggregate_fixture()
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"synthetic_buyers": result["synthetic_buyers"], "cases": len(result["validation_cases"]),
                      "passed": sum(case["passed"] for case in result["validation_cases"]), "totals": result["totals"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
