"""Separate delivery/scheduling worker. No provider calls run in API request handlers."""
import argparse
import logging
import time

import care_delivery
from database import SessionLocal


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    from .deps import ensure_tables
    ensure_tables()
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            count = care_delivery.run_batch(SessionLocal)
            if count:
                logging.info("Processed %s customer-care jobs", count)
        except Exception:
            # Provider responses and buyer addresses/phone numbers must not enter logs.
            logging.error("Customer-care worker could not finish this batch; inspect job states.")
            if args.once:
                raise SystemExit(1)
        if args.once:
            return
        time.sleep(30)


if __name__ == "__main__":
    main()
