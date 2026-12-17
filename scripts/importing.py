"""Shared by the scripts that bring the website's built-in pages into the CMS."""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import Any, NamedTuple

from PIL import Image
from sqlalchemy.orm import Session

import app.db.model_registry  # noqa: F401
from app.db.session import SessionLocal
from app.modules.auth.service import AuthenticatedUser
from app.modules.content import service
from app.modules.content.pages import PAGES
from app.modules.content.registry import RECORD_SEPARATOR, ContentInvalid
from app.modules.content.service import Conflict, PrivateMedia
from app.modules.media import service as media
from app.modules.media.files import RejectedFile
from app.modules.media.model import MediaAsset
from app.modules.media.schemas import MediaUpdate
from app.modules.users.model import User


# Not a person: history and audit entries of an import have no user.
IMPORTER = AuthenticatedUser(user=User(full_name=""), session_id=0, roles=frozenset(), permissions=frozenset())


class ImportFailed(Exception):
    pass


class Picture(NamedTuple):
    """A file in the folder of images that the import is given."""

    file: str
    title: str
    alt: str = ""


def _picture(value: dict[str, Any]) -> Any:
    return Picture(value["picture"], value["title"], value["alt"]) if "picture" in value and "alt" in value else value


def load_content(slug: str) -> dict[str, dict[str, Any]]:
    """The sections and records in `<slug>_content.json`. Records are listed there in the
    order of the website."""
    path = Path(__file__).with_name(f"{slug}_content.json")
    content = json.loads(path.read_text(encoding="utf-8"), object_hook=_picture)
    page = PAGES[slug]
    return content["sections"] | {
        page.collection(name).record_key(record_id): data
        for name, records in content["records"].items()
        for record_id, data in records.items()
    }


def _pictures(value: Any) -> list[Picture]:
    if isinstance(value, Picture):
        return [value]
    children = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return [picture for child in children for picture in _pictures(child)]


def _with_ids(value: Any, ids: dict[Picture, int]) -> Any:
    if isinstance(value, Picture):
        return ids[value]
    if isinstance(value, dict):
        return {key: _with_ids(child, ids) for key, child in value.items()}
    return [_with_ids(child, ids) for child in value] if isinstance(value, list) else value


def _read(path: Path) -> bytes:
    """The library takes no WebP, so those files become PNG, pixel for pixel."""
    data = path.read_bytes()
    if path.suffix != ".webp":
        return data
    out = BytesIO()
    with Image.open(BytesIO(data)) as image:
        image.load()
        image.info = {}
        image.save(out, "PNG", optimize=True)
    return out.getvalue()


def _store(db: Session, picture: Picture, data: bytes) -> int:
    # JPEG photographs stay JPEG and PDFs stay PDF; every other picture was read as PNG.
    suffix = Path(picture.file).suffix.lower()
    kind = {".jpg": ".jpg", ".jpeg": ".jpg", ".pdf": ".pdf"}.get(suffix, ".png")
    name = Path(picture.file).with_suffix(kind).name
    mime = {".jpg": "image/jpeg", ".pdf": "application/pdf"}[kind] if kind != ".png" else "image/png"
    try:
        item = media.upload(db, IMPORTER, name, mime, data, is_public=True)
        asset = db.get(MediaAsset, item.id)
    except media.DuplicateFile as duplicate:
        asset = db.get(MediaAsset, duplicate.existing_id)
        if asset.uploaded_by is not None or asset.alt or asset.title != Path(name).stem:
            return asset.id  # somebody else's, or complete: its title and alt text stay
    except RejectedFile as error:
        raise ImportFailed(f"{picture.file}: {error}") from error
    media.update_details(db, IMPORTER, asset, MediaUpdate(title=picture.title, alt=picture.alt))
    return asset.id


def import_page(
    db: Session, slug: str, built_in: dict[str, dict[str, Any]], images: Path
) -> tuple[list[str], list[str]]:
    """Returns the keys of the sections and records that were imported and of those left
    alone. Either everything untouched is imported, or nothing."""

    page = PAGES[slug]
    touched = service.touched_sections(db, page)
    contents = {key: data for key, data in built_in.items() if key not in touched}

    files: dict[Picture, bytes] = {}
    for picture in _pictures(list(contents.values())):
        try:
            files[picture] = _read(images / picture.file)
        except OSError as error:
            raise ImportFailed(f"{images / picture.file} could not be read: {error}") from error
    ids = {picture: _store(db, picture, data) for picture, data in files.items()}

    try:
        service.seed(db, IMPORTER, page, _with_ids(contents, ids))
    except Conflict as error:
        raise ImportFailed(f"“{error.section.label}” was edited during the import. Run it again.") from error
    except PrivateMedia as error:
        names = ", ".join(f"“{item.title}”" for item in error.files)
        raise ImportFailed(f"Make these files public in the Media Library, then run this again: {names}") from error
    except ContentInvalid as error:
        raise ImportFailed(f"The built-in content does not fit the fields: {error.errors}") from error
    return list(contents), sorted(touched & built_in.keys())


def _list(keys: list[str]) -> str:
    """Names the sections and counts the records: "legacy, journey, 45 presidents"."""
    records = Counter(key.partition(RECORD_SEPARATOR)[0] for key in keys if RECORD_SEPARATOR in key)
    return ", ".join([k for k in keys if RECORD_SEPARATOR not in k] + [f"{n} {name}" for name, n in records.items()])


def run(import_content: Callable[[Session, Path], tuple[list[str], list[str]]], description: str, folder: str) -> None:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--images", type=Path, required=True, help=folder)
    images = parser.parse_args().images
    with SessionLocal() as db:
        try:
            imported, kept = import_content(db, images)
        except ImportFailed as error:
            sys.exit(f"Nothing was published. {error}")
    print(f"Imported and published: {_list(imported) or 'nothing'}")
    print(f"Already in the CMS, left alone: {_list(kept) or 'none'}")
