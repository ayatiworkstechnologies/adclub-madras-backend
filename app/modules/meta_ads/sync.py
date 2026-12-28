"""Copies the ad account's campaigns, ad sets, ads and daily results from Meta into MySQL.

A run reads the account, then its campaigns, ad sets and ads, then the daily results of each
period in turn, newest first (at most 30 days at a time; shorter when Meta asks). A run that
stops part-way so leaves one unbroken run of stored days. A period's results are only
written once all of them have arrived, in one transaction that replaces the stored days of that
period. A failure therefore leaves the last good figures in place. One run at a time, across
every API worker and the scheduled job, by a MySQL lock."""

from collections.abc import Callable, Iterable
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone, tzinfo
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal, engine
from app.modules.auth.service import utc_now
from app.modules.meta_ads.client import Kind, MetaClient, MetaError
from app.modules.meta_ads.model import (
    ALL_PLATFORMS,
    Level,
    MetaAccount,
    MetaAd,
    MetaAdSet,
    MetaCampaign,
    MetaCampaignLink,
    MetaInsight,
    MetaReach,
    MetaSyncRun,
    RunKind,
    RunStatus,
)


LOCK = "adclub_meta_sync"
CHUNK_DAYS = 30
# A run still "running" after this was cut short (the server restarted, say).
RUN_TIMEOUT = timedelta(hours=2)
# Insights Meta keeps: about 37 months.
OLDEST = timedelta(days=37 * 30)
MANUAL_DAYS = 7
MANUAL_PAUSE = timedelta(minutes=5)
IST = timezone(timedelta(hours=5, minutes=30), "IST")

INSIGHT_FIELDS = "campaign_id,campaign_name,adset_id,adset_name,ad_id,ad_name,spend,impressions,reach,clicks,inline_link_clicks,actions"
# Meta's "Leads" result. `lead` already includes the others when Meta sends it.
LEAD_ACTION = "lead"
LEAD_PARTS = ("onsite_conversion.lead_grouped", "offsite_conversion.fb_pixel_lead")


class AlreadyRunning(Exception):
    pass


# --- Time --------------------------------------------------------------------------------------

def account_zone(account: MetaAccount | None) -> tzinfo:
    """The ad account's time zone. Without one (not synced yet), India."""
    if account is None or not account.timezone_name:
        return IST
    try:
        return ZoneInfo(account.timezone_name)
    except (ZoneInfoNotFoundError, ValueError):
        # This server has no time zone data: Meta's offset, as of the last sync.
        return timezone(timedelta(minutes=account.timezone_offset_minutes), account.timezone_name)


def account_today(account: MetaAccount | None) -> date:
    return utc_now().replace(tzinfo=timezone.utc).astimezone(account_zone(account)).date()


def utc_start(day: date, zone: tzinfo) -> datetime:
    """Midnight starting `day` in `zone`, as naive UTC like the stored times."""
    return datetime.combine(day, datetime.min.time(), zone).astimezone(timezone.utc).replace(tzinfo=None)


def _moment(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S%z").astimezone(timezone.utc).replace(tzinfo=None)
    except ValueError:
        return None


# --- Values ------------------------------------------------------------------------------------

def _int(value: object) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(Decimal(str(value)))
    except (InvalidOperation, ValueError):
        return None


def _money(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _text(value: object, size: int) -> str:
    return str(value or "")[:size]


def actions_of(row: dict) -> dict[str, int] | None:
    found = row.get("actions")
    if not isinstance(found, list):
        return None
    out: dict[str, int] = {}
    for a in found:
        if isinstance(a, dict) and isinstance(a.get("action_type"), str) and (n := _int(a.get("value"))) is not None:
            out[a["action_type"]] = n
    return out


def leads_of(actions: dict[str, int] | None) -> int | None:
    """Meta's lead count, or None when Meta reported no lead action at all (as Ads Manager
    shows "—")."""
    if not actions:
        return None
    if LEAD_ACTION in actions:
        return actions[LEAD_ACTION]
    parts = [actions[k] for k in LEAD_PARTS if k in actions]
    return sum(parts) if parts else None


# --- Runs --------------------------------------------------------------------------------------

def _close_stale_runs(db: Session) -> None:
    db.execute(
        update(MetaSyncRun)
        .where(MetaSyncRun.status == RunStatus.RUNNING, MetaSyncRun.started_at < utc_now() - RUN_TIMEOUT)
        .values(status=RunStatus.FAILED, error_code=Kind.UNAVAILABLE, message="The sync stopped before it finished.", finished_at=utc_now())
    )


def running(db: Session) -> MetaSyncRun | None:
    _close_stale_runs(db)
    db.commit()
    return db.scalar(select(MetaSyncRun).where(MetaSyncRun.status == RunStatus.RUNNING).order_by(MetaSyncRun.id.desc()).limit(1))


def default_window(db: Session, days: int) -> tuple[date, date]:
    today = account_today(db.scalar(select(MetaAccount).limit(1)))
    return today - timedelta(days=days - 1), today


def start(db: Session, kind: RunKind, date_from: date, date_to: date, user_id: int | None = None) -> MetaSyncRun:
    """Records a run as started. Refuses while another is running."""
    if running(db):
        raise AlreadyRunning
    run = MetaSyncRun(kind=kind, status=RunStatus.RUNNING, date_from=date_from, date_to=date_to, requested_by=user_id, started_at=utc_now())
    db.add(run)
    db.commit()
    return run


@contextmanager
def _lock():
    """MySQL's named lock, on a connection of its own for the whole run."""
    with engine.connect() as connection:
        got = connection.execute(text("SELECT GET_LOCK(:name, 0)"), {"name": LOCK}).scalar()
        try:
            yield bool(got)
        finally:
            if got:
                connection.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": LOCK})


def _finish(db: Session, run: MetaSyncRun, status: RunStatus, rows: int, error: MetaError | None = None, message: str = "") -> MetaSyncRun:
    run.status = status
    run.rows = rows
    run.finished_at = utc_now()
    if error is not None:
        run.error_code = error.kind
        run.message = error.message[:500]
    elif message:
        run.message = message[:500]
    db.commit()
    return run


def execute(run_id: int, client: MetaClient | None = None, session: Callable[[], Session] = SessionLocal) -> MetaSyncRun:
    """Carries out a started run. Never raises for Meta's failures: they are recorded on it."""
    client = client or MetaClient()
    with session() as db, _lock() as locked:
        run = db.get(MetaSyncRun, run_id)
        if not locked:
            return _finish(db, run, RunStatus.FAILED, 0, message="Another sync was already running.")
        rows, done = 0, 0
        try:
            account = _sync_account(db, client)
            _sync_structure(db, client)
            chunks = list(_chunks(run.date_from, run.date_to, CHUNK_DAYS))[::-1]
            for first, last in chunks:
                written = _sync_period(db, client, first, last)
                rows += written
                done += 1
                _covered(account, first, last)
                db.commit()
        except MetaError as error:
            db.rollback()
            partial = done > 0 and error.kind not in (Kind.TOKEN, Kind.PERMISSION, Kind.CONFIG)
            return _finish(db, run, RunStatus.PARTIAL if partial else RunStatus.FAILED, rows, error)
        except Exception:
            db.rollback()
            _finish(db, run, RunStatus.FAILED, rows, MetaError(Kind.INVALID, "An unexpected error stopped the sync"))
            raise
        return _finish(db, run, RunStatus.SUCCEEDED, rows)


def sync(kind: RunKind, date_from: date | None = None, date_to: date | None = None, client: MetaClient | None = None, user_id: int | None = None) -> MetaSyncRun:
    """Starts and carries out a run, for the scheduled job and the command line."""
    with SessionLocal() as db:
        if date_from is None or date_to is None:
            date_from, date_to = default_window(db, settings.META_SYNC_DAYS)
        oldest = account_today(None) - OLDEST
        run = start(db, kind, max(date_from, oldest), date_to, user_id)
    return execute(run.id, client)


# --- Steps -------------------------------------------------------------------------------------

def _clear_account_data(db: Session) -> None:
    for model in (MetaInsight, MetaReach, MetaAd, MetaAdSet, MetaCampaign, MetaCampaignLink, MetaAccount):
        db.execute(delete(model))


def _sync_account(db: Session, client: MetaClient) -> MetaAccount:
    found = client.get(client.account, {"fields": "name,currency,timezone_name,timezone_offset_hours_utc,account_status"})
    account_id = client.config.META_AD_ACCOUNT_ID
    account = db.scalar(select(MetaAccount).limit(1))
    if account is not None and account.account_id != account_id:
        # Another ad account now: its figures must not mix with the last one's.
        _clear_account_data(db)
        account = None
    if account is None:
        account = MetaAccount(account_id=account_id)
        db.add(account)
    account.name = _text(found.get("name"), 255)
    account.currency = _text(found.get("currency"), 3).upper()
    account.timezone_name = _text(found.get("timezone_name"), 64)
    offset = found.get("timezone_offset_hours_utc")
    account.timezone_offset_minutes = round(float(offset) * 60) if isinstance(offset, (int, float)) else 0
    account.account_status = _int(found.get("account_status"))
    account.checked_at = utc_now()

    token = client.debug_token()
    if token is not None:
        if token.get("is_valid") is False:
            raise MetaError(Kind.TOKEN)
        scopes = token.get("scopes")
        account.token_scopes = sorted(s for s in scopes if isinstance(s, str)) if isinstance(scopes, list) else None
        expires = _int(token.get("expires_at"))
        account.token_never_expires = expires == 0
        account.token_expires_at = datetime.fromtimestamp(expires, timezone.utc).replace(tzinfo=None) if expires else None
    db.commit()
    return account


def _upsert(db: Session, model, item_id: str, values: dict) -> None:
    found = db.get(model, item_id)
    if found is None:
        db.add(model(id=item_id, **values))
    else:
        for name, value in values.items():
            setattr(found, name, value)


def _sync_structure(db: Session, client: MetaClient) -> None:
    now = utc_now()
    for c in client.pages(f"{client.account}/campaigns", {"fields": "id,name,objective,status,effective_status,start_time,stop_time,created_time,updated_time"}):
        if cid := _id(c.get("id")):
            _upsert(db, MetaCampaign, cid, {
                "name": _text(c.get("name"), 400), "objective": _text(c.get("objective"), 64), "status": _text(c.get("status"), 32),
                "effective_status": _text(c.get("effective_status"), 32), "start_time": _moment(c.get("start_time")),
                "stop_time": _moment(c.get("stop_time")), "created_time": _moment(c.get("created_time")),
                "updated_time": _moment(c.get("updated_time")), "synced_at": now,
            })
    for s in client.pages(f"{client.account}/adsets", {"fields": "id,name,campaign_id,status,effective_status,optimization_goal,start_time,end_time,updated_time"}):
        if (sid := _id(s.get("id"))) and (cid := _id(s.get("campaign_id"))):
            _upsert(db, MetaAdSet, sid, {
                "campaign_id": cid, "name": _text(s.get("name"), 400), "status": _text(s.get("status"), 32),
                "effective_status": _text(s.get("effective_status"), 32), "optimization_goal": _text(s.get("optimization_goal"), 64),
                "start_time": _moment(s.get("start_time")), "end_time": _moment(s.get("end_time")),
                "updated_time": _moment(s.get("updated_time")), "synced_at": now,
            })
    for a in client.pages(f"{client.account}/ads", {"fields": "id,name,campaign_id,adset_id,status,effective_status,updated_time"}):
        if (aid := _id(a.get("id"))) and (cid := _id(a.get("campaign_id"))) and (sid := _id(a.get("adset_id"))):
            _upsert(db, MetaAd, aid, {
                "campaign_id": cid, "adset_id": sid, "name": _text(a.get("name"), 400), "status": _text(a.get("status"), 32),
                "effective_status": _text(a.get("effective_status"), 32), "updated_time": _moment(a.get("updated_time")), "synced_at": now,
            })
    db.commit()


def _id(value: object) -> str | None:
    value = str(value or "")
    return value if value.isascii() and value.isdecimal() and len(value) <= 32 else None


def _chunks(first: date, last: date, size: int) -> Iterable[tuple[date, date]]:
    while first <= last:
        end = min(last, first + timedelta(days=size - 1))
        yield first, end
        first = end + timedelta(days=1)


# The queries for one period: (level, breakdown)
QUERIES = ((Level.ACCOUNT, None), (Level.CAMPAIGN, None), (Level.CAMPAIGN, "publisher_platform"), (Level.ADSET, None), (Level.AD, None))


def insights(client: MetaClient, level: Level, first: date, last: date, breakdown: str | None = None, extra: dict | None = None) -> list[dict]:
    params = {
        "level": level,
        "fields": INSIGHT_FIELDS,
        "time_range": {"since": first.isoformat(), "until": last.isoformat()},
        "time_increment": 1,
        # The same attribution as Ads Manager shows
        "use_unified_attribution_setting": "true",
        "limit": 500,
        **(extra or {}),
    }
    if breakdown:
        params["breakdowns"] = breakdown
    return list(client.pages(f"{client.account}/insights", params))


def _fetch(client: MetaClient, first: date, last: date) -> list[tuple[Level, str | None, list[dict]]]:
    """Every query for a period. When Meta finds it too much, the period is halved."""
    try:
        return [(level, breakdown, insights(client, level, first, last, breakdown)) for level, breakdown in QUERIES]
    except MetaError as error:
        if error.kind != Kind.TOO_MUCH or first == last:
            raise
    middle = first + (last - first) // 2
    halves = _fetch(client, first, middle), _fetch(client, middle + timedelta(days=1), last)
    return [(level, breakdown, a + b) for (level, breakdown, a), (_, _, b) in zip(*halves, strict=True)]


def _row(level: Level, item: dict, platform: str, now: datetime, account_id: str) -> MetaInsight | None:
    day = item.get("date_start")
    if level == Level.ACCOUNT:
        object_id, campaign_id = account_id, ""
    else:
        object_id, campaign_id = _id(item.get(f"{level}_id")), _id(item.get("campaign_id"))
    try:
        day = date.fromisoformat(day) if isinstance(day, str) else None
    except ValueError:
        day = None
    if day is None or object_id is None or campaign_id is None:
        return None
    actions = actions_of(item)
    return MetaInsight(
        level=level, object_id=object_id, campaign_id=campaign_id, adset_id=_id(item.get("adset_id")) or "", day=day,
        platform=_text(platform, 24), spend=_money(item.get("spend")), impressions=_int(item.get("impressions")),
        reach=_int(item.get("reach")), clicks=_int(item.get("clicks")), link_clicks=_int(item.get("inline_link_clicks")),
        leads=leads_of(actions), actions=actions, synced_at=now,
    )


def _sync_period(db: Session, client: MetaClient, first: date, last: date) -> int:
    results = _fetch(client, first, last)
    now = utc_now()
    written = 0
    for level, breakdown, items in results:
        platforms = MetaInsight.platform == ALL_PLATFORMS if breakdown is None else MetaInsight.platform != ALL_PLATFORMS
        db.execute(delete(MetaInsight).where(MetaInsight.level == level, platforms, MetaInsight.day >= first, MetaInsight.day <= last))
        seen: set[tuple] = set()
        for item in items:
            platform = ALL_PLATFORMS if breakdown is None else str(item.get(breakdown) or "unknown")
            row = _row(level, item, platform, now, client.config.META_AD_ACCOUNT_ID)
            if row is None or (key := (row.object_id, row.day, row.platform)) in seen:
                continue
            seen.add(key)
            db.add(row)
            written += 1
            # A campaign deleted in Meta still has results: keep its name.
            if level == Level.CAMPAIGN and db.get(MetaCampaign, row.campaign_id) is None:
                db.add(MetaCampaign(id=row.campaign_id, name=_text(item.get("campaign_name"), 400), synced_at=now))
                db.flush()
    db.flush()
    return written


def _covered(account: MetaAccount, first: date, last: date) -> None:
    """Widens the stored days by a period just written. A period apart from them replaces them
    when it is newer: the newest days matter most."""
    low, high = account.synced_from, account.synced_to
    if low is None or high is None:
        account.synced_from, account.synced_to = first, last
    elif first <= high + timedelta(days=1) and last >= low - timedelta(days=1):
        account.synced_from, account.synced_to = min(low, first), max(high, last)
    elif last > high:
        account.synced_from, account.synced_to = first, last


# --- Reach ---------------------------------------------------------------------------------------

REACH_FRESH = timedelta(hours=3)


def period_reach(db: Session, scope: str, first: date, last: date, client: MetaClient | None, live: bool = True) -> tuple[int | None, datetime | None]:
    """People reached over the period, and when Meta said so. Asked of Meta when the stored
    answer is older than the last sync; the stored one when Meta cannot answer."""
    stored = db.scalar(select(MetaReach).where(MetaReach.scope == scope, MetaReach.date_from == first, MetaReach.date_to == last))
    last_sync = db.scalar(select(MetaSyncRun.finished_at).where(MetaSyncRun.status == RunStatus.SUCCEEDED).order_by(MetaSyncRun.id.desc()).limit(1))
    fresh = stored is not None and (stored.fetched_at >= (last_sync or stored.fetched_at)) and utc_now() - stored.fetched_at < REACH_FRESH
    if fresh or not live or client is None or not client.config.meta_configured:
        return (stored.reach, stored.fetched_at) if stored else (None, None)
    try:
        if scope == "account":
            rows = list(client.pages(f"{client.account}/insights", {"fields": "reach", "time_range": {"since": first.isoformat(), "until": last.isoformat()}, "use_unified_attribution_setting": "true"}))
        else:
            rows = list(client.pages(f"{scope}/insights", {"fields": "reach", "time_range": {"since": first.isoformat(), "until": last.isoformat()}, "use_unified_attribution_setting": "true"}))
    except MetaError:
        return (stored.reach, stored.fetched_at) if stored else (None, None)
    # No row: nothing was delivered in the period.
    reach = _int(rows[0].get("reach")) if rows else 0
    now = utc_now()
    if stored is None:
        stored = MetaReach(scope=scope, date_from=first, date_to=last)
        db.add(stored)
    stored.reach, stored.fetched_at = reach, now
    db.commit()
    return reach, now


def links(db: Session) -> dict[str, str]:
    return dict(db.execute(select(MetaCampaignLink.utm_campaign, MetaCampaignLink.campaign_id)).all())
