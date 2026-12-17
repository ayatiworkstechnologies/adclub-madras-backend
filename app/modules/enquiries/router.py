from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response, status

from app.modules.auth.dependencies import CurrentUser, DbSession, require_permission
from app.modules.enquiries import notify, service
from app.modules.enquiries.model import Enquiry, EnquirySource, EnquiryStatus
from app.modules.enquiries.schemas import EnquiryItem, EnquiryPage, EnquiryReceived, EnquiryUpdate, ContactEnquiry, PgdaEnquiry
from app.modules.roles.permissions import PermissionCode


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


# Mounted on the admin router, which already requires `admin.access`.
router = APIRouter(
    prefix="/enquiries",
    dependencies=[Depends(require_permission(PermissionCode.ENQUIRIES_VIEW)), Depends(no_store)],
)
managers_only = [Depends(require_permission(PermissionCode.ENQUIRIES_MANAGE))]

# Open to everyone. Takes enquiries and never shows any.
public_router = APIRouter(prefix="/enquiries", tags=["Enquiries"], dependencies=[Depends(no_store)])


def _received(submit, payload, request: Request, tasks: BackgroundTasks, db) -> EnquiryReceived:
    try:
        row = submit(db, payload, request.client.host if request.client else None)
    except service.TooManyEnquiries:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="We have received several enquiries from you already. Please call us instead.",
        )
    if row is not None and row.status == EnquiryStatus.NEW:
        tasks.add_task(notify.new_enquiry, row.id, row.source)
    return EnquiryReceived()


@public_router.post("/pgda", status_code=status.HTTP_201_CREATED)
def submit_pgda_enquiry(payload: PgdaEnquiry, request: Request, tasks: BackgroundTasks, db: DbSession) -> EnquiryReceived:
    return _received(service.submit_pgda, payload, request, tasks, db)


@public_router.post("/contact", status_code=status.HTTP_201_CREATED)
def submit_contact_enquiry(
    payload: ContactEnquiry, request: Request, tasks: BackgroundTasks, db: DbSession
) -> EnquiryReceived:
    return _received(service.submit_contact, payload, request, tasks, db)


def get_enquiry(enquiry_id: int, db: DbSession) -> Enquiry:
    enquiry = db.get(Enquiry, enquiry_id)
    if enquiry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="This enquiry was deleted")
    return enquiry


Found = Annotated[Enquiry, Depends(get_enquiry)]


@router.get("")
def list_enquiries(
    db: DbSession,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str, Query(max_length=100)] = "",
    status: EnquiryStatus | None = None,
    source: EnquirySource | None = None,
) -> EnquiryPage:
    return service.list_enquiries(db, page, page_size, search, status, source)


@router.patch("/{enquiry_id}", dependencies=managers_only)
def update_enquiry(enquiry: Found, changes: EnquiryUpdate, identity: CurrentUser, db: DbSession) -> EnquiryItem:
    return service.update_enquiry(db, identity, enquiry, changes)


@router.delete("/{enquiry_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=managers_only)
def delete_enquiry(enquiry: Found, identity: CurrentUser, db: DbSession) -> None:
    service.delete_enquiry(db, identity, enquiry)
