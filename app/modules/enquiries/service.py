import logging
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.audit.service import record
from app.modules.auth.service import AuthenticatedUser, utc_now
from app.modules.enquiries import jobs, notify
from app.modules.enquiries.model import META_ID_FIELDS, UTM_FIELDS, Enquiry, EnquirySource, EnquiryStatus, LeadStatus
from app.modules.enquiries.schemas import ContactEnquiry, EnquiryItem, EnquiryPage, EnquiryUpdate, JobSubmission, PgdaEnquiry, SubmittedJob
from app.modules.media import service as media
from app.modules.users.model import User


logger = logging.getLogger(__name__)

# Nobody fills in four fields faster than this, not even with autofill.
MIN_SECONDS = 2
IP_WINDOW = timedelta(hours=1)
PERSON_WINDOW = timedelta(days=1)


class TooManyEnquiries(Exception):
    pass


def submit_pgda(db: Session, enquiry: PgdaEnquiry, ip: str | None) -> Enquiry | None:
    details = enquiry.model_dump(include={"name", "mobile", "email", "profile"})
    # Every PGDA enquiry is a lead, with the campaign it came from (empty: direct).
    lead = {**enquiry.model_dump(include={*UTM_FIELDS, *META_ID_FIELDS}), "lead_status": LeadStatus.NEW}
    return _submit(db, EnquirySource.PGDA, {**details, "company": "", "message": ""}, enquiry.website, enquiry.seconds, ip, lead=lead)


def submit_contact(db: Session, enquiry: ContactEnquiry, ip: str | None) -> Enquiry | None:
    details = enquiry.model_dump(include={"name", "company", "email", "message"})
    return _submit(db, EnquirySource.CONTACT, {**details, "mobile": enquiry.phone, "profile": ""}, enquiry.website, enquiry.seconds, ip)


# Files from the form belong to nobody; the library and the audit log show no name.
VISITOR = AuthenticatedUser(user=User(full_name=""), session_id=0, roles=frozenset(), permissions=frozenset())


def submit_job(db: Session, job: JobSubmission, logo: tuple[str | None, str | None, bytes], ip: str | None) -> Enquiry | None:
    """Keeps a role sent by a company for staff to read. Nothing is published. `logo` is the file's
    name, type and content; raises RejectedFile when it is not a picture the library takes."""

    details = {
        "name": job.company_name, "company": job.company_name, "email": job.email, "mobile": job.phoneNo,
        "profile": job.job_title, "message": job.details(),
    }

    def store_logo() -> int:
        name, declared_type, data = logo
        try:
            return media.upload(db, VISITOR, name, declared_type, data, is_public=False).id
        except media.DuplicateFile as error:
            return error.existing_id

    return _submit(db, EnquirySource.JOB, details, job.fax, job.seconds, ip, store_logo)


def _submit(
    db: Session,
    source: EnquirySource,
    details: dict,
    trap: str,
    seconds: float,
    ip: str | None,
    store_logo: Callable[[], int] | None = None,
    lead: dict | None = None,
) -> Enquiry | None:
    """Stores an enquiry and returns it, or None when it was a repeat. What looks like a robot's
    is kept too, marked as spam and without its file, so that a person who was taken for one is
    not lost. `store_logo` runs only once the limits are passed. `lead` holds more columns to
    store, which do not count when looking for a repeat."""

    now = utc_now()
    _forget_addresses(db, now)

    def count(since: timedelta, *conditions) -> int:
        return db.scalar(select(func.count()).select_from(Enquiry).where(Enquiry.created_at > now - since, *conditions))

    if count(PERSON_WINDOW, Enquiry.source == source, *(getattr(Enquiry, key) == value for key, value in details.items())):
        db.commit()
        return None  # sent twice, for example after a slow answer

    if ip and count(IP_WINDOW, Enquiry.ip_address == ip) >= settings.ENQUIRY_MAX_PER_IP_PER_HOUR:
        db.commit()
        raise TooManyEnquiries
    same_person = or_(Enquiry.email == details["email"], Enquiry.mobile == details["mobile"])
    if count(PERSON_WINDOW, same_person) >= settings.ENQUIRY_MAX_PER_PERSON_PER_DAY:
        db.commit()
        raise TooManyEnquiries

    robot = bool(trap.strip()) or seconds < MIN_SECONDS
    row = Enquiry(
        source=source,
        status=EnquiryStatus.SPAM if robot else EnquiryStatus.NEW,
        # Nobody is emailed about spam.
        notify_status=None if robot else notify.initial_status(source),
        note="",
        logo_id=store_logo() if store_logo and not robot else None,
        ip_address=ip,
        created_at=now,
        **details,
        **(lead or {}),
    )
    db.add(row)
    db.commit()
    # No personal details in the log
    logger.info("Enquiry %s received (%s, %s)", row.id, row.source, row.status)
    return row


def _forget_addresses(db: Session, now) -> None:
    db.execute(
        update(Enquiry)
        .where(Enquiry.ip_address.is_not(None), Enquiry.created_at <= now - IP_WINDOW)
        .values(ip_address=None)
    )


def present(db: Session, enquiry: Enquiry) -> EnquiryItem:
    handler = db.scalar(select(User.full_name).where(User.id == enquiry.handled_by))
    return _present(enquiry, handler, jobs.states(db, [enquiry]))


def _present(enquiry: Enquiry, handler: str | None, submitted: dict[int, SubmittedJob]) -> EnquiryItem:
    columns = EnquiryItem.model_fields.keys() - {"handled_by", "job"}
    return EnquiryItem(
        **{name: getattr(enquiry, name) for name in columns}, handled_by=handler, job=submitted.get(enquiry.id)
    )


def list_enquiries(
    db: Session,
    page: int,
    page_size: int,
    search: str = "",
    status: EnquiryStatus | None = None,
    source: EnquirySource | None = None,
) -> EnquiryPage:
    """Newest first. Spam is listed only when asked for."""

    conditions = [Enquiry.status == status if status else Enquiry.status != EnquiryStatus.SPAM]
    if source:
        conditions.append(Enquiry.source == source)
    if search := search.strip():
        searched = (Enquiry.name, Enquiry.email, Enquiry.profile, Enquiry.company, Enquiry.message, Enquiry.note)
        found = [c.contains(search, autoescape=True) for c in searched]
        # A phone number, however it is spaced. Not for text such as an email address, whose
        # digits would match unrelated numbers.
        digits = "".join(c for c in search if c.isdecimal() and c.isascii())
        if digits and not any(c.isalpha() for c in search):
            found.append(Enquiry.mobile.contains(digits))
        conditions.append(or_(*found))

    def count(*where) -> int:
        return db.scalar(select(func.count()).select_from(Enquiry).where(*where))

    rows = db.execute(
        select(Enquiry, User.full_name)
        .outerjoin(User, User.id == Enquiry.handled_by)
        .where(*conditions)
        .order_by(Enquiry.created_at.desc(), Enquiry.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    submitted = jobs.states(db, [enquiry for enquiry, _ in rows])
    return EnquiryPage(
        items=[_present(enquiry, handler, submitted) for enquiry, handler in rows],
        total=count(*conditions),
        page=page,
        page_size=page_size,
        new=count(Enquiry.status == EnquiryStatus.NEW),
    )


def update_enquiry(db: Session, identity: AuthenticatedUser, enquiry: Enquiry, changes: EnquiryUpdate) -> EnquiryItem:
    changed = {name: value for name, value in changes.model_dump(exclude_unset=True).items() if getattr(enquiry, name) != value}
    if changed:
        # The audit log outlives the enquiry, so it says that the note changed, not how.
        logged = {"status": [enquiry.status, changes.status]} if "status" in changed else {}
        if "note" in changed:
            logged["note"] = "changed"
        for name, value in changed.items():
            setattr(enquiry, name, value)
        enquiry.handled_at = utc_now()
        enquiry.handled_by = identity.user.id
        record(db, identity, "enquiry.updated", "enquiry", enquiry.id, logged)
        db.commit()
    return present(db, enquiry)


def delete_enquiry(db: Session, identity: AuthenticatedUser, enquiry: Enquiry) -> None:
    """Removes the sender's details for good."""
    record(db, identity, "enquiry.deleted", "enquiry", enquiry.id, {"source": enquiry.source, "status": enquiry.status})
    db.delete(enquiry)
    db.commit()
