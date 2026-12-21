import hashlib
import logging
import uuid
from enum import StrEnum
from pathlib import PurePosixPath

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.audit.service import record
from app.modules.auth.service import AuthenticatedUser, utc_now
from app.modules.media.files import RejectedFile, check_file, clean_name
from app.modules.media.model import MediaAsset, MediaKind
from app.modules.media.references import find_usages
from app.modules.media.schemas import MediaDetail, MediaItem, MediaPage, MediaSort, MediaUpdate, MediaUsage
from app.modules.media.storage import get_storage
from app.modules.users.model import User


logger = logging.getLogger(__name__)


IMAGE_EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}


class Variant(StrEnum):
    """`web` is the file the site uses: the optimised image, or the PDF itself. `share` is the
    image for link previews: the web copy of a PNG or JPEG, a JPEG made for each WebP."""

    ORIGINAL = "original"
    WEB = "web"
    THUMB = "thumb"
    SHARE = "share"


class DuplicateFile(RejectedFile):

    def __init__(self, existing: MediaAsset) -> None:
        super().__init__(f"This file is already in the library as “{existing.title}”.")
        self.existing_id = existing.id


class AssetInUse(Exception):

    def __init__(self, usages: list[MediaUsage]) -> None:
        self.usages = usages


# --- Files -----------------------------------------------------------------

def storage_key(asset: MediaAsset, variant: Variant) -> str | None:
    """None when the asset has no such variant."""
    base = f"{asset.folder}/{asset.public_id}"
    if asset.kind == MediaKind.DOCUMENT:
        return None if variant in (Variant.THUMB, Variant.SHARE) else f"{base}.pdf"
    extension = IMAGE_EXTENSIONS[asset.mime_type]
    if variant == Variant.SHARE:
        return f"{base}_share.jpg" if asset.mime_type == "image/webp" else storage_key(asset, Variant.WEB)
    return f"{base}.{extension}" if variant == Variant.ORIGINAL else f"{base}_{variant}.{extension}"


def _all_keys(asset: MediaAsset) -> set[str]:
    return {key for variant in Variant if (key := storage_key(asset, variant))}


def _delete_files(asset: MediaAsset) -> None:
    """Best effort: a file left behind is unreachable without its database row."""
    for key in _all_keys(asset):
        try:
            get_storage().delete(key)
        except OSError:
            logger.exception("Media file could not be removed (key=%s)", key)


# --- Presentation ----------------------------------------------------------

def _present(asset: MediaAsset, uploader: str | None) -> dict:
    admin = f"{settings.API_V1_PREFIX}/admin/media/{asset.id}/files"
    return {
        **{
            field: getattr(asset, field)
            for field in (
                "id", "kind", "title", "alt", "original_name", "mime_type", "size_bytes", "width", "height",
                "web_width", "web_height", "web_size_bytes", "is_public", "created_at", "updated_at",
            )
        },
        "uploaded_by": uploader,
        "preview_url": f"{admin}/{Variant.WEB}",
        "thumb_url": f"{admin}/{Variant.THUMB}" if asset.kind == MediaKind.IMAGE else None,
        "original_url": f"{admin}/{Variant.ORIGINAL}",
        "public_url": public_url(asset),
    }


def public_url(asset: MediaAsset, variant: Variant | None = None) -> str | None:
    """Address for the website (its web-sized copy, or `variant`), or None while the asset is private."""
    return f"{settings.API_V1_PREFIX}/media/{asset.public_id}/{variant or Variant.WEB}" if asset.is_public else None


def describe(db: Session, asset: MediaAsset) -> MediaDetail:
    uploader = db.scalar(select(User.full_name).where(User.id == asset.uploaded_by))
    return MediaDetail(
        **_present(asset, uploader), checksum=asset.checksum, usages=find_usages(db, asset.id)
    )


# --- Reading ---------------------------------------------------------------

_ORDER = {
    MediaSort.NEWEST: (MediaAsset.created_at.desc(), MediaAsset.id.desc()),
    MediaSort.OLDEST: (MediaAsset.created_at, MediaAsset.id),
    MediaSort.NAME: (MediaAsset.title, MediaAsset.id),
    MediaSort.LARGEST: (MediaAsset.size_bytes.desc(), MediaAsset.id.desc()),
}


def list_assets(
    db: Session,
    page: int,
    page_size: int,
    search: str = "",
    kind: MediaKind | None = None,
    is_public: bool | None = None,
    sort: MediaSort = MediaSort.NEWEST,
) -> MediaPage:

    conditions = []
    if search := search.strip():
        conditions.append(
            or_(
                *(
                    column.contains(search, autoescape=True)
                    for column in (MediaAsset.title, MediaAsset.original_name, MediaAsset.alt)
                )
            )
        )
    if kind is not None:
        conditions.append(MediaAsset.kind == kind)
    if is_public is not None:
        conditions.append(MediaAsset.is_public.is_(is_public))

    rows = db.execute(
        select(MediaAsset, User.full_name)
        .outerjoin(User, User.id == MediaAsset.uploaded_by)
        .where(*conditions)
        .order_by(*_ORDER[sort])
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    return MediaPage(
        items=[MediaItem(**_present(asset, uploader)) for asset, uploader in rows],
        total=db.scalar(select(func.count()).select_from(MediaAsset).where(*conditions)),
        page=page,
        page_size=page_size,
    )


def items_by_id(db: Session, ids: set[int]) -> dict[int, MediaItem]:
    """The assets that still exist, for showing content that refers to them."""
    rows = db.execute(
        select(MediaAsset, User.full_name)
        .outerjoin(User, User.id == MediaAsset.uploaded_by)
        .where(MediaAsset.id.in_(ids))
    )
    return {asset.id: MediaItem(**_present(asset, uploader)) for asset, uploader in rows}


def get_public_asset(db: Session, public_id: str) -> MediaAsset | None:
    return db.scalar(
        select(MediaAsset).where(MediaAsset.public_id == public_id, MediaAsset.is_public.is_(True))
    )


# --- Writing ---------------------------------------------------------------

def _find_duplicate(db: Session, checksum: str) -> MediaAsset | None:
    return db.scalar(select(MediaAsset).where(MediaAsset.checksum == checksum))


def upload(
    db: Session,
    identity: AuthenticatedUser,
    filename: str | None,
    declared_type: str | None,
    data: bytes,
    is_public: bool,
) -> MediaItem:
    """Checks and stores one file. Raises RejectedFile with a reason to show."""

    name = clean_name(filename)
    checksum = hashlib.sha256(data).hexdigest()
    if existing := _find_duplicate(db, checksum):
        raise DuplicateFile(existing)
    checked = check_file(name, declared_type, data)

    now = utc_now()
    image = checked.image
    asset = MediaAsset(
        public_id=uuid.uuid4().hex,
        folder=now.strftime("%Y/%m"),
        kind=checked.kind,
        title=PurePosixPath(name).stem or name,
        alt="",
        original_name=name,
        mime_type=checked.mime_type,
        size_bytes=len(data),
        checksum=checksum,
        width=image and image.width,
        height=image and image.height,
        web_width=image and image.web_width,
        web_height=image and image.web_height,
        web_size_bytes=image and len(image.web),
        is_public=is_public,
        uploaded_by=identity.user.id,
        created_at=now,
        updated_at=now,
    )
    contents = {Variant.ORIGINAL: data}
    if image:
        contents |= {Variant.WEB: image.web, Variant.THUMB: image.thumb}
        if image.share:
            contents[Variant.SHARE] = image.share

    # Files first: a row must never point at a file that is not there.
    try:
        for variant, content in contents.items():
            get_storage().save(storage_key(asset, variant), content)
        db.add(asset)
        db.flush()
        record(
            db, identity, "media.uploaded", "media", asset.id,
            {"title": asset.title, "original_name": name, "is_public": is_public},
        )
        db.commit()
    except IntegrityError:
        # The same file arrived twice at once and the other upload won.
        db.rollback()
        _delete_files(asset)
        if existing := _find_duplicate(db, checksum):
            raise DuplicateFile(existing) from None
        raise
    except Exception:
        db.rollback()
        _delete_files(asset)
        raise

    return MediaItem(**_present(asset, identity.user.full_name))


def update_details(db: Session, identity: AuthenticatedUser, asset: MediaAsset, update: MediaUpdate) -> None:
    changes = {
        field: [getattr(asset, field), value]
        for field, value in update.model_dump(exclude_unset=True).items()
        if getattr(asset, field) != value
    }
    if not changes:
        return
    for field, (_, value) in changes.items():
        setattr(asset, field, value)
    asset.updated_at = utc_now()
    record(db, identity, "media.updated", "media", asset.id, changes)
    db.commit()


def _refuse_if_used(db: Session, asset: MediaAsset) -> None:
    if usages := find_usages(db, asset.id):
        raise AssetInUse(usages)


def set_visibility(db: Session, identity: AuthenticatedUser, asset: MediaAsset, is_public: bool) -> None:
    # Publishing locks the same row, so a file cannot go private while a page using it goes live.
    db.commit()
    db.refresh(asset, with_for_update=True)
    if asset.is_public != is_public:
        if not is_public:
            _refuse_if_used(db, asset)
        mark_visibility(db, identity, asset, is_public)
    db.commit()


def mark_visibility(db: Session, identity: AuthenticatedUser, asset: MediaAsset, is_public: bool) -> None:
    """Changes and records it. The caller holds the row lock, has checked usage and commits."""
    asset.is_public = is_public
    asset.updated_at = utc_now()
    record(db, identity, "media.made_public" if is_public else "media.made_private", "media", asset.id)


def delete(db: Session, identity: AuthenticatedUser, asset: MediaAsset) -> None:
    """Raises AssetInUse when anything still points at the asset."""
    _refuse_if_used(db, asset)
    record(
        db, identity, "media.deleted", "media", asset.id,
        {"title": asset.title, "original_name": asset.original_name, "checksum": asset.checksum},
    )
    db.delete(asset)
    try:
        db.commit()
    except IntegrityError:
        # A reference was saved after the check; the foreign key stopped the delete.
        db.rollback()
        raise AssetInUse(find_usages(db, asset.id)) from None
    _delete_files(asset)
