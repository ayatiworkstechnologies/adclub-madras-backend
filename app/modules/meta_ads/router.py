"""Meta Ads reporting in the CMS: /api/v1/admin/meta/*. Mounted on the admin router, which
already requires `admin.access`. Reading figures needs `enquiries.view`; the integration's
settings, its Meta details, Sync Now and campaign links need `settings.manage`. Nothing here
changes anything in Meta, and no answer holds a token or a secret."""

import re
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.common.spreadsheet import csv_bytes, xlsx_bytes
from app.modules.audit.service import record
from app.modules.auth.dependencies import CurrentUser, DbSession, require_permission
from app.modules.auth.service import utc_now
from app.modules.enquiries.router import no_store
from app.modules.meta_ads import credentials, reports, sync
from app.modules.meta_ads.client import Kind, MetaClient, MetaError
from app.modules.meta_ads.model import MetaCampaign, MetaCampaignLink, MetaCredentials, MetaSyncRun, RunKind
from app.modules.meta_ads.schemas import (
    CampaignDetail,
    ConnectionStatus,
    CredentialsInput,
    IntegrationSettings,
    NewCampaignLink,
    Report,
    SavedCredentials,
    SyncStarted,
)
from app.modules.roles.permissions import PermissionCode
from app.modules.users.model import User


router = APIRouter(prefix="/meta", dependencies=[Depends(require_permission(PermissionCode.ENQUIRIES_VIEW)), Depends(no_store)])
admins_only = [Depends(require_permission(PermissionCode.SETTINGS_MANAGE))]

Format = Literal["csv", "xlsx"]
TYPES = {"csv": "text/csv; charset=utf-8", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
CampaignId = Annotated[str, Query(max_length=32, pattern=r"^\d*$")]
# Meta keeps results for about 37 months
LONGEST = timedelta(days=37 * 31)


def live_client() -> MetaClient | None:
    """For the reach of a period, asked of Meta while the page waits: one quick try."""
    config = credentials.current()
    return MetaClient(config=config, attempts=1, timeout=10) if config.meta_configured else None


Client = Annotated[MetaClient | None, Depends(live_client)]


def period(db: DbSession, date_from: date | None = None, date_to: date | None = None) -> tuple[date, date]:
    first, last = reports.default_period(db)
    first, last = date_from or first, date_to or last
    if first > last:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The start date is after the end date")
    if last - first > LONGEST:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Choose a period of 37 months or less")
    return first, last


Period = Annotated[tuple[date, date], Depends(period)]


@router.get("/status")
def connection_status(db: DbSession) -> ConnectionStatus:
    return reports.connection(db)


@router.get("/report")
def read_report(db: DbSession, when: Period, client: Client, campaign: CampaignId = "") -> Report:
    return reports.report(db, *when, campaign, client)


@router.get("/report/export")
def export_report(db: DbSession, identity: CurrentUser, when: Period, campaign: CampaignId = "", format: Format = "xlsx") -> Response:
    """Figures only, no personal details. Reach as stored: an export never waits on Meta."""
    r = reports.report(db, *when, campaign, None)
    name = next((c.name for c in r.campaigns if c.id == campaign), campaign) if campaign else ""
    sheets = reports.report_sheets(r, name)
    record(db, identity, "meta.report_exported", "meta", 0, {"format": format, "from": str(when[0]), "to": str(when[1]), **({"campaign": campaign} if campaign else {})})
    db.commit()
    stamp = utc_now().strftime("%Y-%m-%d")
    if format == "xlsx":
        content = xlsx_bytes(sheets)
    else:
        rows: list[list] = []
        for title, header, body in sheets:
            rows += [[title], header, *body, []]
        content = csv_bytes([f"Meta Ads report, {when[0]} to {when[1]}"], rows)
    return Response(
        content,
        media_type=TYPES[format],
        headers={"Content-Disposition": f'attachment; filename="meta-ads-report-{stamp}.{format}"', "Cache-Control": "no-store"},
    )


@router.get("/campaigns/{campaign_id}")
def read_campaign(campaign_id: Annotated[str, Path(max_length=32)], db: DbSession, when: Period, client: Client) -> CampaignDetail:
    found = reports.campaign_detail(db, campaign_id, *when, client) if campaign_id.isdecimal() else None
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="This campaign is not in the synced data")
    return found


# --- Integration settings ------------------------------------------------------------------------

@router.get("/settings", dependencies=admins_only)
def integration_settings(db: DbSession) -> IntegrationSettings:
    return reports.integration(db)


@router.post("/sync", status_code=status.HTTP_202_ACCEPTED, dependencies=admins_only)
def sync_now(db: DbSession, identity: CurrentUser, background: BackgroundTasks) -> SyncStarted:
    """Fetches the last 7 days again, after this answer is sent."""
    if not credentials.current(db).meta_configured:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Meta Ads is not connected yet")
    latest = db.scalar(select(MetaSyncRun.started_at).where(MetaSyncRun.kind == RunKind.MANUAL).order_by(MetaSyncRun.id.desc()).limit(1))
    if latest and utc_now() - latest < sync.MANUAL_PAUSE:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail="A sync was asked for in the last 5 minutes. Try again shortly.")
    first, last = sync.default_window(db, sync.MANUAL_DAYS)
    try:
        run = sync.start(db, RunKind.MANUAL, first, last, identity.user.id)
    except sync.AlreadyRunning:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="A sync is already running") from None
    record(db, identity, "meta.sync_requested", "meta", run.id, {"from": str(first), "to": str(last)})
    db.commit()
    background.add_task(sync.execute, run.id)
    return SyncStarted(run_id=run.id)


@router.post("/links", status_code=status.HTTP_201_CREATED, dependencies=admins_only)
def link_campaign(link: NewCampaignLink, db: DbSession, identity: CurrentUser) -> IntegrationSettings:
    if db.get(MetaCampaign, link.campaign_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Choose a campaign from the synced list")
    found = MetaCampaignLink(utm_campaign=link.utm_campaign, campaign_id=link.campaign_id, created_by=identity.user.id, created_at=utc_now())
    db.add(found)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail="This website campaign value is already linked") from None
    record(db, identity, "meta.campaign_linked", "meta", found.id, {"utm_campaign": link.utm_campaign, "campaign": link.campaign_id})
    db.commit()
    return reports.integration(db)


@router.delete("/links/{link_id}", dependencies=admins_only)
def unlink_campaign(link_id: int, db: DbSession, identity: CurrentUser) -> IntegrationSettings:
    found = db.get(MetaCampaignLink, link_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="This link was already removed")
    record(db, identity, "meta.campaign_unlinked", "meta", found.id, {"utm_campaign": found.utm_campaign, "campaign": found.campaign_id})
    db.delete(found)
    db.commit()
    return reports.integration(db)

# --- Meta details ----------------------------------------------------------------------------------

ACCOUNT = re.compile(r"^(act_)?(\d{1,25})$")
APP = re.compile(r"^\d{1,25}$")
# Meta's tokens and app secrets: letters and digits, with a few marks
SECRET = re.compile(r"^[A-Za-z0-9_\-|.]{8,1000}$")


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=message)


def saved_credentials(db) -> SavedCredentials:
    loaded = credentials.load(db)
    if loaded.source == credentials.SERVER:
        c = loaded.config
        return SavedCredentials(source="server", can_save=False, unreadable=False, ad_account_id=f"act_{c.META_AD_ACCOUNT_ID}", app_id=c.META_APP_ID,
                                token_hint="", app_secret_set=bool(c.META_APP_SECRET.get_secret_value()), updated_at=None, updated_by=None)
    row = credentials.stored(db)
    if row is None:
        return SavedCredentials(source=None, can_save=credentials.key_ready(), unreadable=False, ad_account_id="", app_id="", token_hint="",
                                app_secret_set=False, updated_at=None, updated_by=None)
    by = db.get(User, row.updated_by) if row.updated_by else None
    return SavedCredentials(
        source=None if loaded.unreadable else "cms", can_save=credentials.key_ready(), unreadable=loaded.unreadable,
        ad_account_id=f"act_{row.ad_account_id}", app_id=row.app_id, token_hint=row.token_hint, app_secret_set=bool(row.app_secret_encrypted),
        updated_at=row.updated_at, updated_by=by.full_name if by else None,
    )


@router.get("/credentials", dependencies=admins_only)
def read_credentials(db: DbSession) -> SavedCredentials:
    return saved_credentials(db)


@router.put("/credentials", dependencies=admins_only)
def save_credentials(given: CredentialsInput, db: DbSession, identity: CurrentUser) -> SavedCredentials:
    """Checks the details with Meta (read-only), then stores the token and app secret encrypted.
    Nothing is stored if Meta does not accept them."""
    if credentials.load(db).source == credentials.SERVER:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="The Meta details are set in the server's settings file. Change them there.")
    if not credentials.key_ready():
        raise HTTPException(status.HTTP_409_CONFLICT, detail="The server cannot store Meta details yet: its administrator must set CREDENTIALS_KEY first.")
    account = ACCOUNT.match(given.ad_account_id.strip())
    if account is None:
        raise _unprocessable("Enter the ad account ID as act_ followed by its number, e.g. act_1234567890")
    app_id = given.app_id.strip()
    if app_id and not APP.match(app_id):
        raise _unprocessable("The app ID is a number")
    token, secret = given.access_token.strip(), given.app_secret.strip()
    if token and not SECRET.match(token):
        raise _unprocessable("This does not look like an access token. Paste it again, without spaces")
    if secret and not SECRET.match(secret):
        raise _unprocessable("This does not look like an app secret. Paste it again, without spaces")

    row = credentials.stored(db)
    if not token:
        token = (credentials.decrypt(row.token_encrypted) or "") if row else ""
        if not token:
            raise _unprocessable("Enter the access token")
    if not app_id:
        secret = ""
    elif not secret:
        secret = (credentials.decrypt(row.app_secret_encrypted) or "") if row and row.app_id == app_id else ""
        if not secret:
            raise _unprocessable("Enter the app secret for this app ID, or leave both empty")

    config = credentials.with_details(account.group(2), token, app_id, secret)
    client = MetaClient(config=config, attempts=1, timeout=15)
    try:
        client.get(client.account, {"fields": "name,currency,timezone_name"})
        found = client.debug_token()
    except MetaError as error:
        if error.kind == Kind.UNAVAILABLE:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Meta could not be reached. Nothing was saved. Try again in a few minutes.") from None
        raise _unprocessable(f"Meta did not accept these details, so nothing was saved. {error.message}".strip()) from None
    scopes = (found or {}).get("scopes") or []
    if found is not None and "ads_read" not in scopes:
        raise _unprocessable("This token does not have the ads_read permission. Make a new one with ads_read.")
    if "ads_management" in scopes:
        raise _unprocessable("This token can also change ads (ads_management). Make a new one with ads_read only.")

    before = (row.ad_account_id, row.app_id, credentials.decrypt(row.token_encrypted), credentials.decrypt(row.app_secret_encrypted)) if row else None
    if row is None:
        row = MetaCredentials(id=credentials.ROW)
        db.add(row)
    row.ad_account_id, row.app_id = account.group(2), app_id
    row.token_encrypted, row.app_secret_encrypted = credentials.encrypt(token), credentials.encrypt(secret)
    row.token_hint, row.updated_by, row.updated_at = token[-4:], identity.user.id, utc_now()
    record(db, identity, "meta.credentials_saved", "meta", 0, {
        "ad_account": f"act_{row.ad_account_id}",
        "app_id": app_id,
        "token_changed": before is None or before[2] != token,
        "app_secret_changed": before is None or before[3] != secret,
    })
    db.commit()
    return saved_credentials(db)


@router.delete("/credentials", dependencies=admins_only)
def remove_credentials(db: DbSession, identity: CurrentUser) -> SavedCredentials:
    """Disconnects: the saved details go; the figures already copied stay."""
    row = credentials.stored(db)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No Meta details are saved in the CMS")
    record(db, identity, "meta.credentials_removed", "meta", 0, {"ad_account": f"act_{row.ad_account_id}"})
    db.delete(row)
    db.commit()
    return saved_credentials(db)
