from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MediaKind(StrEnum):

    IMAGE = "image"
    DOCUMENT = "document"


class MediaAsset(Base):
    """An uploaded file. Other tables point here with a plain foreign key to
    `media_assets.id` (no cascade), which is enough to protect it from deletion."""

    __tablename__ = "media_assets"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    # Random name used in storage and public addresses
    public_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    # Folder in storage, e.g. "2026/12"
    folder: Mapped[str] = mapped_column(String(20), nullable=False)

    kind: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    alt: Mapped[str] = mapped_column(String(500), default="", nullable=False)

    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # SHA-256 of the original. Unique, so the same file is not stored twice.
    checksum: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)

    # Images only. `web_*` describes the optimised copy the website uses.
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    web_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    web_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    web_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    is_public: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("0"), nullable=False
    )

    uploaded_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
