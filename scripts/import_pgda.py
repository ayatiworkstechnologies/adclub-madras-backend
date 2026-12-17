"""Puts the website's built-in PGDA content and its photographs into the CMS, published:
ten sections, the programme highlights, curriculum modules and mentors. Run it once, before
CMS_ENABLED is turned on for the website. Safe to run repeatedly: anything that was ever
saved is left alone, also when it has been unpublished or deleted.

    python -m scripts.import_pgda --images ../adclub-madras-frontend/public/images/pgda
"""

from pathlib import Path

from sqlalchemy.orm import Session

from scripts.importing import import_page, run
from scripts.pgda_content import PGDA


def import_pgda(db: Session, images: Path) -> tuple[list[str], list[str]]:
    return import_page(db, "pgda", PGDA, images)


if __name__ == "__main__":
    run(import_pgda, "Import the built-in PGDA content into the CMS", "the website's public/images/pgda folder")
