from typing import Annotated

from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from starlette.datastructures import UploadFile
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response, status

from app.modules.auth.dependencies import CurrentUser, DbSession, require_permission
from app.modules.enquiries import jobs, notify, service
from app.modules.enquiries.model import Enquiry, EnquirySource, EnquiryStatus, NotifyStatus
from app.modules.enquiries.schemas import EnquiryItem, EnquiryPage, EnquiryReceived, EnquiryUpdate, ContactEnquiry, JobDraft, JobSubmission, PgdaEnquiry
from app.modules.media.files import RejectedFile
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
    # After the answer, so the sender never waits for the mail server. A repeat (row is None)
    # sends nothing.
    if row is not None and row.notify_status == NotifyStatus.PENDING:
        tasks.add_task(notify.send, row.id)
    return EnquiryReceived()


@public_router.post("/pgda", status_code=status.HTTP_201_CREATED)
def submit_pgda_enquiry(payload: PgdaEnquiry, request: Request, tasks: BackgroundTasks, db: DbSession) -> EnquiryReceived:
    return _received(service.submit_pgda, payload, request, tasks, db)


@public_router.post("/contact", status_code=status.HTTP_201_CREATED)
def submit_contact_enquiry(
    payload: ContactEnquiry, request: Request, tasks: BackgroundTasks, db: DbSession
) -> EnquiryReceived:
    return _received(service.submit_contact, payload, request, tasks, db)


MAX_LOGO_BYTES = 5 * 1024 * 1024


def _logo_problem(message: str) -> RequestValidationError:
    return RequestValidationError([{"type": "logo", "loc": ("body", "logo"), "msg": message, "input": None}])


@public_router.post("/job", status_code=status.HTTP_201_CREATED)
async def submit_job(request: Request, tasks: BackgroundTasks, db: DbSession) -> EnquiryReceived:
    """The Post a Job form: its fields and the company's `logo`, as multipart/form-data."""

    async with request.form(max_files=1, max_fields=20) as form:
        logo = form.get("logo")
        fields = {name: value for name, value in form.items() if name != "logo" and isinstance(value, str)}
        try:
            job = JobSubmission.model_validate(fields)
        except ValidationError as error:
            problems = error.errors(include_url=False, include_context=False)
            raise RequestValidationError([{**p, "loc": ("body", *p["loc"])} for p in problems]) from None
        if not isinstance(logo, UploadFile) or not logo.size:
            raise _logo_problem("Logo is required")
        if logo.size > MAX_LOGO_BYTES:
            raise _logo_problem("Choose a logo of 5 MB or less")
        if logo.content_type not in ("image/png", "image/jpeg", "image/webp"):
            raise _logo_problem("Choose a PNG, JPEG or WebP logo")
        picture = (logo.filename, logo.content_type, await logo.read())

    def submit(db, payload, ip):
        return service.submit_job(db, payload, picture, ip)

    try:
        return await run_in_threadpool(_received, submit, job, request, tasks, db)
    except RejectedFile as error:
        raise _logo_problem(str(error)) from None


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


# Publishing the listing, which takes `content.publish`, is what approves a submitted job.
jobs_only = [Depends(require_permission(PermissionCode.JOBS_MANAGE, PermissionCode.CONTENT_EDIT))]


@router.post("/{enquiry_id}/job", status_code=status.HTTP_201_CREATED, dependencies=jobs_only)
def create_job_draft(enquiry: Found, identity: CurrentUser, db: DbSession) -> JobDraft:
    """Makes a careers listing from a submitted job, as a draft. Once only."""
    try:
        return jobs.create_draft(db, identity, enquiry)
    except jobs.NotPossible as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from None


@router.post("/{enquiry_id}/job/reject", dependencies=jobs_only)
def reject_job(enquiry: Found, identity: CurrentUser, db: DbSession) -> EnquiryItem:
    """Turns a submitted job down, and deletes the draft that was made from it."""
    try:
        jobs.reject(db, identity, enquiry)
    except jobs.NotPossible as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from None
    return service.present(db, enquiry)


@router.delete("/{enquiry_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=managers_only)
def delete_enquiry(enquiry: Found, identity: CurrentUser, db: DbSession) -> None:
    service.delete_enquiry(db, identity, enquiry)
