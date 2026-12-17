"""Puts the website's built-in homepage content and its images into the CMS, published.
Run it once, before CMS_ENABLED is turned on for the website. Safe to run repeatedly: a
section that anybody has ever saved is left alone, also when it is unpublished now.

    python -m scripts.import_homepage --images ../adclub-madras-frontend/public/images/home
"""

from pathlib import Path

from sqlalchemy.orm import Session

from scripts.homepage_content import HOMEPAGE
from scripts.importing import import_page, run


def import_homepage(db: Session, images: Path) -> tuple[list[str], list[str]]:
    return import_page(db, "homepage", HOMEPAGE, images)


if __name__ == "__main__":
    run(import_homepage, "Import the built-in homepage content into the CMS", "the website's public/images/home folder")
