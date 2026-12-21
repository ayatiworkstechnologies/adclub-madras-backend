"""Corrects imported content for the launch, and publishes it:

* the homepage says "New events coming soon" when no event is coming up;
* links to MADDYS, which is not part of this release, are gone (see update_maddys_links.py);
* the events page no longer links to the AdTalks and Sparks pages while these are unpublished.

    python -m scripts.launch_corrections            # shows what would change; writes nothing
    python -m scripts.launch_corrections --apply    # saves and publishes the changes

Only sections nobody has edited are changed. A section with an administrator's edit is listed
and left alone. Safe to run repeatedly.
"""

import argparse
import copy
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.modules.content import service, site
from app.modules.content.model import ContentRevision, ContentSection
from app.modules.content.pages import PAGES
from scripts.importing import IMPORTER
from scripts.update_maddys_links import _replace

OLD_MESSAGE = "New talks and sessions are being scheduled. See the full calendar for what’s coming up."
NEW_MESSAGE = "New events coming soon"
PROGRAMMES = "/programmes/"


def _unpublished_programmes(db: Session) -> set[str]:
    live = set(
        db.scalars(select(ContentSection.page_slug).where(ContentSection.published_revision_id.is_not(None)).distinct())
    )
    return {page.path for page in PAGES.values() if page.path and page.path.startswith(PROGRAMMES) and page.slug not in live}


def _correct(slug: str, key: str, data: dict[str, Any], missing: set[str]) -> dict[str, Any]:
    data = _replace(copy.deepcopy(data), "" if slug == "events" else "/events", (), [])
    if (slug, key) == ("homepage", "upcoming-events") and data["empty_message"] == OLD_MESSAGE:
        data["empty_message"] = NEW_MESSAGE
    if (slug, key) == ("events", "pillars"):
        for pillar in data["pillars"]:
            for programme in pillar["programmes"]:
                if programme["link"] in missing:
                    programme["link"] = ""
    return data


def plan(db: Session) -> tuple[list[tuple[str, str, int, dict[str, Any]]], list[str]]:
    """Changes as (page, section, version, data), and the sections an administrator edited."""
    missing, changes, skipped = _unpublished_programmes(db), [], []
    for slug, key in (("homepage", "maddys"), ("homepage", "upcoming-events"), ("events", "pillars")):
        row = db.scalar(select(ContentSection).where(ContentSection.page_slug == slug, ContentSection.section_key == key))
        if row is None or row.published_revision_id is None:
            continue  # not on the website
        published = db.get(ContentRevision, row.published_revision_id).data
        data = _correct(slug, key, db.get(ContentRevision, row.draft_revision_id).data, missing)
        if data == published:
            continue
        by_people = db.scalar(
            select(func.count()).where(ContentRevision.section_id == row.id, ContentRevision.created_by.is_not(None))
        )
        if by_people:
            skipped.append(f"{slug}/{key}")
        else:
            changes.append((slug, key, row.version, data))
    return changes, skipped


def apply(db: Session, changes: list[tuple[str, str, int, dict[str, Any]]]) -> dict[str, bool | None]:
    """Publishes the changes and tells the website. Gives its answer for each page."""
    for slug, key, version, data in changes:
        page = PAGES[slug]
        row = db.scalar(select(ContentSection).where(ContentSection.page_slug == slug, ContentSection.section_key == key))
        if db.get(ContentRevision, row.draft_revision_id).data != data:
            service.save_draft(db, IMPORTER, page, page.section(key), version, data)
            db.refresh(row)
        service.publish(db, IMPORTER, page, {key: row.version})
    return {slug: site.refresh(PAGES[slug]) for slug in dict.fromkeys(change[0] for change in changes)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Correct imported content for the launch")
    parser.add_argument("--apply", action="store_true", help="save and publish the changes")
    args = parser.parse_args()
    with SessionLocal() as db:
        changes, skipped = plan(db)
        for slug, key, _, _ in changes:
            print(f"{'Publishing' if args.apply else 'Would publish'}: {slug}/{key}")
        for name in skipped:
            print(f"Left alone, an administrator edited it: {name}")
        if not changes:
            print("Nothing to correct.")
        elif args.apply:
            for slug, answer in apply(db, changes).items():
                print(f"Website refreshed for {slug}: {'yes' if answer else 'no'}")


if __name__ == "__main__":
    main()
