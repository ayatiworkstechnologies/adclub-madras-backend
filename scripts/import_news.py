"""Puts the website's built-in Careers, Press Release and Headline content into the CMS,
published: their copy and SEO, the 58 press articles, and the newsletter issues with their
PDFs. There are no job listings to import. Run it before CMS_ENABLED is turned on. Safe to
run repeatedly: anything that was ever saved is left alone, also when it was deleted.

    python -m scripts.import_news --images ../adclub-madras-frontend/public/pdfs
"""

from pathlib import Path

from sqlalchemy.orm import Session

from scripts.importing import import_page, load_content, run


def import_news(db: Session, files: Path) -> tuple[list[str], list[str]]:
    imported: list[str] = []
    kept: list[str] = []
    for slug in ("careers", "press", "headline"):
        done, left = import_page(db, slug, load_content(slug), files)
        imported += [f"{slug}/{key}" for key in done]
        kept += [f"{slug}/{key}" for key in left]
    return imported, kept


if __name__ == "__main__":
    run(import_news, "Import the built-in Careers, Press Release and Headline content into the CMS", "the website's public/pdfs folder")
