from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from app.common.schemas import UtcDatetime
from app.modules.media.schemas import MediaItem


class SectionStatus(StrEnum):

    EMPTY = "empty"  # never edited
    DRAFT = "draft"  # not on the website
    PUBLISHED = "published"
    CHANGED = "changed"  # on the website, with newer unpublished changes


# After publishing or unpublishing: whether the website confirmed that it dropped its
# cached copy. None when there was nothing to refresh.
SiteRefreshed = bool | None


class ContentError(BaseModel):

    path: list[str | int]
    message: str


class SectionSummary(BaseModel):

    key: str
    label: str
    description: str
    status: SectionStatus
    version: int
    updated_at: UtcDatetime | None
    updated_by: str | None
    published_at: UtcDatetime | None
    published_by: str | None


class CollectionSummary(BaseModel):

    key: str
    label: str
    description: str
    # One record, in lower case
    item: str
    total: int
    published: int
    # Records with a draft that is not on the website
    waiting: int
    # The records on the website are in another order than here
    order_changed: bool


class PageSummary(BaseModel):

    slug: str
    title: str
    description: str
    path: str | None
    sections: list[SectionSummary]
    collections: list[CollectionSummary]
    site_refreshed: SiteRefreshed = None


class RecordSummary(SectionSummary):
    """A record in its collection's list. `label` is its title and `description` a short line about it."""

    photo: MediaItem | None
    # Values the list filters on, such as {"when": "past"}
    facts: dict[str, str] = {}


class CollectionDetail(CollectionSummary):

    page_slug: str
    page_title: str
    # The section that shows the records, and whether the website shows that section
    section_label: str
    section_published: bool
    # The field that names a record, asked for when adding one
    title_field: dict[str, Any]
    # False when the records keep the order of their content, such as their date
    orderable: bool = True
    # Filters for the list: {"id", "label", "options": [{"value", "label"}]}, matched against `facts`
    filters: list[dict[str, Any]] = []
    # In the order of the list
    records: list[RecordSummary]
    site_refreshed: SiteRefreshed = None


class CollectionLink(BaseModel):

    key: str
    label: str


class SectionDetail(SectionSummary):
    """Everything the editor needs. `data` is the draft, or the starting values."""

    page_slug: str
    page_title: str
    # Set for a record
    collection: CollectionLink | None
    fields: list[dict[str, Any]]
    data: dict[str, Any]
    # Number of the revision `data` came from
    revision: int | None
    # The media `data` refers to, by id
    media: dict[int, MediaItem]
    # After a restore: files the old revision used that have since been deleted
    missing_media: int = 0
    # Stored values that break rules made since they were saved. They are kept, and must be
    # fixed before the next save or publish.
    problems: list[ContentError] = []
    site_refreshed: SiteRefreshed = None


class RevisionSummary(BaseModel):

    number: int
    created_at: UtcDatetime
    created_by: str | None
    restored_from: int | None
    is_draft: bool
    is_published: bool


class RevisionPage(BaseModel):

    items: list[RevisionSummary]
    total: int
    page: int
    page_size: int


class RevisionDetail(RevisionSummary):

    data: dict[str, Any]
    media: dict[int, MediaItem]
    problems: list[ContentError] = []


Version = Annotated[int, Field(ge=0)]


class SectionChange(BaseModel):
    """Names the version the person was looking at. If it has moved on, nothing happens."""

    model_config = ConfigDict(extra="forbid")

    version: Version


ConfirmedMedia = Annotated[set[int], Field(max_length=500)]


class SectionPublish(SectionChange):

    # Private files the person agreed to make public
    make_public: ConfirmedMedia = set()


class DraftSave(SectionChange):

    data: dict[str, Any]


class RecordCreate(BaseModel):

    model_config = ConfigDict(extra="forbid")

    # The fields to start with; the others stay empty
    data: dict[str, Any]


Keys = Annotated[list[str], Field(max_length=1000)]


class OrderSeen(BaseModel):
    """All records in the order the person was looking at."""

    model_config = ConfigDict(extra="forbid")

    seen: Keys


class OrderChange(OrderSeen):

    # The same records in their new order
    order: Keys


class PagePublish(BaseModel):
    """Section or record key to the version seen. Only these are published."""

    model_config = ConfigDict(extra="forbid")

    versions: Annotated[dict[str, Version], Field(min_length=1)]
    make_public: ConfirmedMedia = set()


class InvalidResponse(BaseModel):

    detail: str
    errors: list[ContentError]


class ConflictResponse(BaseModel):

    detail: str
    section: str
    updated_by: str | None
    updated_at: UtcDatetime | None


class PrivateMediaResponse(BaseModel):

    detail: str
    private_media: list[MediaItem]


class RefreshResult(BaseModel):

    site_refreshed: SiteRefreshed


class PageContent(BaseModel):
    """Content as the website uses it: media ids are replaced by addresses, sizes and alt
    text. Sections that are not published are left out, and the site must not show them."""

    slug: str
    sections: dict[str, dict[str, Any]]
    # Published records in their order, each with its `id`. Only for sections that are shown.
    collections: dict[str, list[dict[str, Any]]]
    seo: dict[str, Any] | None
