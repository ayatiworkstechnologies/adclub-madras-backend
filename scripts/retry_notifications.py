"""Tries again the staff emails about enquiries that could not be sent.

    python -m scripts.retry_notifications           # send what is due
    python -m scripts.retry_notifications --list    # only show what is due, send nothing

Runs every 15 minutes under PM2 (`adclub-notify-retry` in deploy/pm2/ecosystem.config.js). An
email is due when it failed, or never ran, and has had fewer than 5 attempts. Each one is sent
at most once, even when this runs at the same moment as a new enquiry's own attempt.
Prints enquiry numbers and outcomes only, never personal details.
"""

import argparse
import sys

import app.db.model_registry  # noqa: F401  (every table, so an enquiry can be saved outside the API)
from app.db.session import SessionLocal
from app.modules.auth.service import utc_now
from app.modules.enquiries import notify


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--list", action="store_true", help="show what is due, send nothing")
    args = parser.parse_args()

    with SessionLocal() as db:
        ids = notify.due(db, utc_now())
    if not ids:
        print("No enquiry emails are due.")
        return 0
    if args.list:
        print("Due:", ", ".join(map(str, ids)))
        return 0
    failed = 0
    for enquiry_id in ids:
        outcome = notify.send(enquiry_id)
        print(f"Enquiry {enquiry_id}: {outcome or 'skipped'}")
        failed += outcome == notify.NotifyStatus.FAILED
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
