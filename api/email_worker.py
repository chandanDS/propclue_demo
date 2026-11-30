"""Run `python -m api.email_worker` separately from uvicorn; no mail is sent on import."""
import argparse
import json
import logging
import os
import time

import httpx

import transactional_email as mail
from database import SessionLocal


def check_domain():
    """Read provider DNS status. Requires a domain-management key, never prints it."""
    key = os.environ.get("RESEND_ADMIN_API_KEY") or os.environ.get("RESEND_API_KEY")
    domain_id = os.environ.get("RESEND_DOMAIN_ID", "")
    if not key or not domain_id or not all(c.isalnum() or c == "-" for c in domain_id):
        raise SystemExit("Set RESEND_ADMIN_API_KEY and RESEND_DOMAIN_ID to check SPF/DKIM.")
    try:
        response = httpx.get("https://api.resend.com/domains/" + domain_id,
            headers={"Authorization": "Bearer " + key}, timeout=20)
        if response.status_code != 200:
            raise SystemExit("Domain lookup failed (HTTP " + str(response.status_code) + "). Check the domain-management key.")
        data = response.json()
    except (httpx.HTTPError, ValueError):
        raise SystemExit("Domain lookup is unavailable. Try again later.") from None
    expected = os.getenv("PROPCLUE_EMAIL_DOMAIN", "mail.propftx.com")
    records = [r for r in data.get("records", []) if r.get("record") in ("SPF", "DKIM")]
    ready = data.get("name") == expected and data.get("status") == "verified" and all(
        any(r.get("record") == kind and r.get("status") == "verified" for r in records) for kind in ("SPF", "DKIM")) \
        and all(r.get("status") == "verified" for r in records)
    print(json.dumps({"domain": data.get("name"), "verified": ready, "records": records}, indent=2))
    if not ready:
        raise SystemExit("SPF/DKIM verification is incomplete. Do not enable email delivery yet.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="Process one batch and exit")
    parser.add_argument("--check-domain", action="store_true", help="Read SPF/DKIM verification status from Resend")
    args = parser.parse_args()
    if args.check_domain:
        check_domain()
        return
    logging.basicConfig(level=logging.INFO)
    from .deps import ensure_tables
    ensure_tables()
    while True:
        try:
            count = mail.deliver_batch(SessionLocal)
            if count:
                logging.info("Processed %s queued email jobs", count)
        except mail.DeliveryError as error:
            logging.warning("Email delivery paused: %s", error.code)
            if args.once:
                raise SystemExit(1)
        except Exception:
            logging.error("Email worker could not process the queue; retrying later")
        if args.once:
            return
        time.sleep(30)


if __name__ == "__main__":
    main()
