"""Copies the club's Meta Ads results into the CMS database. Read-only towards Meta.

    python -m scripts.meta_sync                         # the last META_SYNC_DAYS days (28)
    python -m scripts.meta_sync --since 2026-01-01      # history, 30 days at a time
    python -m scripts.meta_sync --since 2026-01-01 --until 2026-03-31
    python -m scripts.meta_sync --check                 # test the connection only, store nothing

Runs every 3 hours under PM2 (`adclub-meta-sync` in deploy/pm2/ecosystem.config.js). Exits
quietly while Meta Ads is not set up. Prints counts and Meta's error kinds, never a token.
"""

import argparse
import sys
from datetime import date

import app.db.model_registry  # noqa: F401  (every table)
from app.core.config import settings
from app.modules.meta_ads import credentials, sync
from app.modules.meta_ads.client import MetaClient, MetaError
from app.modules.meta_ads.model import RunKind, RunStatus


def check() -> int:
    client = MetaClient()
    where = "the CMS (Integration Settings)" if credentials.load().source == credentials.CMS else "the server's settings file"
    try:
        account = client.get(client.account, {"fields": "name,currency,timezone_name,account_status"})
        token = client.debug_token()
    except MetaError as error:
        print(f"Not connected: {error.message}")
        return 1
    print(f"Connected to {account.get('name', '')} ({client.account}), {account.get('currency', '')}, {account.get('timezone_name', '')}, with the details in {where}.")
    print(f"API version {settings.META_API_VERSION}.")
    if token is None:
        print("Token scopes not checked: no app ID and app secret are set.")
    else:
        scopes = token.get("scopes") or []
        print(f"Token scopes: {', '.join(scopes) or 'none'}. Expires: {'never' if token.get('expires_at') == 0 else token.get('expires_at')}.")
        if "ads_management" in scopes:
            print("Warning: the token can change ads. A token with ads_read only is enough.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", type=date.fromisoformat, help="first day, YYYY-MM-DD, in the ad account's time zone")
    parser.add_argument("--until", type=date.fromisoformat, help="last day (default today)")
    parser.add_argument("--check", action="store_true", help="test the connection, store nothing")
    args = parser.parse_args()

    if not credentials.current().meta_configured:
        print("Meta Ads is not set up (in the settings file or in Integration Settings). Nothing to do.")
        return 0
    if args.check:
        return check()
    try:
        if args.since:
            until = args.until or sync.account_today(None)
            run = sync.sync(RunKind.BACKFILL, args.since, until)
        else:
            run = sync.sync(RunKind.SCHEDULED)
    except sync.AlreadyRunning:
        print("Another sync is running. Nothing done.")
        return 0
    print(f"Sync {run.id}: {run.status}, {run.date_from} to {run.date_to}, {run.rows} rows.{' ' + run.message if run.message else ''}")
    return 0 if run.status == RunStatus.SUCCEEDED else 1


if __name__ == "__main__":
    sys.exit(main())
