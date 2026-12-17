"""Checks every saved version of every CMS section and record against the current fields:
drafts, published versions and history. Run it after tightening a field's rules, and before
deploying such a change. It only reads.

    python -m scripts.check_content

Nothing is lost when a value no longer fits: the editor shows it as it was, marked, and it
must be fixed before the next save or publish. A published version that no longer fits makes
the website keep its last good copy, so fix those first. Exits with 1 when any is found.
"""

import sys
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.modules.content.model import ContentRevision, ContentSection
from app.modules.content.pages import PAGES
from app.modules.content.registry import ContentInvalid


@dataclass(frozen=True)
class Finding:
    page: str
    section: str
    revision: int
    state: str  # "published", "draft" or "history"
    errors: list


def check(db: Session) -> list[Finding]:
    findings: list[Finding] = []
    rows = db.scalars(select(ContentSection).where(ContentSection.page_slug.in_(list(PAGES)))).all()
    for row in rows:
        page = PAGES[row.page_slug]
        section = page.section(row.section_key)
        if section is None:
            continue  # a section that is no longer on the page
        for revision in db.scalars(select(ContentRevision).where(ContentRevision.section_id == row.id).order_by(ContentRevision.number)):
            state = "published" if revision.id == row.published_revision_id else "draft" if revision.id == row.draft_revision_id else "history"
            try:
                section.validate(revision.data, publishing=state == "published")
            except ContentInvalid as error:
                findings.append(Finding(row.page_slug, row.section_key, revision.number, state, error.errors))
    return findings


def main() -> None:
    with SessionLocal() as db:
        findings = check(db)
    for f in findings:
        problems = "; ".join(f"{'.'.join(map(str, path))}: {message}" for path, message in f.errors)
        print(f"{f.page}/{f.section} version {f.revision} ({f.state}): {problems}")
    current = [f for f in findings if f.state != "history"]
    print(f"{len(findings)} saved versions do not fit the current fields; {len(current)} of them are drafts or published.")
    sys.exit(1 if current else 0)


if __name__ == "__main__":
    main()
