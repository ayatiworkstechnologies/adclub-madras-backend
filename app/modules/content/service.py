import logging
import secrets
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, insert, or_, select
from sqlalchemy.orm import Session

from app.modules.audit.service import record
from app.modules.auth.service import AuthenticatedUser, utc_now
from app.modules.content.fields import Media, Path, map_media
from app.modules.content.model import ContentMedia, ContentRevision, ContentSection
from app.modules.content.pages import PAGES
from app.modules.content.registry import RECORD_SEPARATOR, SEO_KEY, Collection, ContentInvalid, Page, Section
from app.modules.content.schemas import (
    CollectionDetail,
    ContentError,
    CollectionLink,
    CollectionSummary,
    PageContent,
    PageSummary,
    RecordSummary,
    RevisionDetail,
    RevisionPage,
    RevisionSummary,
    SectionDetail,
    SectionStatus,
    SectionSummary,
)
from app.modules.media.model import MediaAsset, MediaKind
from app.modules.media.references import register_usage_finder
from app.modules.media.schemas import MediaItem, MediaUsage
from app.modules.media.service import Variant, items_by_id, mark_visibility, public_url
from app.modules.users.model import User


logger = logging.getLogger(__name__)

DRAFT, PUBLISHED = "draft", "published"

# Called in the transaction that publishes, with the rows that were not on the website before
PublishHook = Callable[[Session, AuthenticatedUser, Page, list[ContentSection]], None]
_publish_hooks: list[PublishHook] = []


def on_publish(hook: PublishHook) -> PublishHook:
    _publish_hooks.append(hook)
    return hook


class Conflict(Exception):
    """Someone changed the section after the caller loaded it."""

    def __init__(self, section: Section, row: ContentSection, updated_by: str | None) -> None:
        self.section = section
        self.row = row
        self.updated_by = updated_by


class NothingToPublish(Exception):
    pass


class StillPublished(Exception):
    """A record must be taken off the website before it is deleted."""


class OrderConflict(Exception):
    """The list changed after the caller loaded it."""


class NotOrderable(Exception):
    """The collection keeps its records in the order of their content, such as their date."""


class PrivateMedia(Exception):
    """Publishing would make these files public, and nobody has agreed to that yet."""

    def __init__(self, files: list[MediaItem]) -> None:
        self.files = files


class PublishedContentInvalid(Exception):
    """A published section no longer fits its fields. Leaving it out would look as if it had
    been unpublished, so the whole page is refused and the website keeps its last copy."""


# --- Reading ---------------------------------------------------------------

def _rows(db: Session, slugs: list[str], *, deleted: bool = False) -> dict[tuple[str, str], ContentSection]:
    query = select(ContentSection).where(ContentSection.page_slug.in_(slugs))
    rows = db.scalars(query if deleted else query.where(ContentSection.deleted_at.is_(None)))
    return {(row.page_slug, row.section_key): row for row in rows}


def find_section(db: Session, page: Page, key: str) -> Section | None:
    """A section of the page, or a record that exists."""
    section = page.section(key)
    if section and section.collection and (page.slug, key) not in _rows(db, [page.slug]):
        return None
    return section


def _in_order(rows: dict[tuple[str, str], ContentSection], page: Page, collection: Collection) -> list[ContentSection]:
    """The collection's records as listed in the CMS. A row without a version was never saved."""
    mine = [r for r in rows.values() if r.page_slug == page.slug and r.collection == collection.key and r.version > 0]
    return sorted(mine, key=lambda row: (row.position, row.id))


def _live_order(records: list[ContentSection]) -> list[ContentSection]:
    return sorted((r for r in records if r.published_revision_id), key=lambda r: (r.published_position or 0, r.id))


def _revisions(db: Session, ids: set[int | None]) -> dict[int, ContentRevision]:
    return {r.id: r for r in db.scalars(select(ContentRevision).where(ContentRevision.id.in_(ids - {None})))}


def _names(db: Session, user_ids: set[int | None]) -> dict[int | None, str]:
    rows = db.execute(select(User.id, User.full_name).where(User.id.in_(user_ids - {None})))
    return {user_id: name for user_id, name in rows}


def _status(row: ContentSection | None) -> SectionStatus:
    if row is None or (row.draft_revision_id is None and row.published_revision_id is None):
        return SectionStatus.EMPTY
    if row.published_revision_id is None:
        return SectionStatus.DRAFT
    return SectionStatus.PUBLISHED if row.draft_revision_id == row.published_revision_id else SectionStatus.CHANGED


def _summary(section: Section, row: ContentSection | None, names: dict[int | None, str]) -> dict[str, Any]:
    return {
        "key": section.key,
        "label": section.label,
        "description": section.description,
        "status": _status(row),
        "version": row.version if row else 0,
        "updated_at": row and row.updated_at,
        "updated_by": names.get(row.updated_by) if row else None,
        # Kept on the row after unpublishing, but only true while it is live
        "published_at": row.published_at if row and row.published_revision_id else None,
        "published_by": names.get(row.published_by) if row and row.published_revision_id else None,
    }


def _people(rows: list[ContentSection]) -> set[int | None]:
    return {row.updated_by for row in rows} | {row.published_by for row in rows}


def summarise(db: Session, pages: list[Page]) -> list[PageSummary]:
    rows = _rows(db, [page.slug for page in pages])
    names = _names(db, _people(list(rows.values())))
    return [
        PageSummary(
            slug=page.slug,
            title=page.title,
            description=page.description,
            path=page.path,
            sections=[SectionSummary(**_summary(s, rows.get((page.slug, s.key)), names)) for s in page.sections],
            collections=[CollectionSummary(**_count(c, _in_order(rows, page, c))) for c in page.collections],
        )
        for page in pages
    ]


def _count(collection: Collection, records: list[ContentSection]) -> dict[str, Any]:
    live = _live_order(records)
    return {
        "key": collection.key,
        "label": collection.label,
        "description": collection.description,
        "item": collection.item,
        "total": len(records),
        "published": len(live),
        "waiting": sum(_status(row) in (SectionStatus.DRAFT, SectionStatus.CHANGED) for row in records),
        "order_changed": collection.orderable and live != [row for row in records if row.published_revision_id],
    }


def read_collection(db: Session, page: Page, collection: Collection) -> CollectionDetail:
    rows = _rows(db, [page.slug])
    records = _in_order(rows, page, collection)
    names = _names(db, _people(records))
    revisions = _revisions(db, {row.draft_revision_id for row in records})
    shown_in = page.section(collection.section)
    shown_row = rows.get((page.slug, collection.section))

    contents = {row.id: collection.record(row.section_key).load(revisions[row.draft_revision_id].data) for row in records}
    records = collection.sorted(records, lambda row: contents[row.id])
    now = datetime.now(UTC)
    photo = collection.photo_field
    photos = items_by_id(db, {data[photo] for data in contents.values() if data[photo]}) if photo else {}

    return CollectionDetail(
        **_count(collection, records),
        page_slug=page.slug,
        page_title=page.title,
        section_label=shown_in.label,
        section_published=bool(shown_row and shown_row.published_revision_id),
        title_field=next(f for f in collection.record("").fields if f["name"] == collection.title_field),
        orderable=collection.orderable,
        filters=[{"id": i, "label": label, "options": [{"value": v, "label": l} for v, l in options]} for i, label, options in collection.filters],
        records=[
            RecordSummary(
                **{
                    **_summary(collection.record(row.section_key), row, names),
                    "label": _title(collection, contents[row.id]),
                    "description": collection.summary(contents[row.id]),
                },
                photo=photos.get(contents[row.id][photo]) if photo else None,
                facts=collection.facts(contents[row.id], now) if collection.facts else {},
            )
            for row in records
        ],
    )


def overview(db: Session, drafts_shown: int) -> dict[str, Any]:
    """Figures for the dashboard: what is on the website, and the drafts that are not."""
    rows = {place: row for place, row in _rows(db, list(PAGES)).items() if row.version > 0 and PAGES[place[0]].section(place[1])}
    waiting = [row for row in rows.values() if _status(row) in (SectionStatus.DRAFT, SectionStatus.CHANGED)]
    newest = sorted(waiting, key=lambda row: (row.updated_at, row.id), reverse=True)[:drafts_shown]
    names, titles = _names(db, {row.updated_by for row in newest}), record_titles(db, {row.id for row in newest})
    return {
        "sections_published": sum(row.collection is None and row.published_revision_id is not None for row in rows.values()),
        "collections": [
            {"page_slug": page.slug, "key": c.key, "label": c.label, "published": len(_live_order(_in_order(rows, page, c)))}
            for page in PAGES.values()
            for c in page.collections
        ],
        "drafts": len(waiting),
        "recent_drafts": [
            {
                "page_slug": row.page_slug,
                "page_title": PAGES[row.page_slug].title,
                "key": row.section_key,
                "label": titles.get(row.id) or PAGES[row.page_slug].section(row.section_key).label,
                "status": _status(row),
                "updated_at": row.updated_at,
                "updated_by": names.get(row.updated_by),
            }
            for row in newest
        ],
    }


def record_titles(db: Session, row_ids: set[int]) -> dict[int, str]:
    """What the records among these rows are called now, deleted ones included."""
    titles = {}
    for row, data in db.execute(
        select(ContentSection, ContentRevision.data)
        .join(ContentRevision, ContentRevision.id == ContentSection.draft_revision_id)
        .where(ContentSection.id.in_(row_ids), ContentSection.collection.is_not(None))
    ):
        page = PAGES.get(row.page_slug)
        if collection := page and page.collection(row.collection):
            titles[row.id] = data.get(collection.title_field) or f"Unnamed {collection.item}"
    return titles


def _title(collection: Collection, data: dict[str, Any]) -> str:
    return data[collection.title_field] or f"Unnamed {collection.item}"


def _media_ids(section: Section, data: dict[str, Any]) -> list[tuple[Path, int, Media]]:
    found: list[tuple[Path, int, Media]] = []
    map_media(section.model, data, lambda path, media_id, spec: found.append((path, media_id, spec)))
    return found


def _media_in(db: Session, section: Section, data: dict[str, Any]):
    return items_by_id(db, {media_id for _, media_id, _ in _media_ids(section, data)})


def read_section(db: Session, page: Page, section: Section, missing_media: int = 0) -> SectionDetail:
    row = _rows(db, [page.slug]).get((page.slug, section.key))
    draft = db.get(ContentRevision, row.draft_revision_id) if row and row.draft_revision_id else None
    data, problems = section.recover(draft.data) if draft else (section.blank(), [])
    summary = _summary(section, row, _names(db, _people([row]) if row else set()))
    collection = section.collection
    if collection:
        summary["label"] = _title(collection, data)
    return SectionDetail(
        **summary,
        collection=collection and CollectionLink(key=collection.key, label=collection.label),
        page_slug=page.slug,
        page_title=page.title,
        fields=section.fields,
        data=data,
        revision=draft and draft.number,
        media=_media_in(db, section, data),
        missing_media=missing_media,
        problems=[ContentError(path=list(path), message=message) for path, message in problems],
    )


def _present_revision(revision: ContentRevision, row: ContentSection, names: dict[int | None, str]) -> dict[str, Any]:
    return {
        "number": revision.number,
        "created_at": revision.created_at,
        "created_by": names.get(revision.created_by),
        "restored_from": revision.restored_from,
        "is_draft": revision.id == row.draft_revision_id,
        "is_published": revision.id == row.published_revision_id,
    }


def list_revisions(db: Session, page: Page, section: Section, number: int, size: int) -> RevisionPage:
    row = _rows(db, [page.slug]).get((page.slug, section.key))
    if row is None:
        return RevisionPage(items=[], total=0, page=number, page_size=size)
    mine = ContentRevision.section_id == row.id
    revisions = list(
        db.scalars(
            select(ContentRevision)
            .where(mine)
            .order_by(ContentRevision.number.desc())
            .limit(size)
            .offset((number - 1) * size)
        )
    )
    names = _names(db, {r.created_by for r in revisions})
    return RevisionPage(
        items=[RevisionSummary(**_present_revision(r, row, names)) for r in revisions],
        total=db.scalar(select(func.count()).select_from(ContentRevision).where(mine)),
        page=number,
        page_size=size,
    )


def _find_revision(db: Session, row: ContentSection | None, number: int) -> ContentRevision | None:
    return row and db.scalar(
        select(ContentRevision).where(ContentRevision.section_id == row.id, ContentRevision.number == number)
    )


def read_revision(db: Session, page: Page, section: Section, number: int) -> RevisionDetail | None:
    row = _rows(db, [page.slug]).get((page.slug, section.key))
    revision = _find_revision(db, row, number)
    if revision is None:
        return None
    data, problems = section.recover(revision.data)
    return RevisionDetail(
        **_present_revision(revision, row, _names(db, {revision.created_by})),
        data=data,
        media=_media_in(db, section, data),
        problems=[ContentError(path=list(path), message=message) for path, message in problems],
    )


# --- Content for the website and the preview -------------------------------

def render_page(db: Session, page: Page, *, drafts: bool) -> PageContent:
    """The page as the site receives it. Only `drafts=True`, which is for the signed-in
    preview, reads anything that is not published."""

    rows = _rows(db, [page.slug])

    def revision_id(row: ContentSection | None) -> int | None:
        return row and (row.draft_revision_id if drafts else row.published_revision_id)

    shown_rows = [row for s in page.sections if revision_id(row := rows.get((page.slug, s.key)))]
    shown_keys = {row.section_key for row in shown_rows}
    records: dict[str, list[str]] = {}
    for collection in page.collections:
        if collection.section in shown_keys:
            listed = _in_order(rows, page, collection)
            listed = [row for row in listed if revision_id(row)] if drafts else _live_order(listed)
            records[collection.key] = [row.section_key for row in listed]
            shown_rows += listed

    revisions = _revisions(db, {revision_id(row) for row in shown_rows})
    rules = {c.key: c.public_rule(db) for c in page.collections if c.public_rule and not drafts and c.key in records}
    contents: dict[str, dict[str, Any]] = {}
    for row in shown_rows:
        section, stored = page.section(row.section_key), revisions[revision_id(row)].data
        try:
            data = section.load(stored) if drafts else section.validate(stored, publishing=True)
        except ContentInvalid:
            logger.error("Published content no longer fits %s/%s", page.slug, section.key)
            raise PublishedContentInvalid from None
        if section.collection is None:
            contents[section.key] = data
        elif section.collection.shows(data) and ((rule := rules.get(section.collection.key)) is None or rule(data)):
            contents[section.key] = data

    wanted = {i for key, data in contents.items() for _, i, _ in _media_ids(page.section(key), data)}
    assets = {asset.id: asset for asset in db.scalars(select(MediaAsset).where(MediaAsset.id.in_(wanted)))}
    private = items_by_id(db, wanted) if drafts else {}

    def address(_path: Path, media_id: int, _spec: Media) -> dict[str, Any] | None:
        asset = assets.get(media_id)
        url = asset and (private[media_id].preview_url if drafts else public_url(asset))
        if not url:
            return None
        image = asset.kind == MediaKind.IMAGE
        return {
            "url": url,
            # A small copy for grids and strips; the same file for documents
            "thumb": (private[media_id].thumb_url if drafts else public_url(asset, Variant.THUMB)) if image else url,
            "mime_type": asset.mime_type,
            "width": asset.web_width if image else None,
            "height": asset.web_height if image else None,
            "alt": asset.alt,
        }

    shown = {key: map_media(page.section(key).model, data, address) for key, data in contents.items()}
    seo = shown.pop(SEO_KEY, None)
    collections = {
        name: page.collection(name).sorted(
            [{"id": key.partition(RECORD_SEPARATOR)[2], **shown.pop(key)} for key in keys if key in shown], lambda record: record
        )
        for name, keys in records.items()
    }
    return PageContent(slug=page.slug, sections=shown, collections=collections, seo=seo)


# --- Writing ---------------------------------------------------------------

def _lock(db: Session, page: Page, versions: dict[str, int]) -> dict[str, ContentSection]:
    """Locks the sections and checks that each is still at the version the caller saw. With a
    record, its whole collection is locked, because publishing it moves its neighbours.

    Starts a new transaction. The lock is its first statement, so everything read
    afterwards is at least as new as the lock."""

    slug = page.slug
    known = {key for _, key in _rows(db, [slug], deleted=True)}
    for key in versions:
        if key in known:
            continue
        place = {}
        if collection := page.section(key).collection:
            place = {"collection": collection.key, "position": _end(db, page, collection, func.max) + 1}
        # IGNORE: somebody else may be creating the same row
        db.execute(
            insert(ContentSection).prefix_with("IGNORE").values(page_slug=slug, section_key=key, version=0, **place)
        )
    db.commit()
    collections = {page.section(key).collection.key for key in versions if page.section(key).collection}

    rows = {
        row.section_key: row
        for row in db.scalars(
            select(ContentSection)
            .where(
                ContentSection.page_slug == slug,
                or_(ContentSection.section_key.in_(versions), ContentSection.collection.in_(collections)),
            )
            .order_by(ContentSection.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    for key, version in versions.items():
        row = rows[key]
        if row.version != version or row.deleted_at:
            raise Conflict(page.section(key), row, _names(db, {row.updated_by}).get(row.updated_by))
    return {key: rows[key] for key in versions}


def _end(db: Session, page: Page, collection: Collection, edge: Any) -> int:
    """The first (`func.min`) or last (`func.max`) position in use."""
    return db.scalar(
        select(edge(ContentSection.position)).where(
            ContentSection.page_slug == page.slug, ContentSection.collection == collection.key
        )
    ) or 0


def _lock_media(db: Session, section: Section, data: dict[str, Any], *, for_publishing: bool) -> dict[int, MediaAsset]:
    """Locks the chosen files, so none can be deleted before this change is saved.
    Raises ContentInvalid when one is missing or of the wrong type."""
    used = _media_ids(section, data)
    assets = {
        asset.id: asset
        for asset in db.scalars(
            select(MediaAsset)
            .where(MediaAsset.id.in_({media_id for _, media_id, _ in used}))
            .order_by(MediaAsset.id)
            .with_for_update(read=not for_publishing)
            .execution_options(populate_existing=True)
        )
    }
    errors = []
    for path, media_id, spec in used:
        if media_id not in assets:
            errors.append((path, "This file is no longer in the library. Choose another."))
        elif assets[media_id].kind != spec.kind:
            errors.append((path, f"Choose {'an image' if spec.kind == MediaKind.IMAGE else 'a document'}"))
    if errors:
        raise ContentInvalid(errors)
    return assets


def _hold_media(db: Session, row: ContentSection, state: str, media_ids: set[int]) -> None:
    """Protects these files for as long as the draft or published content uses them."""
    db.execute(delete(ContentMedia).where(ContentMedia.section_id == row.id, ContentMedia.state == state))
    db.add_all(ContentMedia(section_id=row.id, state=state, media_id=media_id) for media_id in media_ids)


def _log(db: Session, identity: AuthenticatedUser, action: str, row: ContentSection, **details: Any) -> None:
    record(
        db, identity, f"content.{action}", "content_section", row.id,
        {"page": row.page_slug, "section": row.section_key, **details},
    )


def _set_draft(
    db: Session, identity: AuthenticatedUser, section: Section, row: ContentSection, data: dict[str, Any],
    restored_from: int | None = None,
) -> None:
    current = db.get(ContentRevision, row.draft_revision_id) if row.draft_revision_id else None
    if current and current.data == data:
        return
    assets = _lock_media(db, section, data, for_publishing=False)

    now = utc_now()
    published = db.get(ContentRevision, row.published_revision_id) if row.published_revision_id else None
    if published and published.data == data:
        # Back to what is on the website: nothing is left to publish.
        revision = published
    else:
        newest = db.scalar(select(func.max(ContentRevision.number)).where(ContentRevision.section_id == row.id))
        revision = ContentRevision(
            section_id=row.id,
            number=(newest or 0) + 1,
            data=data,
            restored_from=restored_from,
            created_by=identity.user.id,
            created_at=now,
        )
        db.add(revision)
        db.flush()
    row.draft_revision_id = revision.id
    row.version += 1
    row.updated_by = identity.user.id
    row.updated_at = now
    _hold_media(db, row, DRAFT, set(assets))
    if restored_from is None:
        _log(db, identity, "draft_saved", row, revision=revision.number)
    else:
        _log(db, identity, "restored", row, revision=revision.number, restored_from=restored_from)


def save_draft(
    db: Session, identity: AuthenticatedUser, page: Page, section: Section, version: int, data: dict[str, Any]
) -> SectionDetail:
    content = section.validate(data)
    row = _lock(db, page, {section.key: version})[section.key]
    _set_draft(db, identity, section, row, content)
    db.commit()
    return read_section(db, page, section)


def restore(
    db: Session, identity: AuthenticatedUser, page: Page, section: Section, version: int, number: int
) -> SectionDetail | None:
    """Makes an old revision the draft. The website does not change. None if there is no such revision."""
    if _find_revision(db, _rows(db, [page.slug]).get((page.slug, section.key)), number) is None:
        return None
    row = _lock(db, page, {section.key: version})[section.key]
    # Kept whole, also where it breaks rules made since: the editor sees and fixes those.
    data, _ = section.recover(_find_revision(db, row, number).data)

    # Old revisions do not protect their files, so some may be gone.
    existing = items_by_id(db, {media_id for _, media_id, _ in _media_ids(section, data)})
    missing: list[int] = []

    def keep(_path: Path, media_id: int, _spec: Media) -> int | None:
        if media_id in existing:
            return media_id
        missing.append(media_id)
        return None

    _set_draft(db, identity, section, row, map_media(section.model, data, keep), restored_from=number)
    db.commit()
    return read_section(db, page, section, missing_media=len(set(missing)))


def publish(
    db: Session, identity: AuthenticatedUser, page: Page, versions: dict[str, int], make_public: set[int] = frozenset()
) -> None:
    """Publishes the drafts of these sections: all of them, or none if any has a problem.
    Private files they use become public, but only those in `make_public`. Error paths
    start with the section key."""

    _publish_rows(db, identity, page, _lock(db, page, versions), make_public)
    db.commit()


def _publish_rows(
    db: Session, identity: AuthenticatedUser, page: Page, rows: dict[str, ContentSection], make_public: set[int]
) -> None:
    changed = {key: row for key, row in rows.items() if _status(row) in (SectionStatus.DRAFT, SectionStatus.CHANGED)}
    if not changed:
        raise NothingToPublish

    errors: list[tuple[Path, str]] = []
    assets: dict[str, dict[int, MediaAsset]] = {}
    hidden: set[str] = set()  # records the website never shows: their files stay as they are
    revisions = {key: db.get(ContentRevision, row.draft_revision_id) for key, row in changed.items()}
    for key, revision in revisions.items():
        section = page.section(key)
        try:
            data = section.validate(revision.data, publishing=True)
            assets[key] = _lock_media(db, section, data, for_publishing=True)
            if section.collection and not section.collection.shows(data):
                hidden.add(key)
        except ContentInvalid as error:
            errors += [((key, *path), message) for path, message in error.errors]
    if errors:
        raise ContentInvalid(errors)

    if errors := _repeated_titles(db, page, changed, revisions):
        raise ContentInvalid(errors)

    to_show = [asset for key, found in assets.items() if key not in hidden for asset in found.values()]
    private = {asset.id for asset in to_show if not asset.is_public}
    if unconfirmed := private - make_public:
        raise PrivateMedia(list(items_by_id(db, unconfirmed).values()))

    now = utc_now()
    new = [row for row in changed.values() if row.published_revision_id is None]
    for asset in to_show:
        if not asset.is_public:
            mark_visibility(db, identity, asset, True)
    for key, row in changed.items():
        if row.collection and row.published_revision_id is None:
            _place(db, page, row)
        row.published_revision_id = row.draft_revision_id
        row.published_by = identity.user.id
        row.published_at = now
        row.version += 1
        _hold_media(db, row, PUBLISHED, set(assets[key]))
        _log(db, identity, "published", row, revision=revisions[key].number)
    for hook in _publish_hooks:
        hook(db, identity, page, new)


def _repeated_titles(
    db: Session, page: Page, changed: dict[str, ContentSection], revisions: dict[str, ContentRevision]
) -> list[tuple[Path, str]]:
    """Records whose title another record on the website would also have, where that is not allowed."""
    errors: list[tuple[Path, str]] = []
    for collection in page.collections:
        mine = [key for key in changed if collection.unique and changed[key].collection == collection.key]
        if not mine:
            continue
        field = collection.unique_field or collection.title_field
        live = _live_order(_in_order(_rows(db, [page.slug]), page, collection))
        others = _revisions(db, {row.published_revision_id for row in live if row.section_key not in changed})
        taken = {revision.data[field] for revision in others.values()}
        for key in mine:
            title = revisions[key].data[field]
            if title in taken:
                errors.append(((key, field), f"“{title}” is already on the website"))
            taken.add(title)
    return errors


def _place(db: Session, page: Page, row: ContentSection) -> None:
    """Puts a record that goes live right after the one it follows in the CMS list. Other
    changes to the order wait until the order itself is published."""
    records = _in_order(_rows(db, [page.slug]), page, page.collection(row.collection))
    live = _live_order(records)
    earlier = [r for r in records[: records.index(row)] if r in live]
    live.insert(live.index(earlier[-1]) + 1 if earlier else 0, row)
    for position, neighbour in enumerate(live, 1):
        neighbour.published_position = position


def touched_sections(db: Session, page: Page) -> set[str]:
    """Sections and records that have ever been saved, deleted ones included."""
    return {key for (_, key), row in _rows(db, [page.slug], deleted=True).items() if row.version > 0}


def seed(db: Session, identity: AuthenticatedUser, page: Page, contents: dict[str, dict[str, Any]]) -> None:
    """Saves and publishes first content, all in one transaction. Raises Conflict if any of
    these sections has been saved before."""
    if not contents:
        return
    rows = _lock(db, page, dict.fromkeys(contents, 0))
    for key, data in contents.items():
        section = page.section(key)
        _set_draft(db, identity, section, rows[key], section.validate(data, publishing=True))
    _publish_rows(db, identity, page, rows, set())
    db.commit()


def unpublish(db: Session, identity: AuthenticatedUser, page: Page, section: Section, version: int) -> None:
    """Takes a section off the website. Its draft and history stay."""
    row = _lock(db, page, {section.key: version})[section.key]
    if row.published_revision_id is None:
        raise NothingToPublish
    number = db.get(ContentRevision, row.published_revision_id).number
    row.published_revision_id = None
    row.published_position = None
    row.version += 1
    _hold_media(db, row, PUBLISHED, set())
    _log(db, identity, "unpublished", row, revision=number)
    db.commit()


# --- Records ---------------------------------------------------------------

def create_record(
    db: Session, identity: AuthenticatedUser, page: Page, collection: Collection, data: dict[str, Any],
    record_id: str | None = None, before_commit: Callable[[ContentSection], None] | None = None,
) -> SectionDetail:
    """Adds a record as a draft. With a `record_id` that has been used before, raises Conflict.
    `before_commit` runs in the same transaction: if it raises, nothing is added."""
    section = collection.record(collection.record_key(record_id or secrets.token_hex(6)))
    content = section.validate({**section.blank(), **data})
    if collection.prepare:
        content = section.validate(collection.prepare(content))
    if len(_in_order(_rows(db, [page.slug]), page, collection)) >= collection.max:
        raise ContentInvalid([((collection.title_field,), f"This list holds at most {collection.max}. Delete one first.")])

    row = _lock(db, page, {section.key: 0})[section.key]
    if collection.new_first:
        row.position = _end(db, page, collection, func.min) - 1
    _set_draft(db, identity, section, row, content)
    if before_commit:
        before_commit(row)
    db.commit()
    return read_section(db, page, section)


def delete_record(
    db: Session, identity: AuthenticatedUser, page: Page, section: Section, version: int,
    before_commit: Callable[[ContentSection], None] | None = None,
) -> None:
    """Removes a record that is not on the website, and lets go of its files."""
    row = _lock(db, page, {section.key: version})[section.key]
    if row.published_revision_id is not None:
        raise StillPublished
    row.deleted_at = row.updated_at = utc_now()
    row.updated_by = identity.user.id
    row.version += 1
    _hold_media(db, row, DRAFT, set())
    draft = db.get(ContentRevision, row.draft_revision_id)
    _log(db, identity, "deleted", row, title=_title(section.collection, draft.data))
    if before_commit:
        before_commit(row)
    db.commit()


def _lock_collection(db: Session, page: Page, collection: Collection) -> list[ContentSection]:
    db.commit()  # see _lock
    db.scalars(
        select(ContentSection)
        .where(ContentSection.page_slug == page.slug, ContentSection.collection == collection.key)
        .order_by(ContentSection.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    return _in_order(_rows(db, [page.slug]), page, collection)


def _log_order(db: Session, identity: AuthenticatedUser, action: str, first: ContentSection) -> None:
    """A collection has no row of its own, so the entry points at its first record."""
    record(
        db, identity, f"content.{action}", "content_section", first.id,
        {"page": first.page_slug, "collection": first.collection},
    )


def reorder(
    db: Session, identity: AuthenticatedUser, page: Page, collection: Collection, seen: list[str], order: list[str]
) -> None:
    """Changes the order in the CMS. The website keeps its order until `publish_order`."""
    if not collection.orderable:
        raise NotOrderable
    records = {row.section_key: row for row in _lock_collection(db, page, collection)}
    if seen != list(records) or sorted(order) != sorted(seen):
        raise OrderConflict
    if order == seen:
        return
    for position, key in enumerate(order, 1):
        records[key].position = position
    _log_order(db, identity, "reordered", records[order[0]])
    db.commit()


def publish_order(db: Session, identity: AuthenticatedUser, page: Page, collection: Collection, seen: list[str]) -> None:
    """Gives the records on the website the order they have in the CMS."""
    if not collection.orderable:
        raise NotOrderable
    records = _lock_collection(db, page, collection)
    if seen != [row.section_key for row in records]:
        raise OrderConflict
    if not _count(collection, records)["order_changed"]:
        raise NothingToPublish
    for position, row in enumerate((r for r in records if r.published_revision_id), 1):
        row.published_position = position
    _log_order(db, identity, "order_published", records[0])
    db.commit()


# --- Media protection ------------------------------------------------------

@register_usage_finder
def find_media_usages(db: Session, asset_id: int) -> list[MediaUsage]:
    states: dict[tuple[str, str], list[str]] = {}
    for slug, key, state in db.execute(
        select(ContentSection.page_slug, ContentSection.section_key, ContentMedia.state)
        .join(ContentMedia, ContentMedia.section_id == ContentSection.id)
        .where(ContentMedia.media_id == asset_id)
        .order_by(ContentSection.id, ContentMedia.state)
    ):
        states.setdefault((slug, key), []).append(state)

    usages = []
    for (slug, key), found in states.items():
        page = PAGES.get(slug)
        section = page and page.section(key)
        name = section.label if section else key
        if section and section.collection:
            name = f"{name} {read_section(db, page, section).label}"
        usages.append(MediaUsage(label=page.title if page else slug, name=f"{name} ({' and '.join(found)})"))
    return usages
