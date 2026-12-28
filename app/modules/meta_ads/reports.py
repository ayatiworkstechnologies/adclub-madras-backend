"""Meta Ads figures for the CMS, from the stored copy of Meta's results and the PGDA enquiries.

Two kinds of lead are kept apart and never added together:
- Meta-reported leads: what Meta counts as its "Leads" result.
- Website leads: PGDA enquiries whose link came from a Meta ad, counted on the website, with
  their enrolments from PGDA Leads.

Days are in the ad account's time zone; money is in its currency. A figure Meta did not report,
or a rate with nothing to divide by, is None, shown as "—"; it is never turned into 0."""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.auth.service import utc_now
from app.modules.enquiries.model import Enquiry, EnquirySource, EnquiryStatus, LeadStatus
from app.modules.meta_ads import credentials, sync
from app.modules.meta_ads.client import MetaClient
from app.modules.meta_ads.model import (
    ALL_PLATFORMS,
    Level,
    MetaAccount,
    MetaAd,
    MetaAdSet,
    MetaCampaign,
    MetaCampaignLink,
    MetaInsight,
    MetaSyncRun,
    RunStatus,
)
from app.modules.meta_ads.schemas import (
    AccountInfo,
    AdRow,
    AdSetRow,
    CampaignChoice,
    CampaignDetail,
    CampaignLinkItem,
    CampaignRow,
    ConnectionStatus,
    IntegrationSettings,
    Metrics,
    PlatformRow,
    Point,
    Report,
    SyncRunItem,
    UnlinkedValue,
)
from app.modules.users.model import User


STALE_AFTER = timedelta(hours=7)
DAILY_LIMIT = 366
# What to put in each Meta ad's "URL parameters" (Ad > Destination > Build a URL parameter).
URL_PARAMETERS = (
    "utm_source={{site_source_name}}&utm_medium=paid_social&utm_campaign={{campaign.name}}&utm_content={{ad.name}}"
    "&meta_campaign_id={{campaign.id}}&meta_adset_id={{adset.id}}&meta_ad_id={{ad.id}}"
)

ACCOUNT_STATUS = {1: "Active", 2: "Disabled", 3: "Unsettled", 7: "Pending risk review", 8: "Pending settlement", 9: "In grace period", 100: "Pending closure", 101: "Closed"}
PLATFORMS = {"facebook": "Facebook", "instagram": "Instagram", "audience_network": "Audience Network", "messenger": "Messenger", "threads": "Threads", "unknown": "Other"}
# Meta's {{site_source_name}} in a website lead's utm_source
SITE_SOURCES = {"fb": "facebook", "facebook": "facebook", "ig": "instagram", "instagram": "instagram", "an": "audience_network", "msg": "messenger"}


# --- Connection ----------------------------------------------------------------------------------

def connection(db: Session) -> ConnectionStatus:
    account = db.scalar(select(MetaAccount).limit(1))
    current = sync.running(db)
    last = db.scalar(select(MetaSyncRun).where(MetaSyncRun.status != RunStatus.RUNNING).order_by(MetaSyncRun.id.desc()).limit(1))
    success = db.scalar(select(MetaSyncRun.finished_at).where(MetaSyncRun.status == RunStatus.SUCCEEDED).order_by(MetaSyncRun.id.desc()).limit(1))
    loaded = credentials.load(db)
    configured = loaded.config.meta_configured
    if not configured:
        state = "not_configured"
    elif current is not None:
        state = "syncing"
    elif last is None:
        state = "never_synced"
    elif last.status == RunStatus.FAILED and last.error_code in ("token", "permission"):
        state = "needs_reconnecting"
    elif last.status in (RunStatus.FAILED, RunStatus.PARTIAL):
        state = "error"
    else:
        state = "connected"

    warnings: list[str] = []
    scopes = account.token_scopes if account else None
    if scopes is not None:
        if "ads_read" not in scopes:
            warnings.append("The token does not have ads_read, which reading results needs.")
        if "ads_management" in scopes:
            warnings.append("The token can also change ads (ads_management). A token with ads_read only is enough, and safer.")
    if account and account.token_expires_at and account.token_expires_at - utc_now() < timedelta(days=14):
        warnings.append("The access token expires within 14 days. Make a new one before then.")
    if loaded.unreadable:
        warnings.append("The Meta details saved in Integration Settings can no longer be read on this server. Enter them again.")
    if configured and account and account.account_id != loaded.config.META_AD_ACCOUNT_ID:
        warnings.append("The server now names another ad account. Its figures replace these at the next sync.")

    return ConnectionStatus(
        state=state,
        configured=configured,
        api_version=settings.META_API_VERSION,
        account=AccountInfo(
            id=f"act_{account.account_id}",
            name=account.name,
            currency=account.currency,
            timezone=account.timezone_name,
            status=ACCOUNT_STATUS.get(account.account_status or 0, "Unknown"),
        ) if account else None,
        running=current is not None,
        last_success_at=success,
        last_attempt_at=last.finished_at if last else None,
        last_error=last.message if last and last.status != RunStatus.SUCCEEDED else None,
        stale=success is None or utc_now() - success > STALE_AFTER,
        coverage_from=account.synced_from if account else None,
        coverage_to=account.synced_to if account else None,
        token_expires_at=account.token_expires_at if account else None,
        token_never_expires=account.token_never_expires if account else None,
        scopes=scopes,
        warnings=warnings,
    )


# --- Sums ----------------------------------------------------------------------------------------

@dataclass
class Sums:
    spend: Decimal | None = None
    impressions: int | None = None
    clicks: int | None = None
    link_clicks: int | None = None
    leads: int | None = None
    reach: int | None = None

    def add(self, other: "Sums") -> "Sums":
        def plus(a, b):
            return b if a is None else a if b is None else a + b

        return Sums(*(plus(getattr(self, f), getattr(other, f)) for f in ("spend", "impressions", "clicks", "link_clicks", "leads", "reach")))


@dataclass
class Website:
    """Website leads, and how many of them are now at each later stage (their current status)."""

    leads: int = 0
    contacted: int = 0
    follow_up: int = 0
    applied: int = 0
    enrolled: int = 0

    def add(self, status: str) -> None:
        self.leads += 1
        self.contacted += status == LeadStatus.CONTACTED
        self.follow_up += status == LeadStatus.FOLLOW_UP
        self.applied += status == LeadStatus.APPLIED
        self.enrolled += status == LeadStatus.ENROLLED


def _number(value) -> int | None:
    return None if value is None else int(value)


def _sums(row) -> Sums:
    return Sums(
        spend=None if row.spend is None else Decimal(row.spend),
        impressions=_number(row.impressions),
        clicks=_number(row.clicks),
        link_clicks=_number(row.link_clicks),
        leads=_number(row.leads),
        reach=_number(row.reach),
    )


def _ratio(part, whole, digits: int) -> float | None:
    if part is None or whole is None or whole == 0:
        return None
    return round(float(Decimal(part) / Decimal(whole)), digits)




def _delivered(s: Sums | None, stored: bool) -> Sums:
    """No row at all over stored days means no delivery: nothing spent, shown or clicked. Leads
    stay missing, as Meta reports none. A figure Meta left out of a row it sent stays missing."""
    if s is None:
        return Sums(spend=Decimal(0), impressions=0, clicks=0, link_clicks=0, reach=0) if stored else Sums()
    return s


def metrics(s: Sums | None, web: Website | None = None, stored: bool = False) -> Metrics:
    s = _delivered(s, stored)
    web = web or Website()
    return Metrics(
        spend=None if s.spend is None else float(s.spend),
        impressions=s.impressions,
        clicks=s.clicks,
        link_clicks=s.link_clicks,
        ctr=_ratio(s.link_clicks, s.impressions, 6),
        cpc=_ratio(s.spend, s.link_clicks, 2),
        meta_leads=s.leads,
        meta_cpl=_ratio(s.spend, s.leads, 2),
        website_leads=web.leads,
        contacted=web.contacted,
        follow_up=web.follow_up,
        applied=web.applied,
        enrolled=web.enrolled,
        website_cpl=_ratio(s.spend, web.leads, 2),
        cost_per_enrolment=_ratio(s.spend, web.enrolled, 2),
        conversion=_ratio(web.enrolled, web.leads, 4),
    )


def _grouped(db: Session, keys: list, where: list[ColumnElement[bool]]) -> dict:
    """Sums of the stored rows, by the given columns."""
    columns = [
        func.sum(MetaInsight.spend).label("spend"),
        func.sum(MetaInsight.impressions).label("impressions"),
        func.sum(MetaInsight.clicks).label("clicks"),
        func.sum(MetaInsight.link_clicks).label("link_clicks"),
        func.sum(MetaInsight.leads).label("leads"),
        func.sum(MetaInsight.reach).label("reach"),
    ]
    rows = db.execute(select(*keys, *columns).where(*where).group_by(*keys)).all()
    return {tuple(r[: len(keys)]) if len(keys) > 1 else r[0]: _sums(r) for r in rows}


def _period(level: Level, first: date, last: date, campaign: str = "", platform: str | None = ALL_PLATFORMS) -> list[ColumnElement[bool]]:
    where = [MetaInsight.level == level, MetaInsight.day >= first, MetaInsight.day <= last]
    where.append(MetaInsight.platform == ALL_PLATFORMS if platform == ALL_PLATFORMS else MetaInsight.platform != ALL_PLATFORMS)
    if campaign:
        where.append(MetaInsight.campaign_id == campaign)
    return where


# --- Website leads -------------------------------------------------------------------------------

@dataclass
class Attributed:
    day: date
    campaign_id: str
    adset_id: str
    ad_id: str
    platform: str
    status: str

    @property
    def enrolled(self) -> bool:
        return self.status == LeadStatus.ENROLLED


@dataclass
class Matcher:
    """Which Meta campaign a website lead came from: the ID in its link; a utm_campaign that is a
    campaign's ID; one staff linked; or one that is a campaign's name."""

    ids: set[str]
    links: dict[str, str]
    names: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, db: Session) -> "Matcher":
        rows = db.execute(select(MetaCampaign.id, MetaCampaign.name)).all()
        counted: dict[str, list[str]] = defaultdict(list)
        for cid, name in rows:
            if name.strip():
                counted[name.strip().lower()].append(cid)
        names = {n: ids[0] for n, ids in counted.items() if len(ids) == 1}
        return cls({cid for cid, _ in rows}, sync.links(db), names)

    def campaign(self, e) -> str | None:
        if e.meta_campaign_id:
            return e.meta_campaign_id
        value = e.utm_campaign.strip()
        if not value:
            return None
        if value in self.ids:
            return value
        return self.links.get(value) or self.names.get(value.lower())


def _pgda() -> list[ColumnElement[bool]]:
    return [Enquiry.source == EnquirySource.PGDA, Enquiry.status != EnquiryStatus.SPAM]


def website_leads(db: Session, account: MetaAccount | None, first: date, last: date) -> list[Attributed]:
    zone = sync.account_zone(account)
    rows = db.execute(
        select(
            Enquiry.created_at, Enquiry.lead_status, Enquiry.utm_source, Enquiry.utm_campaign,
            Enquiry.meta_campaign_id, Enquiry.meta_adset_id, Enquiry.meta_ad_id,
        ).where(*_pgda(), Enquiry.created_at >= sync.utc_start(first, zone), Enquiry.created_at < sync.utc_start(last + timedelta(days=1), zone))
    ).all()
    match = Matcher.load(db)
    found = []
    for r in rows:
        cid = match.campaign(r)
        if cid is None:
            continue
        day = r.created_at.replace(tzinfo=timezone.utc).astimezone(zone).date()
        found.append(Attributed(day, cid, r.meta_adset_id, r.meta_ad_id, SITE_SOURCES.get(r.utm_source.strip().lower(), ""), r.lead_status))
    return found


# --- Trends --------------------------------------------------------------------------------------

def _week(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _month(day: date) -> date:
    return day.replace(day=1)


def _points(days: dict[date, Sums], web: dict[date, Website], first: date, last: date, low: date | None, high: date | None, start: Callable[[date], date], with_reach: bool) -> list[Point]:
    buckets: dict[date, list[date]] = defaultdict(list)
    day = first
    while day <= last:
        buckets[start(day)].append(day)
        day += timedelta(days=1)
    points = []
    for begins, members in buckets.items():
        stored = [d for d in members if low is not None and high is not None and low <= d <= high]
        rows = [days[d] for d in stored if d in days]
        total = Sums()
        for s in rows:
            total = total.add(s)
        # Stored days without a row had no delivery: zero, not missing.
        total = _delivered(total if rows else None, bool(stored))
        w = Website()
        for d in members:
            if d in web:
                w.leads += web[d].leads
                w.enrolled += web[d].enrolled
        points.append(Point(
            start=begins,
            synced=bool(stored),
            spend=None if not stored or total.spend is None else float(total.spend),
            impressions=total.impressions if stored else None,
            reach=(total.reach if stored else None) if with_reach else None,
            link_clicks=total.link_clicks if stored else None,
            meta_leads=total.leads if stored else None,
            website_leads=w.leads,
            enrolled=w.enrolled,
        ))
    return points


def default_period(db: Session) -> tuple[date, date]:
    today = sync.account_today(db.scalar(select(MetaAccount).limit(1)))
    return today - timedelta(days=29), today


def _complete(account: MetaAccount | None, first: date, last: date) -> bool:
    return bool(account and account.synced_from and account.synced_to and account.synced_from <= first and last <= account.synced_to)


def _overlaps(account: MetaAccount | None, first: date, last: date) -> bool:
    return bool(account and account.synced_from and account.synced_to and account.synced_from <= last and first <= account.synced_to)


def _counts(db: Session, model, column) -> dict[str, int]:
    return dict(db.execute(select(column, func.count()).select_from(model).group_by(column)).all())


# --- The report ----------------------------------------------------------------------------------

def report(db: Session, first: date, last: date, campaign: str = "", client: MetaClient | None = None) -> Report:
    account = db.scalar(select(MetaAccount).limit(1))
    status = connection(db)
    stored = _overlaps(account, first, last)

    by_campaign = _grouped(db, [MetaInsight.campaign_id], _period(Level.CAMPAIGN, first, last, campaign))
    by_day = _grouped(db, [MetaInsight.day], _period(Level.CAMPAIGN, first, last, campaign))
    # A day's reach: the campaign's own, or the account's (campaigns' reach overlaps)
    if not campaign:
        reach_days = _grouped(db, [MetaInsight.day], _period(Level.ACCOUNT, first, last))
        for day, s in by_day.items():
            s.reach = reach_days[day].reach if day in reach_days else None
    by_platform = _grouped(db, [MetaInsight.platform], _period(Level.CAMPAIGN, first, last, campaign, platform=None))

    leads = [a for a in website_leads(db, account, first, last) if not campaign or a.campaign_id == campaign]
    web_campaign: dict[str, Website] = defaultdict(Website)
    web_day: dict[date, Website] = defaultdict(Website)
    web_platform: dict[str, Website] = defaultdict(Website)
    total_web = Website()
    for a in leads:
        web_campaign[a.campaign_id].add(a.status)
        web_day[a.day].add(a.status)
        if a.platform:
            web_platform[a.platform].add(a.status)
        total_web.add(a.status)

    # No rows over stored days: nothing was delivered (0 spent), as for a single campaign
    totals: Sums | None = None
    for s in by_campaign.values():
        totals = (totals or Sums()).add(s)
    if totals is not None:
        totals.reach = None

    known = {c.id: c for c in db.scalars(select(MetaCampaign))}
    adsets = _counts(db, MetaAdSet, MetaAdSet.campaign_id)
    ads = _counts(db, MetaAd, MetaAd.campaign_id)
    ids = set(known) | set(by_campaign) | set(web_campaign)
    if campaign:
        ids &= {campaign}
    campaigns = [
        CampaignRow(
            id=cid,
            name=known[cid].name if cid in known else f"Campaign {cid}",
            objective=known[cid].objective if cid in known else "",
            status=known[cid].status if cid in known else "",
            effective_status=known[cid].effective_status if cid in known else "",
            adsets=adsets.get(cid, 0),
            ads=ads.get(cid, 0),
            metrics=metrics(by_campaign.get(cid), web_campaign.get(cid), stored),
        )
        for cid in ids
    ]
    campaigns.sort(key=lambda c: (-(c.metrics.spend or 0), -c.metrics.website_leads, c.name.lower()))

    platforms = [
        PlatformRow(key=p, label=PLATFORMS.get(p, p.replace("_", " ").title()), metrics=metrics(s, web_platform.get(p), stored))
        for p, s in sorted(by_platform.items(), key=lambda kv: -(kv[1].spend or 0))
    ]

    reach, reach_at = sync.period_reach(db, campaign or "account", first, last, client)
    low, high = (account.synced_from, account.synced_to) if account else (None, None)
    daily = _points(by_day, web_day, first, last, low, high, lambda d: d, True) if (last - first).days < DAILY_LIMIT else []
    return Report(
        status=status,
        currency=account.currency if account else "",
        timezone=account.timezone_name if account else "",
        date_from=first,
        date_to=last,
        campaign=campaign,
        coverage_from=low,
        coverage_to=high,
        complete=_complete(account, first, last),
        totals=metrics(totals, total_web, stored),
        reach=reach,
        reach_as_of=reach_at,
        daily=daily,
        weekly=_points(by_day, web_day, first, last, low, high, _week, False),
        monthly=_points(by_day, web_day, first, last, low, high, _month, False),
        platforms=platforms,
        campaigns=campaigns,
    )


def campaign_detail(db: Session, campaign_id: str, first: date, last: date, client: MetaClient | None = None) -> CampaignDetail | None:
    c = db.get(MetaCampaign, campaign_id)
    if c is None:
        return None
    account = db.scalar(select(MetaAccount).limit(1))
    stored = _overlaps(account, first, last)
    r = report(db, first, last, campaign_id, client)
    row = next((x for x in r.campaigns if x.id == campaign_id), None) or CampaignRow(
        id=c.id, name=c.name, objective=c.objective, status=c.status, effective_status=c.effective_status, adsets=0, ads=0, metrics=metrics(None)
    )

    leads = [a for a in website_leads(db, account, first, last) if a.campaign_id == campaign_id]
    web_adset: dict[str, Website] = defaultdict(Website)
    web_ad: dict[str, Website] = defaultdict(Website)
    for a in leads:
        if a.adset_id:
            web_adset[a.adset_id].add(a.status)
        if a.ad_id:
            web_ad[a.ad_id].add(a.status)

    set_sums = _grouped(db, [MetaInsight.object_id], _period(Level.ADSET, first, last, campaign_id))
    ad_sums = _grouped(db, [MetaInsight.object_id], _period(Level.AD, first, last, campaign_id))
    sets = {s.id: s for s in db.scalars(select(MetaAdSet).where(MetaAdSet.campaign_id == campaign_id))}
    ads = list(db.scalars(select(MetaAd).where(MetaAd.campaign_id == campaign_id)))
    ads_per_set = defaultdict(int)
    for a in ads:
        ads_per_set[a.adset_id] += 1

    adset_rows = [
        AdSetRow(
            id=sid,
            name=sets[sid].name if sid in sets else f"Ad set {sid}",
            status=sets[sid].status if sid in sets else "",
            effective_status=sets[sid].effective_status if sid in sets else "",
            optimization_goal=sets[sid].optimization_goal if sid in sets else "",
            ads=ads_per_set.get(sid, 0),
            metrics=metrics(set_sums.get(sid), web_adset.get(sid), stored),
        )
        for sid in set(sets) | set(set_sums)
    ]
    adset_rows.sort(key=lambda x: (-(x.metrics.spend or 0), x.name.lower()))
    known_ads = {a.id: a for a in ads}
    ad_rows = [
        AdRow(
            id=aid,
            name=known_ads[aid].name if aid in known_ads else f"Ad {aid}",
            adset_id=known_ads[aid].adset_id if aid in known_ads else "",
            adset_name=sets[known_ads[aid].adset_id].name if aid in known_ads and known_ads[aid].adset_id in sets else "",
            status=known_ads[aid].status if aid in known_ads else "",
            effective_status=known_ads[aid].effective_status if aid in known_ads else "",
            metrics=metrics(ad_sums.get(aid), web_ad.get(aid), stored),
        )
        for aid in set(known_ads) | set(ad_sums)
    ]
    ad_rows.sort(key=lambda x: (-(x.metrics.spend or 0), x.name.lower()))
    return CampaignDetail(
        status=r.status, currency=r.currency, timezone=r.timezone, date_from=first, date_to=last,
        coverage_from=r.coverage_from, coverage_to=r.coverage_to, complete=r.complete, campaign=row,
        start_time=c.start_time, stop_time=c.stop_time, reach=r.reach, reach_as_of=r.reach_as_of,
        adsets=adset_rows, ads=ad_rows, daily=r.daily,
    )


# --- Integration settings ------------------------------------------------------------------------

def integration(db: Session) -> IntegrationSettings:
    runs = list(db.scalars(select(MetaSyncRun).order_by(MetaSyncRun.id.desc()).limit(20)))
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_({r.requested_by for r in runs if r.requested_by}))).all()) if runs else {}
    campaigns = {c.id: c.name for c in db.scalars(select(MetaCampaign).order_by(MetaCampaign.name))}
    links = list(db.scalars(select(MetaCampaignLink).order_by(MetaCampaignLink.utm_campaign)))

    match = Matcher.load(db)
    counts: dict[str, int] = defaultdict(int)
    for value, meta_id in db.execute(select(Enquiry.utm_campaign, Enquiry.meta_campaign_id).where(*_pgda(), Enquiry.utm_campaign != "")).all():
        if not meta_id and match.campaign(_Lead(value)) is None:
            counts[value] += 1
    return IntegrationSettings(
        status=connection(db),
        runs=[
            SyncRunItem(
                id=r.id, kind=r.kind, status=r.status, date_from=r.date_from, date_to=r.date_to, rows=r.rows, error_code=r.error_code,
                message=r.message, requested_by=names.get(r.requested_by) if r.requested_by else None, started_at=r.started_at, finished_at=r.finished_at,
            )
            for r in runs
        ],
        links=[CampaignLinkItem(id=x.id, utm_campaign=x.utm_campaign, campaign_id=x.campaign_id, campaign_name=campaigns.get(x.campaign_id, ""), created_at=x.created_at) for x in links],
        unlinked=[UnlinkedValue(utm_campaign=v, leads=n) for v, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))],
        campaigns=[CampaignChoice(id=i, name=n) for i, n in sorted(campaigns.items(), key=lambda kv: kv[1].lower())],
        url_parameters=URL_PARAMETERS,
    )


@dataclass
class _Lead:
    utm_campaign: str
    meta_campaign_id: str = ""


# --- Exports -------------------------------------------------------------------------------------

def _cell(value):
    """Missing figures stay empty in a spreadsheet, never 0."""
    return "" if value is None else value


def _pct(value: float | None):
    return "" if value is None else f"{value:.2%}"


METRIC_HEAD = ["Spend", "Impressions", "Link clicks", "CTR (link)", "CPC (link)", "Meta-reported leads", "Meta CPL", "Website leads", "Website-lead CPL", "Enrolled", "Enrolment conversion"]


def _metric_cells(m: Metrics) -> list:
    return [_cell(m.spend), _cell(m.impressions), _cell(m.link_clicks), _pct(m.ctr), _cell(m.cpc), _cell(m.meta_leads), _cell(m.meta_cpl), m.website_leads, _cell(m.website_cpl), m.enrolled, _pct(m.conversion)]


def report_sheets(r: Report, campaign_name: str) -> list[tuple[str, list[str], list[list]]]:
    t = r.totals
    currency = r.currency or "account currency"
    summary = [
        ["Period", f"{r.date_from} to {r.date_to} ({r.timezone or 'account time zone'})"],
        ["Campaign", campaign_name or "All campaigns"],
        ["Currency", currency],
        ["Results stored", f"{r.coverage_from} to {r.coverage_to}" if r.coverage_from else "None yet"],
        ["Spend", _cell(t.spend)],
        ["Reach (people, whole period)", _cell(r.reach)],
        ["Impressions", _cell(t.impressions)],
        ["Link clicks", _cell(t.link_clicks)],
        ["CTR (link clicks ÷ impressions)", _pct(t.ctr)],
        ["CPC (spend ÷ link clicks)", _cell(t.cpc)],
        ["Meta-reported leads", _cell(t.meta_leads)],
        ["Meta CPL (spend ÷ Meta-reported leads)", _cell(t.meta_cpl)],
        ["Website leads (PGDA enquiries from Meta ads)", t.website_leads],
        ["Website-lead CPL (spend ÷ website leads)", _cell(t.website_cpl)],
        ["Website leads now Contacted", t.contacted],
        ["Website leads now Follow-up", t.follow_up],
        ["Website leads now Applied", t.applied],
        ["Enrolled", t.enrolled],
        ["Cost per enrolment (spend ÷ enrolled)", _cell(t.cost_per_enrolment)],
        ["Enrolment conversion (enrolled ÷ website leads)", _pct(t.conversion)],
        ["Note", "An empty cell means Meta did not report the figure, or there was nothing to divide by. It is not zero."],
    ]
    trend = ["Spend", "Impressions", "Link clicks", "Meta-reported leads", "Website leads", "Enrolled"]

    def points(rows: list[Point], label) -> list[list]:
        return [[label(p.start), _cell(p.spend), _cell(p.impressions), _cell(p.link_clicks), _cell(p.meta_leads), p.website_leads, p.enrolled] for p in rows]

    return [
        ("Summary", ["Measure", "Value"], summary),
        ("By campaign", ["Campaign ID", "Campaign", "Objective", "Status", *METRIC_HEAD], [[c.id, c.name, c.objective, c.effective_status or c.status, *_metric_cells(c.metrics)] for c in r.campaigns]),
        ("By platform", ["Platform", *METRIC_HEAD[:7]], [[p.label, *_metric_cells(p.metrics)[:7]] for p in r.platforms]),
        ("Website vs Meta leads", ["Campaign", "Meta-reported leads", "Meta CPL", "Website leads", "Website-lead CPL", "Contacted", "Follow-up", "Applied", "Enrolled", "Cost per enrolment", "Enrolment conversion"],
         [[c.name, _cell(c.metrics.meta_leads), _cell(c.metrics.meta_cpl), c.metrics.website_leads, _cell(c.metrics.website_cpl), c.metrics.contacted, c.metrics.follow_up, c.metrics.applied, c.metrics.enrolled, _cell(c.metrics.cost_per_enrolment), _pct(c.metrics.conversion)] for c in r.campaigns]),
        ("Daily", ["Day", "Reach", *trend], [[p.start.isoformat(), _cell(p.reach), *row[1:]] for p, row in zip(r.daily, points(r.daily, str), strict=True)]),
        ("Weekly", ["Week starting (Monday)", *trend], points(r.weekly, lambda d: d.isoformat())),
        ("Monthly", ["Month", *trend], points(r.monthly, lambda d: d.strftime("%Y-%m"))),
    ]
