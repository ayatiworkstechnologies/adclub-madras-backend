"""Puts the website's photo archive into the CMS: the gallery heading and its 50 albums, with
their photographs in the media library, published. Run it before CMS_ENABLED is turned on.

    python -m scripts.import_gallery --images ../adclub-madras-frontend/public/images/gallery/albums --dry-run
    python -m scripts.import_gallery --images ... --albums 8th-adclub-badminton-tournament-2023 --max-photos 100
    python -m scripts.import_gallery --images ...

* `--dry-run` only audits: albums, photographs, missing and duplicate files, the space they
  need, and what is already in the library and the CMS. Nothing is written.
* Files are deduplicated by checksum: a file already in the library is reused, never copied.
  The originals in the folder are only read.
* Albums are imported one by one, each published once all its files are in. `--max-photos`
  stops after that many new uploads; run it again to go on. An album that was ever saved in
  the CMS is left alone, also when it was unpublished or deleted.
* A photograph whose file is missing is left out of its album and reported. When a file is
  refused, its album is not published; fix the file and run again.
* Every step is appended to the log (`--log`), one JSON object per line.

`gallery_content.json` was made from the website's `src/data/gallery-archive.ts`; what did not
fit is listed under "report" there.
"""

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.modules.content import service
from app.modules.content.pages import PAGES
from app.modules.content.registry import ContentInvalid
from app.modules.content.service import Conflict, PrivateMedia
from app.modules.media.model import MediaAsset
from scripts.importing import IMPORTER, ImportFailed, Picture, _read, _store, load_content


PAGE = PAGES["gallery"]
CONTENT = Path(__file__).with_name("gallery_content.json")
SECTIONS = [section.key for section in PAGE.sections]
# Web copies (up to 2560px) and thumbnails, as a share of the originals. Measured on the archive.
DERIVED_SHARE = 0.6


class Log:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, event: str, **details: Any) -> None:
        if self.path:
            line = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "event": event, **details}
            with self.path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(line, ensure_ascii=False) + "\n")


def _album_pictures(data: dict[str, Any]) -> list[Picture]:
    return [p for p in (data["cover"], *data["photos"]) if isinstance(p, Picture)]


def _checksum(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def audit(db: Session, albums: dict[str, dict[str, Any]], images: Path) -> dict[str, Any]:
    """What the import would do. Reads every file once."""
    touched = service.touched_sections(db, PAGE)
    sums: dict[str, list[str]] = {}
    sizes: dict[str, int] = {}
    missing: list[str] = []
    size = 0
    for data in albums.values():
        for picture in _album_pictures(data):
            path = images / picture.file
            try:
                content = _read(path)
            except OSError:
                missing.append(picture.file)
                continue
            size += len(content)
            checksum = _checksum(content)
            sums.setdefault(checksum, []).append(picture.file)
            sizes[checksum] = len(content)
    known = set(db.scalars(select(MediaAsset.checksum).where(MediaAsset.checksum.in_(list(sums)))))
    new_bytes = sum(sizes[checksum] for checksum in sums if checksum not in known)
    return {
        "albums": len(albums),
        "albums_in_cms": sorted(key for key in albums if key in touched),
        "photographs": sum(len(data["photos"]) for data in albums.values()),
        "covers": sum(isinstance(data["cover"], Picture) for data in albums.values()),
        "files": sum(len(files) for files in sums.values()),
        "unique_files": len(sums),
        "duplicates": [files for files in sums.values() if len(files) > 1],
        "missing": missing,
        "already_in_library": len(known),
        "originals_mb": round(size / 2**20, 1),
        "new_storage_mb": round(new_bytes * (1 + DERIVED_SHARE) / 2**20, 1),
    }


def _seed(db: Session, contents: dict[str, dict[str, Any]], what: str) -> None:
    try:
        service.seed(db, IMPORTER, PAGE, contents)
    except Conflict as error:
        raise ImportFailed(f"{what} was edited during the import. Run it again.") from error
    except PrivateMedia as error:
        names = ", ".join(f"“{item.title}”" for item in error.files)
        raise ImportFailed(f"{what}: make these files public in the Media Library, then run this again: {names}") from error
    except ContentInvalid as error:
        raise ImportFailed(f"{what} does not fit the fields: {error.errors}") from error


class Budget:
    """New uploads left in this run."""

    def __init__(self, limit: int | None) -> None:
        self.left = limit

    @property
    def spent(self) -> bool:
        return self.left is not None and self.left <= 0

    def use(self) -> None:
        if self.left is not None:
            self.left -= 1


def import_album(db: Session, key: str, data: dict[str, Any], images: Path, log: Log, budget: Budget) -> str:
    """Returns "imported", "stopped" (out of budget, resumes next run) or "refused"."""
    ids: dict[Picture, int] = {}
    for picture in _album_pictures(data):
        try:
            content = _read(images / picture.file)
        except OSError:
            log("missing", album=key, file=picture.file)
            continue
        new = db.scalar(select(MediaAsset.id).where(MediaAsset.checksum == _checksum(content))) is None
        if new and budget.spent:
            log("stopped", album=key, reason="--max-photos reached")
            return "stopped"
        try:
            ids[picture] = _store(db, picture, content)
        except ImportFailed as error:
            db.rollback()
            log("refused", album=key, file=picture.file, error=str(error))
            return "refused"
        if new:
            budget.use()
        log("uploaded" if new else "reused", album=key, file=picture.file, media_id=ids[picture])

    photos, seen = [], set()
    for picture in data["photos"]:
        media_id = ids.get(picture)
        if media_id is None:
            continue
        if media_id in seen:
            log("duplicate", album=key, file=picture.file, media_id=media_id)
            continue
        seen.add(media_id)
        photos.append(media_id)
    cover = ids.get(data["cover"]) if isinstance(data["cover"], Picture) else None
    _seed(db, {key: {**data, "cover": cover, "photos": photos}}, f"Album “{data['title']}”")
    log("published", album=key, photos=len(photos), cover=cover)
    return "imported"


def _chosen(key: str, data: dict[str, Any], only: set[str]) -> bool:
    return bool({key, key.partition("~")[2], data["slug"]} & only)


def import_gallery(
    db: Session, images: Path, *, only: set[str] | None = None, max_photos: int | None = None, log: Log | None = None
) -> dict[str, list[str]]:
    log = log or Log(None)
    content = load_content("gallery")
    touched = service.touched_sections(db, PAGE)
    result: dict[str, list[str]] = {"imported": [], "kept": [], "stopped": [], "refused": []}

    sections = {key: content[key] for key in (*SECTIONS, "seo") if key in content and key not in touched}
    if sections:
        _seed(db, sections, "The gallery heading")
        log("published", sections=list(sections))
    budget = Budget(max_photos)
    for key, data in content.items():
        if key in sections or key in SECTIONS or key == "seo":
            continue
        if only and not _chosen(key, data, only):
            continue
        if key in touched:
            result["kept"].append(key)
            continue
        status = import_album(db, key, data, images, log, budget)
        result[status].append(key)
        if status == "stopped":
            break
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Import the photo archive into the gallery")
    parser.add_argument("--images", type=Path, required=True, help="the website's public/images/gallery/albums folder")
    parser.add_argument("--dry-run", action="store_true", help="audit only; write nothing")
    parser.add_argument("--albums", help="only these albums: web addresses or ids, comma-separated")
    parser.add_argument("--max-photos", type=int, help="stop after this many new uploads")
    parser.add_argument("--log", type=Path, default=settings.media_root.parent / "import-logs" / "gallery.jsonl")
    args = parser.parse_args()
    only = set(args.albums.split(",")) if args.albums else None

    with SessionLocal() as db:
        albums = {k: v for k, v in load_content("gallery").items() if k.startswith("albums~")}
        if only:
            albums = {k: v for k, v in albums.items() if _chosen(k, v, only)}
        found = audit(db, albums, args.images)
        print(f"Albums: {found['albums']} ({len(found['albums_in_cms'])} already in the CMS)")
        print(f"Photographs: {found['photographs']}, covers: {found['covers']}, files found: {found['files']} ({found['unique_files']} different)")
        print(f"Missing files: {len(found['missing'])}{': ' + ', '.join(found['missing'][:10]) if found['missing'] else ''}")
        print(f"Identical files: {sum(len(f) - 1 for f in found['duplicates'])} copies in {len(found['duplicates'])} groups (stored once)")
        print(f"Already in the media library: {found['already_in_library']}")
        print(f"Originals: {found['originals_mb']} MB. New storage needed: about {found['new_storage_mb']} MB")
        for line in json.loads(CONTENT.read_text(encoding="utf-8"))["report"]:
            print(f"Note: {line}")
        if args.dry_run:
            return

        log = Log(args.log)
        log("run", albums=sorted(only) if only else "all", max_photos=args.max_photos)
        try:
            result = import_gallery(db, args.images, only=only, max_photos=args.max_photos, log=log)
        except ImportFailed as error:
            log("failed", error=str(error))
            sys.exit(f"Stopped. {error}")
    print(f"Imported and published: {len(result['imported'])} albums")
    print(f"Already in the CMS, left alone: {len(result['kept'])}")
    if result["refused"]:
        print(f"Not published, a file was refused (see the log): {', '.join(result['refused'])}")
    if result["stopped"]:
        print("Stopped at --max-photos. Run it again to go on.")
    print(f"Log: {args.log}")


if __name__ == "__main__":
    main()
