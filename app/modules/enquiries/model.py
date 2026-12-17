from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class EnquirySource(StrEnum):
    """The form on the website that an enquiry came from."""

    PGDA = "pgda"
    CONTACT = "contact"


class EnquiryStatus(StrEnum):

    NEW = "new"
    CONTACTED = "contacted"
    CLOSED = "closed"
    SPAM = "spam"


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
    # PGDA: the choice as it read on the form that day. Empty for other forms.
    profile: Mapped[str] = mapped_column(String(60), nullable=False)
    # Contact form: the sender's company (optional) and message. Empty for other forms.
    company: Mapped[str] = mapped_column(String(120), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)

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
