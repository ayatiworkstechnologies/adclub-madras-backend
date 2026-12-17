import logging
from datetime import timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.audit.service import record
from app.modules.auth.service import AuthenticatedUser, utc_now
from app.modules.enquiries.model import Enquiry, EnquirySource, EnquiryStatus
from app.modules.enquiries.schemas import ContactEnquiry, EnquiryItem, EnquiryPage, EnquiryUpdate, PgdaEnquiry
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
    return _submit(db, EnquirySource.PGDA, {**details, "company": "", "message": ""}, enquiry, ip)


def submit_contact(db: Session, enquiry: ContactEnquiry, ip: str | None) -> Enquiry | None:
    details = enquiry.model_dump(include={"name", "company", "email", "message"})
    return _submit(db, EnquirySource.CONTACT, {**details, "mobile": enquiry.phone, "profile": ""}, enquiry, ip)


def _submit(db: Session, source: EnquirySource, details: dict, enquiry, ip: str | None) -> Enquiry | None:
    """Stores an enquiry and returns it, or None when it was a repeat. What looks like a robot's
    is kept too, marked as spam, so that a person who was taken for one is not lost."""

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

    robot = bool(enquiry.website.strip()) or enquiry.seconds < MIN_SECONDS
    row = Enquiry(
        source=source,
        status=EnquiryStatus.SPAM if robot else EnquiryStatus.NEW,
        note="",
        ip_address=ip,
        created_at=now,
        **details,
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


def _present(enquiry: Enquiry, handler: str | None) -> EnquiryItem:
    columns = EnquiryItem.model_fields.keys() - {"handled_by"}
    return EnquiryItem(**{name: getattr(enquiry, name) for name in columns}, handled_by=handler)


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
        if digits := "".join(c for c in search if c.isdecimal() and c.isascii()):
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
    )
    return EnquiryPage(
        items=[_present(enquiry, handler) for enquiry, handler in rows],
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
    return _present(enquiry, db.scalar(select(User.full_name).where(User.id == enquiry.handled_by)))


def delete_enquiry(db: Session, identity: AuthenticatedUser, enquiry: Enquiry) -> None:
    """Removes the sender's details for good."""
    record(db, identity, "enquiry.deleted", "enquiry", enquiry.id, {"source": enquiry.source, "status": enquiry.status})
    db.delete(enquiry)
    db.commit()
