"""Reads the audit log for people. There is no way to change or remove an entry: no endpoint does
it, and the model refuses it (see model.py).

Only the parts of an entry named here are shown, so nothing personal that a later feature stores
can appear by accident."""

from datetime import datetime, time, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.audit.model import AuditLog
from app.modules.audit.schemas import AuditFilters, AuditItem, AuditPage, FilterChoice
from app.modules.content.events import CLUB_TIME
from app.modules.content.pages import PAGES
from app.modules.content.registry import Page
from app.modules.content.service import record_titles
from app.modules.media.model import MediaAsset
from app.modules.roles.permissions import ROLE_DEFINITIONS
from app.modules.users.model import User


ACTIONS = {
    "content.draft_saved": "Saved a draft",
    "content.published": "Published",
    "content.unpublished": "Unpublished",
    "content.restored": "Restored an earlier version",
    "content.deleted": "Deleted a record",
    "content.reordered": "Changed the order",
    "content.order_published": "Published the order",
    "job.draft_created": "Made a job draft from a submission",
    "job.approved": "Approved a submitted job",
    "job.rejected": "Rejected a submitted job",
    "enquiry.updated": "Updated an enquiry",
    "enquiry.deleted": "Deleted an enquiry",
    "enquiry.lead_updated": "Updated a PGDA lead",
    "enquiry.note_added": "Added a note to a PGDA lead",
    "enquiry.leads_exported": "Exported PGDA leads",
    "meta.sync_requested": "Asked for a Meta Ads sync",
    "meta.report_exported": "Exported a Meta Ads report",
    "meta.campaign_linked": "Linked a website campaign to a Meta campaign",
    "meta.campaign_unlinked": "Removed a website campaign's Meta link",
    "meta.credentials_saved": "Saved the Meta details (token not recorded)",
    "meta.credentials_removed": "Disconnected Meta Ads (removed the saved Meta details)",
    "media.uploaded": "Uploaded a file",
    "media.updated": "Edited a file's details",
    "media.made_public": "Made a file public",
    "media.made_private": "Made a file private",
    "media.deleted": "Deleted a file",
    "user.created": "Added an account",
    "user.updated": "Edited an account",
    "user.activated": "Activated an account",
    "user.deactivated": "Deactivated an account",
    "user.password_link_created": "Made a password link",
    "user.password_set": "Set a password with a link",
    "user.password_changed": "Changed their password",
    "user.sessions_ended": "Logged an account out",
}
# By the kind of thing an entry is about. Content is shown under the name of its page.
MODULES = {"enquiry": "Enquiries", "media": "Media Library", "user": "Users & Roles", "meta": "Digital Marketing"}
CONTENT = "content_section"
PAGE_PREFIX = "page:"

_page_slug = func.json_unquote(func.json_extract(AuditLog.changes, "$.page"))
_title = func.json_unquote(func.json_extract(AuditLog.changes, "$.title"))


def filters(db: Session) -> AuditFilters:
    people = db.execute(
        select(User.id, User.full_name)
        .where(User.id.in_(select(AuditLog.user_id).where(AuditLog.user_id.is_not(None)).distinct()))
        .order_by(User.full_name, User.id)
    )
    return AuditFilters(
        modules=[
            *(FilterChoice(value=code, label=label) for code, label in MODULES.items()),
            *(FilterChoice(value=PAGE_PREFIX + page.slug, label=page.title) for page in PAGES.values()),
        ],
        actions=[FilterChoice(value=code, label=label) for code, label in ACTIONS.items()],
        administrators=[FilterChoice(value=str(user_id), label=name) for user_id, name in people],
    )


def _since(days: int) -> datetime:
    """Midnight in Chennai at the start of the last `days` days, today included, in stored time."""
    start = datetime.combine(datetime.now(CLUB_TIME).date() - timedelta(days=days - 1), time())
    return start - CLUB_TIME.utcoffset(None)


def list_entries(
    db: Session,
    page: int,
    page_size: int,
    search: str = "",
    module: str = "",
    action: str = "",
    administrator: int | None = None,
    days: int | None = None,
) -> AuditPage:
    """Newest first. `search` looks in names, actions, modules and titles."""

    conditions = []
    if module.startswith(PAGE_PREFIX):
        conditions += [AuditLog.entity_type == CONTENT, _page_slug == module.removeprefix(PAGE_PREFIX)]
    elif module:
        conditions.append(AuditLog.entity_type == module)
    if action:
        conditions.append(AuditLog.action == action)
    if administrator is not None:
        conditions.append(AuditLog.user_id == administrator)
    if days:
        conditions.append(AuditLog.created_at >= _since(days))
    if words := search.strip().casefold():
        conditions.append(
            or_(
                User.full_name.contains(words, autoescape=True),
                AuditLog.action.in_([code for code, label in ACTIONS.items() if words in label.casefold()]),
                AuditLog.entity_type.in_([code for code, label in MODULES.items() if words in label.casefold()]),
                _page_slug.in_([p.slug for p in PAGES.values() if words in p.title.casefold()]),
                # Text out of JSON is compared letter by letter otherwise.
                func.lower(_title).contains(words, autoescape=True),
            )
        )

    rows = db.execute(
        select(AuditLog, User.full_name)
        .outerjoin(User, User.id == AuditLog.user_id)
        .where(*conditions)
        .order_by(AuditLog.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    total = db.scalar(
        select(func.count()).select_from(AuditLog).outerjoin(User, User.id == AuditLog.user_id).where(*conditions)
    )
    return AuditPage(items=_describe(db, rows), total=total, page=page, page_size=page_size)


def recent(db: Session, count: int) -> list[AuditItem]:
    return list_entries(db, 1, count).items


def _describe(db: Session, rows) -> list[AuditItem]:

    def ids(entity_type: str) -> set[int]:
        return {entry.entity_id for entry, _ in rows if entry.entity_type == entity_type}

    def names(column_id, column_name, wanted: set[int]) -> dict[int, str]:
        return {key: name for key, name in db.execute(select(column_id, column_name).where(column_id.in_(wanted)))}

    records = record_titles(db, ids(CONTENT))
    files = names(MediaAsset.id, MediaAsset.title, ids("media"))
    people = names(User.id, User.full_name, ids("user"))

    def about(entry: AuditLog) -> tuple[str, str]:
        """The module, and a few words about what the entry is about."""
        stored: dict[str, Any] = entry.changes or {}
        if entry.entity_type == CONTENT:
            page = PAGES.get(stored.get("page"))
            return page.title if page else "Website content", _content(stored, page, records.get(entry.entity_id))
        module = MODULES.get(entry.entity_type, "CMS")
        if entry.entity_type == "media":
            title = stored.get("title")
            return module, title if isinstance(title, str) else files.get(entry.entity_id, "Deleted file")
        if entry.entity_type == "user":
            return module, ". ".join([people.get(entry.entity_id, "Removed account"), *_account(stored)])
        if entry.entity_type == "enquiry":
            moved = stored.get("status")
            moved = f", {moved[0]} to {moved[1]}" if isinstance(moved, list) else ""
            return module, f"Enquiry {entry.entity_id}{moved}"
        if entry.entity_type == "meta":
            if "utm_campaign" in stored:
                return module, f"{stored['utm_campaign']} to campaign {stored.get('campaign', '')}"
            span = f"{stored.get('from', '')} to {stored.get('to', '')}" if stored.get("from") else ""
            return module, ", ".join(str(p) for p in (stored.get("format", "").upper(), span) if p)
        return module, ""

    items = []
    for entry, name in rows:
        module, detail = about(entry)
        items.append(
            AuditItem(
                id=entry.id,
                created_at=entry.created_at,
                administrator=name,
                action=ACTIONS.get(entry.action, "Other change"),
                module=module,
                detail=detail,
            )
        )
    return items


def _content(stored: dict[str, Any], page: Page | None, record_title: str | None) -> str:
    if page is None:
        return ""
    if collection := page.collection(stored.get("collection", "")):
        return collection.label
    if title := stored.get("title") or record_title:
        return title
    section = page.section(stored.get("section", ""))
    return section.label if section else ""


def _account(stored: dict[str, Any]) -> list[str]:
    """What changed on an account, without the new name or address."""

    def role_name(code: str) -> str:
        return ROLE_DEFINITIONS[code][0] if code in ROLE_DEFINITIONS else code

    parts = []
    role = stored.get("role")
    if isinstance(role, list):
        parts.append(f"Role changed from {role_name(role[0])} to {role_name(role[1])}")
    elif role:
        parts.append(f"Role {role_name(role)}")
    labels = {"full_name": "Name", "email": "Email"}
    if fields := [labels[name] for name in stored.get("fields", []) if name in labels]:
        parts.append(f"{' and '.join(fields)} changed")
    return parts
