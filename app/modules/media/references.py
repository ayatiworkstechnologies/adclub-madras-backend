"""Finds where an asset is used, so it cannot be deleted or hidden while in use.

Foreign keys are found automatically. A CMS module only needs:

    poster_media_id = mapped_column(ForeignKey("media_assets.id"), info={"media_label": "Event poster"})

CMS page sections are covered by `app/modules/content`. Anything else that stores
asset ids some other way registers a finder:

    @register_usage_finder
    def find(db, asset_id) -> list[MediaUsage]: ...
"""

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.modules.media.model import MediaAsset
from app.modules.media.schemas import MediaUsage


UsageFinder = Callable[[Session, int], list[MediaUsage]]

_finders: list[UsageFinder] = []

# Columns that make a row recognisable, in order of preference
_NAME_COLUMNS = ("title", "name", "label", "slug")
_LIMIT_PER_COLUMN = 20


def register_usage_finder(finder: UsageFinder) -> UsageFinder:
    _finders.append(finder)
    return finder


def _foreign_key_usages(db: Session, asset_id: int) -> list[MediaUsage]:
    usages: list[MediaUsage] = []
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if column.info.get("media_label") is False:
                continue  # covered by a finder that can say more
            if not any(key.references(MediaAsset.__table__) for key in column.foreign_keys):
                continue
            name = next((table.c[n] for n in _NAME_COLUMNS if n in table.c), None)
            label = column.info.get("media_label") or table.name.replace("_", " ").capitalize()
            rows = db.execute(
                select(column if name is None else name).where(column == asset_id).limit(_LIMIT_PER_COLUMN)
            )
            usages += [MediaUsage(label=label, name=None if name is None else str(row[0])) for row in rows]
    return usages


def find_usages(db: Session, asset_id: int) -> list[MediaUsage]:
    """Where the asset is used, drafts included. Empty when it is safe to delete."""
    usages = _foreign_key_usages(db, asset_id)
    for finder in _finders:
        usages += finder(db, asset_id)
    return usages
