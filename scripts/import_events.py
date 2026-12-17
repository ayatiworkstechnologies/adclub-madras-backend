"""Puts the website's built-in events calendar into the CMS, published: the introduction,
the pillars and the 103 events of the archive with their posters. Run it once, before
CMS_ENABLED is turned on for the website. Safe to run repeatedly: anything that was ever
saved is left alone, also when it has been unpublished or deleted.

    python -m scripts.import_events --images ../adclub-madras-frontend/public/images/events/posters

`events_content.json` was made from the website's `src/data/events-archive.ts`. What did not
fit is listed under "report" there, and printed after every run.
"""

import json
from pathlib import Path

from sqlalchemy.orm import Session

from scripts.importing import import_page, load_content, run


CONTENT = Path(__file__).with_name("events_content.json")


def import_events(db: Session, images: Path) -> tuple[list[str], list[str]]:
    return import_page(db, "events", load_content("events"), images)


if __name__ == "__main__":
    run(import_events, "Import the built-in events calendar into the CMS", "the website's public/images/events/posters folder")
    for line in json.loads(CONTENT.read_text(encoding="utf-8"))["report"]:
        print(f"Note: {line}")
