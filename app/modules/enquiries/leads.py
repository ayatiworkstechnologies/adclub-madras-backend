"""PGDA leads: the PGDA enquiries already stored, with the campaign each came from, where it
stands, who follows it up, and reports on them. Spam is never a lead.

Dates chosen in the CMS are days in India time; enquiries are stored in UTC."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from app.modules.audit.service import record
from app.modules.auth.service import AuthenticatedUser, utc_now
from app.modules.enquiries.model import (
    LEAD_STATUS_LABELS,
    UTM_FIELDS,
    Enquiry,
    EnquiryNote,
    EnquirySource,
    EnquiryStatus,
    LeadStatus,
)
from app.modules.enquiries.schemas import (
    Campaign,
    CampaignReport,
    Count,
    FilterChoices,
    LeadDetail,
    LeadItem,
    LeadNote,
    LeadPage,
    LeadUpdate,
    StaffMember,
    TrendPoint,
)
from app.modules.roles.model import Permission, RolePermission, UserRole
from app.modules.roles.permissions import PermissionCode
from app.modules.users.model import User


IST = timezone(timedelta(hours=5, minutes=30), "IST")
DIRECT = "Direct / Unattributed"
NO_CAMPAIGN = "No campaign"
# Filter value for leads with no source or no campaign: real UTM values never contain it.
NONE = "__none__"
EXPORT_LIMIT = 10_000


class NotAStaffMember(Exception):
    """The person to assign is not an active user who can see enquiries."""


@dataclass
class LeadFilters:
    search: str = ""
    lead_status: LeadStatus | None = None
    source: str = ""  # a utm_source, or NONE
    campaign: str = ""  # a utm_campaign, or NONE
    assigned: str = ""  # a user id, or NONE
    date_from: date | None = None
    date_to: date | None = None


def _utc(day: date) -> datetime:
    """Midnight at the start of `day` in India, as naive UTC like the stored times."""
    return datetime.combine(day, time(), IST).astimezone(timezone.utc).replace(tzinfo=None)


def local_day(moment: datetime) -> date:
    return moment.replace(tzinfo=timezone.utc).astimezone(IST).date()


def _is_lead() -> list[ColumnElement[bool]]:
    return [Enquiry.source == EnquirySource.PGDA, Enquiry.status != EnquiryStatus.SPAM]


def _period(date_from: date | None, date_to: date | None) -> list[ColumnElement[bool]]:
    where = []
    if date_from:
        where.append(Enquiry.created_at >= _utc(date_from))
    if date_to:
        where.append(Enquiry.created_at < _utc(date_to + timedelta(days=1)))
    return where


def _value(column, value: str) -> ColumnElement[bool]:
    return column == ("" if value == NONE else value)


def _conditions(f: LeadFilters) -> list[ColumnElement[bool]]:
    where = [*_is_lead(), *_period(f.date_from, f.date_to)]
    if f.lead_status:
        where.append(Enquiry.lead_status == f.lead_status)
    if f.source:
        where.append(_value(Enquiry.utm_source, f.source))
    if f.campaign:
        where.append(_value(Enquiry.utm_campaign, f.campaign))
    if f.assigned == NONE:
        where.append(Enquiry.assigned_to.is_(None))
    elif f.assigned.isdecimal():
        where.append(Enquiry.assigned_to == int(f.assigned))
    if search := f.search.strip():
        searched = (Enquiry.name, Enquiry.email, Enquiry.profile, Enquiry.note, *(getattr(Enquiry, n) for n in UTM_FIELDS))
        found = [c.contains(search, autoescape=True) for c in searched]
        digits = "".join(c for c in search if c.isdecimal() and c.isascii())
        if digits and not any(c.isalpha() for c in search):
            found.append(Enquiry.mobile.contains(digits))
        where.append(or_(*found))
    return where


def campaign_of(enquiry: Enquiry) -> Campaign:
    return Campaign(**{name.removeprefix("utm_"): getattr(enquiry, name) for name in UTM_FIELDS})


def source_label(value: str) -> str:
    return value or DIRECT


def campaign_label(value: str) -> str:
    return value or NO_CAMPAIGN


def _names(db: Session, ids: Iterable[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(wanted))).all())


def _note_counts(db: Session, ids: list[int]) -> dict[int, int]:
    if not ids:
        return {}
    rows = db.execute(
        select(EnquiryNote.enquiry_id, func.count()).where(EnquiryNote.enquiry_id.in_(ids)).group_by(EnquiryNote.enquiry_id)
    ).all()
    return dict(rows)


def _item(e: Enquiry, names: dict[int, str], notes: dict[int, int], cls=LeadItem, **more) -> LeadItem:
    return cls(
        id=e.id,
        status=e.status,
        lead_status=e.lead_status or LeadStatus.NEW,
        name=e.name,
        email=e.email,
        mobile=e.mobile,
        profile=e.profile,
        campaign=campaign_of(e),
        assigned_to=StaffMember(id=e.assigned_to, full_name=names.get(e.assigned_to, "")) if e.assigned_to else None,
        follow_up_on=e.follow_up_on,
        notes=notes.get(e.id, 0),
        created_at=e.created_at,
        handled_at=e.handled_at,
        handled_by=names.get(e.handled_by) if e.handled_by else None,
        notify_status=e.notify_status,
        **more,
    )


def _found(db: Session, f: LeadFilters, limit: int, offset: int = 0) -> list[Enquiry]:
    return list(
        db.scalars(
            select(Enquiry).where(*_conditions(f)).order_by(Enquiry.created_at.desc(), Enquiry.id.desc()).limit(limit).offset(offset)
        )
    )


def list_leads(db: Session, f: LeadFilters, page: int, page_size: int) -> LeadPage:
    """Newest first."""
    rows = _found(db, f, page_size, (page - 1) * page_size)
    names = _names(db, [e.assigned_to for e in rows] + [e.handled_by for e in rows])
    notes = _note_counts(db, [e.id for e in rows])
    total = db.scalar(select(func.count()).select_from(Enquiry).where(*_conditions(f)))
    return LeadPage(items=[_item(e, names, notes) for e in rows], total=total, page=page, page_size=page_size)


def get_lead(db: Session, enquiry_id: int) -> Enquiry | None:
    e = db.get(Enquiry, enquiry_id)
    return e if e is not None and e.source == EnquirySource.PGDA else None


def detail(db: Session, e: Enquiry) -> LeadDetail:
    history = list(db.scalars(select(EnquiryNote).where(EnquiryNote.enquiry_id == e.id).order_by(EnquiryNote.created_at.desc(), EnquiryNote.id.desc())))
    names = _names(db, [e.assigned_to, e.handled_by, *(n.author_id for n in history)])
    return _item(
        e,
        names,
        {e.id: len(history)},
        cls=LeadDetail,
        note=e.note,
        history=[LeadNote(id=n.id, body=n.body, author=names.get(n.author_id), created_at=n.created_at) for n in history],
    )


def staff(db: Session) -> list[StaffMember]:
    """Active users who can see enquiries: the people a lead can be assigned to."""
    can_see = (
        select(UserRole.user_id)
        .join(RolePermission, RolePermission.role_id == UserRole.role_id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(Permission.code == PermissionCode.ENQUIRIES_VIEW)
    )
    rows = db.execute(select(User.id, User.full_name).where(User.is_active.is_(True), User.id.in_(can_see)).order_by(User.full_name)).all()
    return [StaffMember(id=i, full_name=n) for i, n in rows]


def update(db: Session, identity: AuthenticatedUser, e: Enquiry, changes: LeadUpdate) -> LeadDetail:
    wanted = changes.model_dump(exclude_unset=True)
    if wanted.get("assigned_to") is not None and wanted["assigned_to"] not in {s.id for s in staff(db)}:
        raise NotAStaffMember
    changed = {name: value for name, value in wanted.items() if getattr(e, name) != value}
    if changed:
        logged = {name: [str(getattr(e, name)) if getattr(e, name) is not None else None, str(v) if v is not None else None] for name, v in changed.items()}
        for name, value in changed.items():
            setattr(e, name, value)
        # A lead that someone has acted on is no longer waiting in the Enquiries inbox.
        if e.lead_status != LeadStatus.NEW and e.status == EnquiryStatus.NEW:
            e.status = EnquiryStatus.CONTACTED
            logged["status"] = [EnquiryStatus.NEW, EnquiryStatus.CONTACTED]
        e.handled_at = utc_now()
        e.handled_by = identity.user.id
        record(db, identity, "enquiry.lead_updated", "enquiry", e.id, logged)
        db.commit()
    return detail(db, e)


def add_note(db: Session, identity: AuthenticatedUser, e: Enquiry, body: str) -> LeadDetail:
    now = utc_now()
    db.add(EnquiryNote(enquiry_id=e.id, author_id=identity.user.id, body=body, created_at=now))
    e.handled_at = now
    e.handled_by = identity.user.id
    # The audit log outlives the lead, so it says that a note was added, not what it said.
    record(db, identity, "enquiry.note_added", "enquiry", e.id, {"note": "added"})
    db.commit()
    return detail(db, e)


def choices(db: Session) -> FilterChoices:
    def distinct(column) -> list[str]:
        values = db.scalars(select(column).where(*_is_lead()).distinct()).all()
        return sorted(values, key=lambda v: (v == "", v.lower()))

    return FilterChoices(sources=distinct(Enquiry.utm_source), campaigns=distinct(Enquiry.utm_campaign))


# --- Exports ---------------------------------------------------------------------------------

LEAD_COLUMNS = (
    "Reference", "Received (IST)", "Name", "Email", "Mobile", "Profile", "Lead status", "Assigned to",
    "Follow-up date", "Source", "Medium", "Campaign", "Content", "Term", "Follow-up notes", "Latest note",
)


def export_rows(db: Session, identity: AuthenticatedUser, f: LeadFilters, kind: str) -> list[list]:
    rows = _found(db, f, EXPORT_LIMIT)
    names = _names(db, [e.assigned_to for e in rows])
    ids = [e.id for e in rows]
    notes = _note_counts(db, ids)
    latest: dict[int, str] = {}
    if ids:
        for n in db.scalars(select(EnquiryNote).where(EnquiryNote.enquiry_id.in_(ids)).order_by(EnquiryNote.created_at, EnquiryNote.id)):
            latest[n.enquiry_id] = n.body
    # Who took personal details out of the CMS, and which ones; not the details themselves.
    record(db, identity, "enquiry.leads_exported", "enquiry", 0, {"format": kind, "rows": len(rows), "filters": _described(f)})
    db.commit()
    return [
        [
            e.id,
            local_moment(e.created_at),
            e.name,
            e.email,
            e.mobile,
            e.profile,
            LEAD_STATUS_LABELS[LeadStatus(e.lead_status or LeadStatus.NEW)],
            names.get(e.assigned_to, "") if e.assigned_to else "",
            e.follow_up_on.isoformat() if e.follow_up_on else "",
            source_label(e.utm_source),
            e.utm_medium,
            e.utm_campaign,
            e.utm_content,
            e.utm_term,
            notes.get(e.id, 0),
            latest.get(e.id, ""),
        ]
        for e in rows
    ]


def local_moment(moment: datetime) -> str:
    return moment.replace(tzinfo=timezone.utc).astimezone(IST).strftime("%Y-%m-%d %H:%M")


def _described(f: LeadFilters) -> dict:
    return {
        k: (v.isoformat() if isinstance(v, date) else str(v))
        for k, v in vars(f).items()
        if v not in ("", None)
    }


# --- Reports ---------------------------------------------------------------------------------

def _week(day: date) -> date:
    return day - timedelta(days=day.weekday())  # Monday


def _month(day: date) -> date:
    return day.replace(day=1)


def _next_month(day: date) -> date:
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1)


def _trend(days: list[tuple[date, bool]], first: date, last: date, start, step) -> list[TrendPoint]:
    leads: dict[date, int] = defaultdict(int)
    enrolled: dict[date, int] = defaultdict(int)
    for day, won in days:
        leads[start(day)] += 1
        enrolled[start(day)] += won
    points, cursor = [], start(first)
    while cursor <= last:
        points.append(TrendPoint(start=cursor, leads=leads[cursor], enrolled=enrolled[cursor]))
        cursor = step(cursor)
    return points


def report(db: Session, date_from: date | None, date_to: date | None, source: str = "", campaign: str = "") -> CampaignReport:
    """Counts of the leads in the period, by status, source, campaign and over time. Everything
    is counted from the stored enquiries."""
    f = LeadFilters(source=source, campaign=campaign, date_from=date_from, date_to=date_to)
    rows = db.execute(
        select(Enquiry.created_at, Enquiry.lead_status, Enquiry.utm_source, Enquiry.utm_campaign).where(*_conditions(f))
    ).all()
    won = [r.lead_status == LeadStatus.ENROLLED for r in rows]
    total, enrolled = len(rows), sum(won)

    def counted(key_of, label_of, order=None) -> list[Count]:
        leads: dict[str, int] = defaultdict(int)
        wins: dict[str, int] = defaultdict(int)
        for r, w in zip(rows, won, strict=True):
            leads[key_of(r)] += 1
            wins[key_of(r)] += w
        keys = order if order is not None else sorted(leads, key=lambda k: (-leads[k], k == "", k.lower()))
        return [Count(key=k or NONE, label=label_of(k), leads=leads[k], enrolled=wins[k]) for k in keys]

    by_status = counted(lambda r: r.lead_status or LeadStatus.NEW, lambda k: LEAD_STATUS_LABELS[LeadStatus(k)], order=[s.value for s in LeadStatus])

    days = [(local_day(r.created_at), w) for r, w in zip(rows, won, strict=True)]
    today = local_day(utc_now())
    first = date_from or min((d for d, _ in days), default=today)
    last = date_to or today
    if first > last:
        first = last
    # A very long period is shown by week and month only.
    daily = _trend(days, first, last, lambda d: d, lambda d: d + timedelta(days=1)) if (last - first).days <= 366 else []
    return CampaignReport(
        date_from=date_from,
        date_to=date_to,
        total=total,
        enrolled=enrolled,
        conversion=round(enrolled / total, 4) if total else None,
        by_status=by_status,
        by_source=counted(lambda r: r.utm_source, source_label),
        by_campaign=counted(lambda r: r.utm_campaign, campaign_label),
        daily=daily,
        weekly=_trend(days, first, last, _week, lambda d: d + timedelta(days=7)),
        monthly=_trend(days, first, last, _month, _next_month),
    )


def report_sheets(r: CampaignReport, source: str, campaign: str) -> list[tuple[str, list[str], list[list]]]:
    def pct(part: int, whole: int) -> str:
        return f"{part / whole:.1%}" if whole else "—"

    period = f"{r.date_from or 'first lead'} to {r.date_to or 'today'}"
    summary = [
        ["Period (IST)", period],
        ["Source", source_label("" if source == NONE else source) if source else "All sources"],
        ["Campaign", campaign_label("" if campaign == NONE else campaign) if campaign else "All campaigns"],
        ["Total leads", r.total],
        ["Enrolled", r.enrolled],
        ["Enrolment conversion rate", pct(r.enrolled, r.total)],
    ]
    breakdown = ["Leads", "Enrolled", "Conversion rate"]
    trend = ["Leads", "Enrolled"]
    return [
        ("Summary", ["Measure", "Value"], summary),
        ("By status", ["Lead status", "Leads"], [[c.label, c.leads] for c in r.by_status]),
        ("By source", ["Source", *breakdown], [[c.label, c.leads, c.enrolled, pct(c.enrolled, c.leads)] for c in r.by_source]),
        ("By campaign", ["Campaign", *breakdown], [[c.label, c.leads, c.enrolled, pct(c.enrolled, c.leads)] for c in r.by_campaign]),
        ("Daily", ["Day", *trend], [[p.start.isoformat(), p.leads, p.enrolled] for p in r.daily]),
        ("Weekly", ["Week starting (Monday)", *trend], [[p.start.isoformat(), p.leads, p.enrolled] for p in r.weekly]),
        ("Monthly", ["Month", *trend], [[p.start.strftime("%Y-%m"), p.leads, p.enrolled] for p in r.monthly]),
    ]
