"""Loads every registered page. Import PAGES from here, so that it is complete."""

from app.core.config import settings
from app.modules.content import about, careers, events, gallery, homepage, legal, membership, news, pgda, programmes  # noqa: F401
from app.modules.content import settings as site_settings  # noqa: F401
from app.modules.content.registry import PAGES


if settings.is_development:
    import app.modules.content.sample  # noqa: F401


__all__ = ["PAGES"]
