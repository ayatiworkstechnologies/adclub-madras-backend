"""Puts the website's built-in site settings and policy pages into the CMS, published: club
identity, menu, footer, contact details, social links, default SEO, and the Privacy Policy,
Terms & Conditions, and Refund and Cancellation. Run it before CMS_ENABLED is turned on. Safe
to run repeatedly: a section that was ever saved is left alone, also when it was unpublished.

    python -m scripts.import_settings --images ../adclub-madras-frontend/public/images
"""

from pathlib import Path

from sqlalchemy.orm import Session

from scripts.importing import import_page, load_content, run


def import_settings(db: Session, images: Path) -> tuple[list[str], list[str]]:
    imported: list[str] = []
    kept: list[str] = []
    for slug in ("settings", "legal"):
        done, left = import_page(db, slug, load_content(slug), images)
        imported += [f"{slug}/{key}" for key in done]
        kept += [f"{slug}/{key}" for key in left]
    return imported, kept


if __name__ == "__main__":
    run(import_settings, "Import the built-in site settings and policy pages into the CMS", "the website's public/images folder (no pictures are needed)")
