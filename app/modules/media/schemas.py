from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.common.schemas import UtcDatetime
from app.modules.media.model import MediaKind


class MediaSort(StrEnum):

    NEWEST = "newest"
    OLDEST = "oldest"
    NAME = "name"
    LARGEST = "largest"


class MediaItem(BaseModel):

    id: int
    kind: MediaKind
    title: str
    alt: str
    original_name: str
    mime_type: str
    size_bytes: int
    width: int | None
    height: int | None
    web_width: int | None
    web_height: int | None
    web_size_bytes: int | None
    is_public: bool
    uploaded_by: str | None
    created_at: UtcDatetime
    updated_at: UtcDatetime

    # Addresses on the site's own origin. `public_url` is null until the asset is public.
    preview_url: str
    thumb_url: str | None
    original_url: str
    public_url: str | None


class MediaPage(BaseModel):

    items: list[MediaItem]
    total: int
    page: int
    page_size: int


class MediaUsage(BaseModel):

    label: str
    name: str | None


class MediaDetail(MediaItem):

    checksum: str
    usages: list[MediaUsage]


class RejectedUpload(BaseModel):

    filename: str
    reason: str
    # Set when the same file is already in the library
    existing_id: int | None = None


class UploadResult(BaseModel):

    uploaded: list[MediaItem]
    rejected: list[RejectedUpload]


class MediaLimits(BaseModel):

    max_image_bytes: int
    max_document_bytes: int
    max_files_per_upload: int


class MediaUpdate(BaseModel):
    """Only the fields sent are changed."""

    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)] = Field(default="")
    alt: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = Field(default="")


class VisibilityUpdate(BaseModel):

    model_config = ConfigDict(extra="forbid")

    is_public: bool
