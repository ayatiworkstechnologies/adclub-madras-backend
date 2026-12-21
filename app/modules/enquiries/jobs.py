"""What happens to a job sent with the Post a Job form: staff make a draft listing from it or turn
it down, and a publisher approves it by publishing that listing on the careers page.

Every step locks the listing first and the enquiry second, so two people cannot decide at once."""

import hashlib
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.service import record
from app.modules.auth.service import AuthenticatedUser, utc_now
from app.modules.content import service as content
from app.modules.content.events import CLUB_TIME
from app.modules.content.model import ContentSection
from app.modules.content.pages import PAGES
from app.modules.content.registry import ContentInvalid, Page
from app.modules.enquiries.model import Enquiry, EnquirySource, EnquiryStatus
from app.modules.enquiries.schemas import JobDraft, JobState, SubmittedJob, read_details


PAGE, LISTINGS = "careers", "listings"
DESCRIPTION_MAX = 600  # as in content/careers.py

CHANGED = "Someone else has just handled this job. Close it and open it again."
EXISTS = "A job listing was already made from this submission."


class NotPossible(Exception):
    """The message is for the person who tried."""


def _listings(db: Session, keys: set[str]) -> dict[str, ContentSection]:
    return {
        row.section_key: row
        for row in db.scalars(
            select(ContentSection).where(
                ContentSection.page_slug == PAGE,
                ContentSection.section_key.in_(keys),
                ContentSection.deleted_at.is_(None),
            )
        )
    }


def states(db: Session, enquiries: list[Enquiry]) -> dict[int, SubmittedJob]:
    """Where each submitted job among these enquiries stands."""
    sent = [enquiry for enquiry in enquiries if enquiry.source == EnquirySource.JOB]
    listings = _listings(db, {enquiry.job_key for enquiry in sent if enquiry.job_key})

    def state(enquiry: Enquiry) -> SubmittedJob:
        if listing := listings.get(enquiry.job_key):
            live = listing.published_revision_id is not None
            return SubmittedJob(state=JobState.PUBLISHED if live else JobState.DRAFT, key=listing.section_key)
        return SubmittedJob(state=JobState.REJECTED if enquiry.job_rejected_at else JobState.WAITING, key=None)

    return {enquiry.id: state(enquiry) for enquiry in sent}


def _only_jobs(enquiry: Enquiry) -> None:
    if enquiry.source != EnquirySource.JOB:
        raise NotPossible("This enquiry is not a submitted job.")


def _decision(enquiry: Enquiry) -> tuple:
    return enquiry.job_key, enquiry.job_rejected_at


def _lock(db: Session, enquiry_id: int, seen: tuple) -> Enquiry:
    """The enquiry as it is now, if nobody decided on it since the caller looked."""
    current = db.scalar(
        select(Enquiry).where(Enquiry.id == enquiry_id).with_for_update().execution_options(populate_existing=True)
    )
    if current is None or _decision(current) != seen:
        raise NotPossible(CHANGED)
    return current


def _handled(enquiry: Enquiry, identity: AuthenticatedUser) -> None:
    enquiry.handled_at = utc_now()
    enquiry.handled_by = identity.user.id


def _prefill(enquiry: Enquiry) -> tuple[dict, list[str]]:
    """The listing's fields from the submission, and the labels of those that need a look."""

    section = PAGES[PAGE].collection(LISTINGS).record("")
    blank, check = section.blank(), []
    details = read_details(enquiry.message)
    if len(details["description"]) > DESCRIPTION_MAX:
        details["description"] = details["description"][: DESCRIPTION_MAX - 1].rsplit(None, 1)[0] + "…"
        check.append("description")
    data = {
        **blank,
        **details,
        "title": enquiry.profile,
        "company_name": enquiry.company,
        "logo": enquiry.logo_id,
        "posted_on": datetime.now(CLUB_TIME).date().isoformat(),
    }
    try:
        section.validate(data)
    except ContentInvalid as error:
        # What a listing does not take is left out, rather than stopping the whole draft.
        for path, _ in error.errors:
            data[path[0]] = blank[path[0]]
            check.append(path[0])
    labels = {field["name"]: field["label"] for field in section.fields}
    return data, [labels[name] for name in dict.fromkeys(check)]


def create_draft(db: Session, identity: AuthenticatedUser, enquiry: Enquiry) -> JobDraft:
    _only_jobs(enquiry)
    if enquiry.status == EnquiryStatus.SPAM:
        raise NotPossible("This submission is marked as spam. Change its status first.")
    if states(db, [enquiry])[enquiry.id].key:
        raise NotPossible(EXISTS)

    data, check = _prefill(enquiry)
    enquiry_id, seen = enquiry.id, _decision(enquiry)
    # The same for everyone who tries now, so the database lets only one of them through. It
    # differs after the draft was deleted, so that a new one can then be made.
    attempt = f"{enquiry_id}:{enquiry.created_at.isoformat()}:{enquiry.job_key or ''}"
    record_id = hashlib.sha256(attempt.encode()).hexdigest()[:12]

    def link(listing: ContentSection) -> None:
        current = _lock(db, enquiry_id, seen)
        current.job_key, current.job_rejected_at = listing.section_key, None
        _handled(current, identity)
        record(db, identity, "job.draft_created", "enquiry", enquiry_id, {"section": listing.section_key})

    page = PAGES[PAGE]
    try:
        draft = content.create_record(db, identity, page, page.collection(LISTINGS), data, record_id, link)
    except content.Conflict:
        raise NotPossible(EXISTS) from None
    except ContentInvalid as error:
        raise NotPossible(error.errors[0][1]) from None  # the list is full, or the logo is gone
    return JobDraft(key=draft.key, check=check)


def reject(db: Session, identity: AuthenticatedUser, enquiry: Enquiry) -> None:
    _only_jobs(enquiry)
    enquiry_id, seen = enquiry.id, _decision(enquiry)
    job = states(db, [enquiry])[enquiry_id]
    if job.state == JobState.REJECTED:
        raise NotPossible("This job was already rejected.")
    if job.state == JobState.PUBLISHED:
        raise NotPossible("This job is published. Unpublish its listing first.")

    def decide(_listing: ContentSection | None = None) -> None:
        current = _lock(db, enquiry_id, seen)
        current.job_rejected_at = utc_now()
        current.status = EnquiryStatus.CLOSED
        _handled(current, identity)
        record(db, identity, "job.rejected", "enquiry", enquiry_id)

    if job.key is None:
        db.commit()  # so that the lock reads what is there now
        decide()
        db.commit()
        return
    page = PAGES[PAGE]
    version = _listings(db, {job.key})[job.key].version
    try:
        content.delete_record(db, identity, page, page.section(job.key), version, decide)
    except (content.Conflict, content.StillPublished):
        raise NotPossible(CHANGED) from None


@content.on_publish
def _approve(db: Session, identity: AuthenticatedUser, page: Page, rows: list[ContentSection]) -> None:
    """Publishing the listing is the approval, so it is recorded with it or not at all."""
    keys = [row.section_key for row in rows if page.slug == PAGE and row.collection == LISTINGS]
    if not keys:
        return
    for enquiry in db.scalars(select(Enquiry).where(Enquiry.job_key.in_(keys)).with_for_update()):
        enquiry.status = EnquiryStatus.CLOSED
        _handled(enquiry, identity)
        record(db, identity, "job.approved", "enquiry", enquiry.id, {"section": enquiry.job_key})
