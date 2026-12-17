from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ContentSection(Base):
    """One editable section of a page, or one record of a collection. Points at its draft and its published revision;
    they are the same row when there is nothing unpublished. All times are UTC."""

    __tablename__ = "content_sections"
    __table_args__ = (UniqueConstraint("page_slug", "section_key", name="uq_content_sections_page_section"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    # Keys from the registry in code
    page_slug: Mapped[str] = mapped_column(String(60), nullable=False)
    section_key: Mapped[str] = mapped_column(String(60), nullable=False)

    # Only for a record of a collection, whose section_key is "<collection>~<id>".
    collection: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # Place in the list. The website uses its own copy until the new order is published.
    position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    published_position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The row stays, so that an import does not bring the record back.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Goes up with every change. A save must name the version it started from.
    version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    draft_revision_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("content_revisions.id", name="fk_content_sections_draft", use_alter=True),
        nullable=True,
    )
    published_revision_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("content_revisions.id", name="fk_content_sections_published", use_alter=True),
        nullable=True,
    )

    updated_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    published_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ContentRevision(Base):
    """A saved state of a section. Never changed after it is written."""

    __tablename__ = "content_revisions"
    __table_args__ = (UniqueConstraint("section_id", "number", name="uq_content_revisions_section_number"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    section_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("content_sections.id"), nullable=False)
    # 1, 2, 3… within the section
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    # Number of the revision this one was restored from
    restored_from: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ContentMedia(Base):
    """Media used by a section's current draft or published content. The foreign key
    stops those files from being deleted. Older revisions do not hold on to files."""

    __tablename__ = "content_media"

    section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("content_sections.id", ondelete="CASCADE"), primary_key=True
    )
    # "draft" or "published"
    state: Mapped[str] = mapped_column(String(10), primary_key=True)
    media_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("media_assets.id"),
        primary_key=True,
        index=True,
        info={"media_label": False},  # see find_media_usages in service.py
    )
