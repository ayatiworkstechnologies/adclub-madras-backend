"""Puts the website's built-in membership page and its artwork into the CMS, published: the
banner, introduction, benefits, fees and SEO. Run it before CMS_ENABLED is turned on. Safe to
run repeatedly: a section that was ever saved is left alone, also when it was unpublished.

    python -m scripts.import_membership --images ../adclub-madras-frontend/public/images/membership
"""

from pathlib import Path

from sqlalchemy.orm import Session

from scripts.importing import import_page, load_content, run


def import_membership(db: Session, images: Path) -> tuple[list[str], list[str]]:
    return import_page(db, "membership", load_content("membership"), images)


if __name__ == "__main__":
    run(import_membership, "Import the built-in membership page into the CMS", "the website's public/images/membership folder")
