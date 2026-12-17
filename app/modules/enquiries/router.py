from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.modules.auth.dependencies import CurrentUser, DbSession, require_permission
from app.modules.enquiries import service
from app.modules.enquiries.model import Enquiry, EnquiryStatus
from app.modules.enquiries.schemas import EnquiryItem, EnquiryPage, EnquiryReceived, EnquiryUpdate, PgdaEnquiry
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


@public_router.post("/pgda", status_code=status.HTTP_201_CREATED)
def submit_pgda_enquiry(payload: PgdaEnquiry, request: Request, db: DbSession) -> EnquiryReceived:
    try:
        service.submit_pgda(db, payload, request.client.host if request.client else None)
    except service.TooManyEnquiries:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="We have received several enquiries from you already. Please call us instead.",
        )
    return EnquiryReceived()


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
) -> EnquiryPage:
    return service.list_enquiries(db, page, page_size, search, status)


@router.patch("/{enquiry_id}", dependencies=managers_only)
def update_enquiry(enquiry: Found, changes: EnquiryUpdate, identity: CurrentUser, db: DbSession) -> EnquiryItem:
    return service.update_enquiry(db, identity, enquiry, changes)


@router.delete("/{enquiry_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=managers_only)
def delete_enquiry(enquiry: Found, identity: CurrentUser, db: DbSession) -> None:
    service.delete_enquiry(db, identity, enquiry)
