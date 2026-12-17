"""Puts the website's built-in About Us content and its photographs into the CMS, published:
six sections, the milestones, past presidents and committee years. Run it once, before
CMS_ENABLED is turned on for the website. Safe to run repeatedly: anything that was ever
saved is left alone, also when it has been unpublished or deleted.

    python -m scripts.import_about --images ../adclub-madras-frontend/public/images/about
"""

from pathlib import Path

from sqlalchemy.orm import Session

from scripts.about_content import ABOUT
from scripts.importing import import_page, run


def import_about(db: Session, images: Path) -> tuple[list[str], list[str]]:
    return import_page(db, "about", ABOUT, images)


if __name__ == "__main__":
    run(import_about, "Import the built-in About Us content into the CMS", "the website's public/images/about folder")
