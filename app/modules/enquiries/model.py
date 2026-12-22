from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, SmallInteger, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class EnquirySource(StrEnum):
    """The form on the website that an enquiry came from."""

    PGDA = "pgda"
    CONTACT = "contact"
    JOB = "job"


class EnquiryStatus(StrEnum):

    NEW = "new"
    CONTACTED = "contacted"
    CLOSED = "closed"
    SPAM = "spam"


class NotifyStatus(StrEnum):
    """The email that tells staff about an enquiry."""

    PENDING = "pending"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    # Mail was not set up when the enquiry arrived
    OFF = "off"


class Enquiry(Base):
    """A message from a form on the website. Holds personal details: only roles with
    `enquiries.view` may read it. Times are UTC."""

    __tablename__ = "enquiries"
    __table_args__ = (
        Index("ix_enquiries_status_created_at", "status", "created_at"),
        Index("ix_enquiries_ip_created_at", "ip_address", "created_at"),
        Index("ix_enquiries_email_created_at", "email", "created_at"),
        Index("ix_enquiries_mobile_created_at", "mobile", "created_at"),
        Index("ix_enquiries_source_created_at", "source", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    source: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    # Digits, with a leading + if the sender gave a country code
    mobile: Mapped[str] = mapped_column(String(16), nullable=False)
    # PGDA: the choice as it read on the form that day. Post a Job: the job title. Otherwise empty.
    profile: Mapped[str] = mapped_column(String(60), nullable=False)
    # Contact form: the sender's company (optional) and message. Post a Job: the company and the
    # role's details, one per line. Empty for PGDA.
    company: Mapped[str] = mapped_column(String(120), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    # Post a Job: the company's logo, private until someone publishes it with a listing
    logo_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("media_assets.id"),
        index=True,
        nullable=True,
        info={"media_label": "Job submission"},
    )

    # Post a Job: the listing made from it on the careers page. Kept when that draft is deleted.
    job_key: Mapped[str | None] = mapped_column(String(60), unique=True, index=True, nullable=True)
    job_rejected_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # For the people who handle enquiries. Never sent to the sender.
    note: Mapped[str] = mapped_column(Text, nullable=False)

    # Only kept as long as the spam limits need it
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    handled_by: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    # The email to staff about it. None for spam and for enquiries from before it was tracked.
    notify_status: Mapped[str | None] = mapped_column(String(10), index=True, nullable=True)
    notify_attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, server_default=text("0"))
    # The mail server's answer to the last failed attempt; no personal details
    notify_error: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default=text("''"))
    notify_attempted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
