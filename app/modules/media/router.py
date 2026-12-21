from collections.abc import Iterator
from typing import Annotated, BinaryIO
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from starlette.datastructures import UploadFile

from app.modules.auth.dependencies import CurrentUser, DbSession, require_permission
from app.modules.media import service
from app.modules.media.files import RejectedFile, max_bytes
from app.modules.media.model import MediaAsset, MediaKind
from app.modules.media.schemas import (
    MediaDetail,
    MediaLimits,
    MediaPage,
    MediaSort,
    MediaUpdate,
    RejectedUpload,
    UploadResult,
    VisibilityUpdate,
)
from app.modules.media.service import AssetInUse, Variant
from app.modules.media.storage import get_storage
from app.modules.roles.permissions import PermissionCode


MAX_FILES = 10


def needs(permission: PermissionCode):
    return Depends(require_permission(permission))


# Mounted on the admin router, which already requires `admin.access`.
router = APIRouter(prefix="/media", dependencies=[needs(PermissionCode.MEDIA_VIEW)])

# Open to everyone. Serves public assets only, and never the original of an image.
public_router = APIRouter(prefix="/media", tags=["Media"])


def get_asset(asset_id: int, db: DbSession) -> MediaAsset:
    asset = db.get(MediaAsset, asset_id)
    if asset is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="This file is no longer in the library")
    return asset


Asset = Annotated[MediaAsset, Depends(get_asset)]


def in_use(error: AssetInUse) -> HTTPException:
    places = ", ".join(u.label if u.name is None else f"{u.label}: {u.name}" for u in error.usages[:5])
    return HTTPException(
        status.HTTP_409_CONFLICT,
        detail=f"This file is in use ({places or 'another record'}). Remove it there first.",
    )


# --- Serving files ---------------------------------------------------------

_FILE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "pdf": "application/pdf"}


def _chunks(file: BinaryIO) -> Iterator[bytes]:
    with file:
        while chunk := file.read(256 * 1024):
            yield chunk


def serve(request: Request, asset: MediaAsset, variant: Variant, cache_control: str) -> Response:

    key = service.storage_key(asset, variant)
    if key is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Not found")

    # Stored files never change, so the checksum identifies every variant.
    etag = f'"{asset.checksum[:32]}-{variant}"'
    headers = {
        "Cache-Control": cache_control,
        "ETag": etag,
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'",
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(asset.original_name, safe='')}",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    try:
        file = get_storage().open(key)
    except FileNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Not found") from None
    # The stored file's own type: a WebP's link-preview copy is a JPEG.
    media_type = _FILE_TYPES[key.rsplit(".", 1)[-1]]
    return StreamingResponse(_chunks(file), media_type=media_type, headers=headers)


@public_router.get("/{public_id}/{variant}", response_class=StreamingResponse)
def public_file(
    public_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")],
    variant: Variant,
    request: Request,
    db: DbSession,
) -> Response:
    asset = service.get_public_asset(db, public_id) if variant != Variant.ORIGINAL else None
    if asset is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Not found")
    # Short enough that making an asset private takes effect quickly.
    return serve(request, asset, variant, "public, max-age=300")


@router.get("/{asset_id}/files/{variant}", response_class=StreamingResponse)
def admin_file(asset: Asset, variant: Variant, request: Request) -> Response:
    return serve(request, asset, variant, "private, no-cache")


# --- Library ---------------------------------------------------------------

@router.get("")
def list_media(
    db: DbSession,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 24,
    search: Annotated[str, Query(max_length=100)] = "",
    kind: MediaKind | None = None,
    is_public: bool | None = None,
    sort: MediaSort = MediaSort.NEWEST,
) -> MediaPage:
    return service.list_assets(db, page, page_size, search, kind, is_public, sort)


@router.get("/limits")
def upload_limits() -> MediaLimits:
    return MediaLimits(
        max_image_bytes=max_bytes(MediaKind.IMAGE),
        max_document_bytes=max_bytes(MediaKind.DOCUMENT),
        max_files_per_upload=MAX_FILES,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    dependencies=[needs(PermissionCode.MEDIA_UPLOAD)],
    responses={422: {"model": UploadResult, "description": "Every file was rejected"}},
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["files"],
                        "properties": {
                            "files": {"type": "array", "items": {"type": "string", "format": "binary"}},
                            "is_public": {"type": "boolean", "default": False},
                        },
                    }
                }
            },
        }
    },
)
async def upload_media(request: Request, identity: CurrentUser, db: DbSession, response: Response) -> UploadResult:
    """Files are checked one by one: good ones are kept even when others are rejected."""

    # Read here rather than declared as parameters, so that nothing is read from
    # people who may not upload.
    async with request.form(max_files=MAX_FILES, max_fields=1) as form:
        files = [item for item in form.getlist("files") if isinstance(item, UploadFile)]
        is_public = form.get("is_public") == "true"
        if not files:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Choose at least one file")
        if is_public and PermissionCode.CONTENT_PUBLISH not in identity.permissions:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Permission denied")

        result = UploadResult(uploaded=[], rejected=[])
        for file in files:
            data = await file.read()
            try:
                result.uploaded.append(
                    await run_in_threadpool(
                        service.upload, db, identity, file.filename, file.content_type, data, is_public
                    )
                )
            except RejectedFile as error:
                result.rejected.append(
                    RejectedUpload(
                        filename=service.clean_name(file.filename),
                        reason=str(error),
                        existing_id=getattr(error, "existing_id", None),
                    )
                )

    if not result.uploaded:
        response.status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    return result


@router.get("/{asset_id}")
def get_media(asset: Asset, db: DbSession) -> MediaDetail:
    return service.describe(db, asset)


@router.patch("/{asset_id}", dependencies=[needs(PermissionCode.MEDIA_UPLOAD)])
def update_media(asset: Asset, update: MediaUpdate, identity: CurrentUser, db: DbSession) -> MediaDetail:
    service.update_details(db, identity, asset, update)
    return service.describe(db, asset)


@router.put("/{asset_id}/visibility", dependencies=[needs(PermissionCode.CONTENT_PUBLISH)])
def update_visibility(asset: Asset, update: VisibilityUpdate, identity: CurrentUser, db: DbSession) -> MediaDetail:
    try:
        service.set_visibility(db, identity, asset, update.is_public)
    except AssetInUse as error:
        raise in_use(error) from None
    return service.describe(db, asset)


@router.delete(
    "/{asset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[needs(PermissionCode.MEDIA_DELETE)],
)
def delete_media(asset: Asset, identity: CurrentUser, db: DbSession) -> None:
    try:
        service.delete(db, identity, asset)
    except AssetInUse as error:
        raise in_use(error) from None
