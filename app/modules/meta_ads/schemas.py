from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.common.schemas import UtcDatetime


State = Literal["not_configured", "never_synced", "syncing", "connected", "needs_reconnecting", "error"]


class AccountInfo(BaseModel):
    id: str
    name: str
    currency: str
    timezone: str
    status: str


class ConnectionStatus(BaseModel):
    state: State
    configured: bool
    api_version: str
    account: AccountInfo | None
    running: bool
    last_success_at: UtcDatetime | None
    last_attempt_at: UtcDatetime | None
    last_error: str | None
    # More than 7 hours since the last full sync, or never
    stale: bool
    coverage_from: date | None
    coverage_to: date | None
    token_expires_at: UtcDatetime | None
    token_never_expires: bool | None
    scopes: list[str] | None
    warnings: list[str]


class Metrics(BaseModel):
    """Figures for a period. None: not reported by Meta, or not computable (nothing to divide
    by). Never shown as 0."""

    spend: float | None
    impressions: int | None
    clicks: int | None
    link_clicks: int | None
    # Link click-through rate: link clicks ÷ impressions, as a fraction
    ctr: float | None
    # Cost per link click
    cpc: float | None
    # As Meta counts them
    meta_leads: int | None
    # Spend ÷ Meta-reported leads
    meta_cpl: float | None
    # PGDA enquiries from these ads, counted on the website
    website_leads: int
    # Of those, how many are now Contacted, Follow-up or Applied (their current status)
    contacted: int
    follow_up: int
    applied: int
    enrolled: int
    # Spend ÷ website leads
    website_cpl: float | None
    # Spend ÷ enrolled
    cost_per_enrolment: float | None
    # Enrolled ÷ website leads
    conversion: float | None


class Point(BaseModel):
    start: date
    # False: no results are stored for this period
    synced: bool
    spend: float | None
    impressions: int | None
    # Daily points only: reach cannot be added across days
    reach: int | None
    link_clicks: int | None
    meta_leads: int | None
    website_leads: int
    enrolled: int


class PlatformRow(BaseModel):
    key: str
    label: str
    metrics: Metrics


class CampaignRow(BaseModel):
    id: str
    name: str
    objective: str
    status: str
    effective_status: str
    adsets: int
    ads: int
    metrics: Metrics


class Report(BaseModel):
    status: ConnectionStatus
    currency: str
    timezone: str
    date_from: date
    date_to: date
    campaign: str
    # The days stored, and whether they cover the whole period
    coverage_from: date | None
    coverage_to: date | None
    complete: bool
    totals: Metrics
    reach: int | None
    reach_as_of: UtcDatetime | None
    daily: list[Point]
    weekly: list[Point]
    monthly: list[Point]
    platforms: list[PlatformRow]
    campaigns: list[CampaignRow]


class AdSetRow(BaseModel):
    id: str
    name: str
    status: str
    effective_status: str
    optimization_goal: str
    ads: int
    metrics: Metrics


class AdRow(BaseModel):
    id: str
    name: str
    adset_id: str
    adset_name: str
    status: str
    effective_status: str
    metrics: Metrics


class CampaignDetail(BaseModel):
    status: ConnectionStatus
    currency: str
    timezone: str
    date_from: date
    date_to: date
    coverage_from: date | None
    coverage_to: date | None
    complete: bool
    campaign: CampaignRow
    start_time: UtcDatetime | None
    stop_time: UtcDatetime | None
    reach: int | None
    reach_as_of: UtcDatetime | None
    adsets: list[AdSetRow]
    ads: list[AdRow]
    daily: list[Point]


class SyncRunItem(BaseModel):
    id: int
    kind: str
    status: str
    date_from: date
    date_to: date
    rows: int
    error_code: str
    message: str
    requested_by: str | None
    started_at: UtcDatetime
    finished_at: UtcDatetime | None


class CampaignLinkItem(BaseModel):
    id: int
    utm_campaign: str
    campaign_id: str
    campaign_name: str
    created_at: UtcDatetime


class UnlinkedValue(BaseModel):
    utm_campaign: str
    leads: int


class CampaignChoice(BaseModel):
    id: str
    name: str


class IntegrationSettings(BaseModel):
    status: ConnectionStatus
    runs: list[SyncRunItem]
    links: list[CampaignLinkItem]
    unlinked: list[UnlinkedValue]
    campaigns: list[CampaignChoice]
    url_parameters: str


class NewCampaignLink(BaseModel):
    utm_campaign: str = Field(min_length=1, max_length=100)
    campaign_id: str = Field(min_length=1, max_length=32, pattern=r"^\d+$")

    @field_validator("utm_campaign")
    @classmethod
    def trimmed(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter the website campaign value")
        return value


class SyncStarted(BaseModel):
    run_id: int

class SavedCredentials(BaseModel):
    """What Integration Settings shows of the Meta details. Never the token or the app secret."""

    # "server": the settings file (cannot be changed here); "cms": entered here; None: none yet
    source: Literal["server", "cms"] | None
    # False: the server has no CREDENTIALS_KEY, so details cannot be saved here
    can_save: bool
    # Saved here, but this server cannot decrypt them
    unreadable: bool
    ad_account_id: str
    app_id: str
    # The token's last 4 characters
    token_hint: str
    app_secret_set: bool
    updated_at: UtcDatetime | None
    updated_by: str | None


class CredentialsInput(BaseModel):
    """Plain text, checked by hand: a validation error must never echo a token back."""

    ad_account_id: str = ""
    # Empty: keep the saved token
    access_token: str = ""
    # Empty: no app (and no app secret)
    app_id: str = ""
    # Empty: keep the saved app secret, if the app ID is unchanged
    app_secret: str = ""
