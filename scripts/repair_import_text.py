"""Repairs text that an import stored with its characters garbled ("2026â€“27" for "2026–27"):
UTF-8 that was once read as Windows-1252.

    python -m scripts.repair_import_text            # shows what would change; writes nothing
    python -m scripts.repair_import_text --apply

Only sections that nobody has touched since the import are repaired, and they are published
again as the import would have published them. Anything a person saved is listed and left
alone, to be corrected in the admin.
"""

import argparse
import re
from typing import Any

from sqlalchemy import select

from app.db.session import SessionLocal
from app.modules.content import service
from app.modules.content.model import ContentRevision
from app.modules.content.pages import PAGES
from scripts.importing import IMPORTER

# A lead byte of a UTF-8 sequence followed by its continuation bytes, all read as Windows-1252
_CONTINUATION = "".join(sorted({bytes([b]).decode("cp1252", "ignore") for b in range(0x80, 0xC0)} - {""}))
GARBLED = re.compile(f"[\u00c2-\u00f4][{re.escape(_CONTINUATION)}]{{1,3}}")


def repaired(text: str) -> str:
    def one(match: re.Match) -> str:
        try:
            return match.group().encode("cp1252").decode("utf-8")
        except UnicodeError:
            return match.group()

    return GARBLED.sub(one, text)


def _repair(value: Any, path: tuple, found: list) -> Any:
    if isinstance(value, dict):
        return {k: _repair(v, (*path, k), found) for k, v in value.items()}
    if isinstance(value, list):
        return [_repair(v, (*path, i), found) for i, v in enumerate(value)]
    if isinstance(value, str) and (fixed := repaired(value)) != value:
        found.append((path, value, fixed))
        return fixed
    return value


def plan(db) -> tuple[list[tuple[str, str, int, dict, list]], list[str]]:
    """Changes as (page, section, version, new data, findings), and sections left alone."""
    changes, left = [], []
    for page in PAGES.values():
        for (_, key), row in service._rows(db, [page.slug]).items():
            if not row.draft_revision_id:
                continue
            found: list = []
            data = _repair(db.get(ContentRevision, row.draft_revision_id).data, (), found)
            if not found:
                continue
            authors = set(db.scalars(select(ContentRevision.created_by).where(ContentRevision.section_id == row.id)))
            if authors != {None} or row.draft_revision_id != row.published_revision_id:
                left.append(f"{page.slug}/{key}")
                continue
            changes.append((page.slug, key, row.version, data, found))
    return changes, left


def main() -> None:
    parser = argparse.ArgumentParser(description="Repair garbled characters left by an import")
    parser.add_argument("--apply", action="store_true", help="repair and publish the untouched sections")
    args = parser.parse_args()
    with SessionLocal() as db:
        changes, left = plan(db)
        for slug, key, _, _, found in changes:
            for path, old, new in found:
                print(f"{slug}/{key} {'.'.join(map(str, path))}: {old!a} -> {new!a}")
        for name in left:
            print(f"Left alone, a person has worked on it: {name}")
        if not args.apply:
            print(f"{len(changes)} sections would be repaired. Run with --apply to repair them.")
            return
        for slug, key, version, data, _ in changes:
            page = PAGES[slug]
            saved = service.save_draft(db, IMPORTER, page, page.section(key), version, data)
            service.publish(db, IMPORTER, page, {key: saved.version})
        print(f"Repaired and published {len(changes)} sections.")


if __name__ == "__main__":
    main()
