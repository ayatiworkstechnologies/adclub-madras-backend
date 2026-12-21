from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import JSONResponse

from app.modules.auth.dependencies import CurrentUser, DbSession, require_permission
from app.modules.content import service, site
from app.modules.content.pages import PAGES
from app.modules.content.registry import Collection, ContentInvalid, Page, Section
from app.modules.content.schemas import (
    CollectionDetail,
    ConflictResponse,
    ContentError,
    DraftSave,
    InvalidResponse,
    OrderChange,
    OrderSeen,
    PageContent,
    PagePublish,
    PageSummary,
    PrivateMediaResponse,
    RecordCreate,
    RefreshResult,
    RevisionDetail,
    RevisionPage,
    SectionChange,
    SectionDetail,
    SectionPublish,
)
from app.modules.content.service import (
    Conflict,
    NotOrderable,
    NothingToPublish,
    OrderConflict,
    PrivateMedia,
    PublishedContentInvalid,
    StillPublished,
)
from app.modules.roles.permissions import PermissionCode


def needs(permission: PermissionCode):
    return Depends(require_permission(permission))


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


# Mounted on the admin router, which already requires `admin.access`.
router = APIRouter(prefix="/content", dependencies=[needs(PermissionCode.CONTENT_VIEW), Depends(no_store)])

# Open to everyone. Reads published revisions only.
public_router = APIRouter(prefix="/content", tags=["Content"])

PROBLEMS = {409: {"model": ConflictResponse}, 422: {"model": InvalidResponse}}
PUBLISH_PROBLEMS = {**PROBLEMS, 428: {"model": PrivateMediaResponse}}


def get_page(slug: str) -> Page:
    page = PAGES.get(slug)
    if page is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="There is no such page")
    return page


CmsPage = Annotated[Page, Depends(get_page)]


def allowed_on_page(page: CmsPage, identity: CurrentUser) -> None:
    """Some pages, such as the site settings, take a permission of their own to change."""
    if page.permission and page.permission not in identity.permissions:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Permission denied")


CAN_EDIT = [needs(PermissionCode.CONTENT_EDIT), Depends(allowed_on_page)]
CAN_PUBLISH = [needs(PermissionCode.CONTENT_PUBLISH), Depends(allowed_on_page)]


def get_section(page: CmsPage, key: str, db: DbSession) -> Section:
    section = service.find_section(db, page, key)
    if section is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="There is no such section")
    return section


CmsSection = Annotated[Section, Depends(get_section)]


def get_collection(page: CmsPage, name: str) -> Collection:
    collection = page.collection(name)
    if collection is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="There is no such collection")
    return collection


CmsCollection = Annotated[Collection, Depends(get_collection)]


# --- Problems the editor can act on ----------------------------------------

def invalid(error: ContentInvalid, strip: int = 0) -> JSONResponse:
    body = InvalidResponse(
        detail="Some fields need attention",
        errors=[ContentError(path=list(path[strip:]), message=message) for path, message in error.errors],
    )
    return JSONResponse(body.model_dump(mode="json"), status.HTTP_422_UNPROCESSABLE_CONTENT)


def conflict(error: Conflict) -> JSONResponse:
    body = ConflictResponse(
        detail=f"“{error.section.label}” was changed after you opened it",
        section=error.section.key,
        updated_by=error.updated_by,
        updated_at=error.row.updated_at,
    )
    return JSONResponse(body.model_dump(mode="json"), status.HTTP_409_CONFLICT)


def private_media(error: PrivateMedia) -> JSONResponse:
    body = PrivateMediaResponse(
        detail="Confirm that these private files may become public", private_media=error.files
    )
    return JSONResponse(body.model_dump(mode="json"), status.HTTP_428_PRECONDITION_REQUIRED)


NOTHING = HTTPException(status.HTTP_400_BAD_REQUEST, detail="There is nothing to publish or unpublish here")


# --- Website ---------------------------------------------------------------

@public_router.get("/{slug}")
def published_page(page: CmsPage, db: DbSession, response: Response) -> PageContent:
    response.headers["Cache-Control"] = "no-cache"
    try:
        return service.render_page(db, page, drafts=False)
    except PublishedContentInvalid:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="The published content needs attention"
        ) from None


# --- Admin -----------------------------------------------------------------

@router.get("/pages")
def list_pages(db: DbSession) -> list[PageSummary]:
    return service.summarise(db, list(PAGES.values()))


@router.get("/pages/{slug}")
def get_page_summary(page: CmsPage, db: DbSession) -> PageSummary:
    return service.summarise(db, [page])[0]


@router.get("/pages/{slug}/preview")
def preview_page(page: CmsPage, db: DbSession) -> PageContent:
    """Saved drafts, in the same shape as the public endpoint."""
    return service.render_page(db, page, drafts=True)


@router.post("/pages/{slug}/refresh", dependencies=CAN_PUBLISH)
def refresh_site(page: CmsPage) -> RefreshResult:
    """Asks the website again to show what is published, after an earlier try failed."""
    return RefreshResult(site_refreshed=site.refresh(page))


@router.post(
    "/pages/{slug}/publish", dependencies=CAN_PUBLISH, response_model=PageSummary, responses=PUBLISH_PROBLEMS
)
def publish_page(page: CmsPage, change: PagePublish, identity: CurrentUser, db: DbSession):
    if any(service.find_section(db, page, key) is None for key in change.versions):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="There is no such section")
    try:
        service.publish(db, identity, page, change.versions, change.make_public)
    except ContentInvalid as error:
        return invalid(error)
    except PrivateMedia as error:
        return private_media(error)
    except Conflict as error:
        return conflict(error)
    except NothingToPublish:
        raise NOTHING from None
    refreshed = site.refresh(page)
    return service.summarise(db, [page])[0].model_copy(update={"site_refreshed": refreshed})


ORDER_CHANGED = HTTPException(
    status.HTTP_409_CONFLICT, detail="This list was changed after you opened it. Check it, then try again."
)
NOT_ORDERABLE = HTTPException(status.HTTP_409_CONFLICT, detail="This list keeps its own order, by date.")


@router.get("/pages/{slug}/collections/{name}")
def get_collection_detail(page: CmsPage, collection: CmsCollection, db: DbSession) -> CollectionDetail:
    return service.read_collection(db, page, collection)


@router.post(
    "/pages/{slug}/collections/{name}/records",
    dependencies=CAN_EDIT,
    response_model=SectionDetail,
    status_code=status.HTTP_201_CREATED,
    responses={422: {"model": InvalidResponse}},
)
def create_record(page: CmsPage, collection: CmsCollection, new: RecordCreate, identity: CurrentUser, db: DbSession):
    """Adds a draft. From then on the record is edited and published like a section."""
    try:
        return service.create_record(db, identity, page, collection, new.data)
    except ContentInvalid as error:
        return invalid(error)


@router.put("/pages/{slug}/collections/{name}/order", dependencies=CAN_EDIT)
def reorder(
    page: CmsPage, collection: CmsCollection, change: OrderChange, identity: CurrentUser, db: DbSession
) -> CollectionDetail:
    try:
        service.reorder(db, identity, page, collection, change.seen, change.order)
    except OrderConflict:
        raise ORDER_CHANGED from None
    except NotOrderable:
        raise NOT_ORDERABLE from None
    return service.read_collection(db, page, collection)


@router.post("/pages/{slug}/collections/{name}/order/publish", dependencies=CAN_PUBLISH)
def publish_order(
    page: CmsPage, collection: CmsCollection, change: OrderSeen, identity: CurrentUser, db: DbSession
) -> CollectionDetail:
    try:
        service.publish_order(db, identity, page, collection, change.seen)
    except OrderConflict:
        raise ORDER_CHANGED from None
    except NotOrderable:
        raise NOT_ORDERABLE from None
    except NothingToPublish:
        raise NOTHING from None
    refreshed = site.refresh(page)
    return service.read_collection(db, page, collection).model_copy(update={"site_refreshed": refreshed})


@router.get("/pages/{slug}/sections/{key}")
def get_section_detail(page: CmsPage, section: CmsSection, db: DbSession) -> SectionDetail:
    return service.read_section(db, page, section)


@router.put(
    "/pages/{slug}/sections/{key}", dependencies=CAN_EDIT, response_model=SectionDetail, responses=PROBLEMS
)
def save_draft(page: CmsPage, section: CmsSection, change: DraftSave, identity: CurrentUser, db: DbSession):
    try:
        return service.save_draft(db, identity, page, section, change.version, change.data)
    except ContentInvalid as error:
        return invalid(error)
    except Conflict as error:
        return conflict(error)


@router.post(
    "/pages/{slug}/sections/{key}/publish",
    dependencies=CAN_PUBLISH,
    response_model=SectionDetail,
    responses=PUBLISH_PROBLEMS,
)
def publish_section(page: CmsPage, section: CmsSection, change: SectionPublish, identity: CurrentUser, db: DbSession):
    try:
        service.publish(db, identity, page, {section.key: change.version}, change.make_public)
    except ContentInvalid as error:
        return invalid(error, strip=1)
    except PrivateMedia as error:
        return private_media(error)
    except Conflict as error:
        return conflict(error)
    except NothingToPublish:
        raise NOTHING from None
    refreshed = site.refresh(page)
    return service.read_section(db, page, section).model_copy(update={"site_refreshed": refreshed})


@router.post(
    "/pages/{slug}/sections/{key}/unpublish",
    dependencies=CAN_PUBLISH,
    response_model=SectionDetail,
    responses={409: {"model": ConflictResponse}},
)
def unpublish_section(page: CmsPage, section: CmsSection, change: SectionChange, identity: CurrentUser, db: DbSession):
    try:
        service.unpublish(db, identity, page, section, change.version)
    except Conflict as error:
        return conflict(error)
    except NothingToPublish:
        raise NOTHING from None
    refreshed = site.refresh(page)
    return service.read_section(db, page, section).model_copy(update={"site_refreshed": refreshed})


@router.delete(
    "/pages/{slug}/sections/{key}",
    dependencies=CAN_EDIT,
    status_code=status.HTTP_204_NO_CONTENT,
    responses={409: {"model": ConflictResponse}},
)
def delete_record(
    page: CmsPage, section: CmsSection, version: Annotated[int, Query(ge=0)], identity: CurrentUser, db: DbSession
):
    if section.collection is None:
        raise HTTPException(status.HTTP_405_METHOD_NOT_ALLOWED, detail="Sections cannot be deleted. Unpublish it instead.")
    try:
        service.delete_record(db, identity, page, section, version)
    except Conflict as error:
        return conflict(error)
    except StillPublished:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, detail="This is on the website. Unpublish it before you delete it."
        ) from None


@router.get("/pages/{slug}/sections/{key}/revisions")
def list_revisions(
    page: CmsPage,
    section: CmsSection,
    db: DbSession,
    number: Annotated[int, Query(alias="page", ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
) -> RevisionPage:
    return service.list_revisions(db, page, section, number, page_size)


NO_REVISION = HTTPException(status.HTTP_404_NOT_FOUND, detail="There is no such revision")


@router.get("/pages/{slug}/sections/{key}/revisions/{number}")
def get_revision(page: CmsPage, section: CmsSection, number: int, db: DbSession) -> RevisionDetail:
    revision = service.read_revision(db, page, section, number)
    if revision is None:
        raise NO_REVISION
    return revision


@router.post(
    "/pages/{slug}/sections/{key}/revisions/{number}/restore",
    dependencies=CAN_EDIT,
    response_model=SectionDetail,
    responses={409: {"model": ConflictResponse}},
)
def restore_revision(
    page: CmsPage, section: CmsSection, number: int, change: SectionChange, identity: CurrentUser, db: DbSession
):
    try:
        restored = service.restore(db, identity, page, section, change.version, number)
    except Conflict as error:
        return conflict(error)
    if restored is None:
        raise NO_REVISION
    return restored
