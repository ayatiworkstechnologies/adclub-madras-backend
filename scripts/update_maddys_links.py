"""MADDYS is not part of this release, and `/maddys` now only redirects to the events calendar.
This finds links to it in CMS content and, after review, replaces them:

* a link on the events page itself (a programme name) is removed, so the name is plain text;
* any other link, such as the homepage MADDYS button, goes to `/events`;
* a button still labelled "Explore MADDYS" now reads "Explore Events", as it leads there.

    python -m scripts.update_maddys_links            # shows what would change; writes nothing
    python -m scripts.update_maddys_links --apply    # saves the changes as drafts

Applied changes are drafts: a publisher reviews and publishes them in the admin. A section
with unpublished changes by a person is skipped and listed, so nobody's work is mixed in; a
draft this script saved earlier is updated.
"""

import argparse
from typing import Any

from app.db.session import SessionLocal
from app.modules.content import service
from app.modules.content.model import ContentRevision
from app.modules.content.pages import PAGES
from scripts.importing import IMPORTER

OLD = "/maddys"
OLD_LABEL = "explore maddys"
NEW_LABEL = "Explore Events"


def _replace(value: Any, new: str, path: tuple, found: list) -> Any:
    if isinstance(value, dict):
        return {k: _replace(v, new, (*path, k), found) for k, v in value.items()}
    if isinstance(value, list):
        return [_replace(v, new, (*path, i), found) for i, v in enumerate(value)]
    if isinstance(value, str) and value.rstrip("/") == OLD:
        found.append(path)
        return new
    if isinstance(value, str) and value.strip().lower() == OLD_LABEL:
        found.append(path)
        return NEW_LABEL
    return value


def plan(db) -> tuple[list[tuple[str, str, int, dict, list]], list[str]]:
    """Changes as (page, section, version, new data, paths), and sections skipped."""
    changes, skipped = [], []
    for page in PAGES.values():
        new = "" if page.slug == "events" else "/events"
        for (_, key), row in service._rows(db, [page.slug]).items():
            if not row.draft_revision_id:
                continue
            found: list = []
            data = _replace(db.get(ContentRevision, row.draft_revision_id).data, new, (), found)
            if not found:
                continue
            draft_by = db.get(ContentRevision, row.draft_revision_id).created_by
            if row.draft_revision_id != row.published_revision_id and draft_by is not None:
                skipped.append(f"{page.slug}/{key}")
                continue
            changes.append((page.slug, key, row.version, data, found))
    return changes, skipped


def main() -> None:
    parser = argparse.ArgumentParser(description="Replace links to /maddys, and their labels, in CMS content")
    parser.add_argument("--apply", action="store_true", help="save the changes as drafts for review")
    args = parser.parse_args()
    with SessionLocal() as db:
        changes, skipped = plan(db)
        for slug, key, _, _, paths in changes:
            target = "no link" if slug == "events" else "/events"
            for path in paths:
                change = f"label -> {NEW_LABEL}" if path[-1] in ("button_label", "label") else f"{OLD} -> {target}"
                print(f"{slug}/{key} {'.'.join(map(str, path))}: {change}")
        for name in skipped:
            print(f"Skipped, it has unpublished changes: {name}")
        if not args.apply:
            print(f"{len(changes)} sections would change. Run with --apply to save them as drafts.")
            return
        for slug, key, version, data, _ in changes:
            page = PAGES[slug]
            service.save_draft(db, IMPORTER, page, page.section(key), version, data)
        print(f"Saved {len(changes)} drafts. Publish them in the admin after review.")


if __name__ == "__main__":
    main()
