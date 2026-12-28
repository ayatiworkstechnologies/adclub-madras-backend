"""Meta Ads reporting: copies of the club's campaigns and their daily results, read from the
Meta Marketing API. Nothing here is ever sent back to Meta.

Meta's IDs are kept as text: they are longer than any number JavaScript can hold exactly.
Days are calendar days in the ad account's time zone, as Meta reports them. Times are UTC.
A metric Meta did not return is NULL, never 0."""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import JSON, BigInteger, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


ID = 32  # Meta IDs are up to 20 digits


class Level(StrEnum):
    # The whole account: only for its daily reach, which campaigns' reach cannot be added into
    ACCOUNT = "account"
    CAMPAIGN = "campaign"
    ADSET = "adset"
    AD = "ad"


# `platform` of a row with no breakdown: the whole of Facebook, Instagram and the rest.
ALL_PLATFORMS = "all"


class RunKind(StrEnum):
    SCHEDULED = "scheduled"
    MANUAL = "manual"
    BACKFILL = "backfill"


class RunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    # Some periods were saved, others failed and kept their earlier figures.
    PARTIAL = "partial"
    FAILED = "failed"


class MetaAccount(Base):
    """The one ad account the CMS reports on, as Meta last described it."""

    __tablename__ = "meta_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(String(ID), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="")
    timezone_name: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    # Used when this server has no time zone data for timezone_name
    timezone_offset_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    account_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # What the token may do, from Meta's own check. Never the token itself.
    token_scopes: Mapped[list | None] = mapped_column(JSON, nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    token_never_expires: Mapped[bool | None] = mapped_column(nullable=True)
    # The days whose results are stored, in full: a day inside with no row had no delivery.
    synced_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    synced_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MetaCampaign(Base):
    __tablename__ = "meta_campaigns"

    id: Mapped[str] = mapped_column(String(ID), primary_key=True)
    name: Mapped[str] = mapped_column(String(400), nullable=False, default="")
    objective: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    effective_status: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    start_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    stop_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class MetaAdSet(Base):
    __tablename__ = "meta_adsets"

    id: Mapped[str] = mapped_column(String(ID), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(String(ID), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(400), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    effective_status: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    optimization_goal: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    start_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    end_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class MetaAd(Base):
    __tablename__ = "meta_ads"

    id: Mapped[str] = mapped_column(String(ID), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(String(ID), index=True, nullable=False)
    adset_id: Mapped[str] = mapped_column(String(ID), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(400), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    effective_status: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    updated_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class MetaInsight(Base):
    """One day of one campaign, ad set or ad, on one platform or on all of them together."""

    __tablename__ = "meta_insights_daily"
    __table_args__ = (
        UniqueConstraint("level", "object_id", "day", "platform", name="uq_meta_insights_daily_row"),
        Index("ix_meta_insights_daily_level_day", "level", "platform", "day"),
        Index("ix_meta_insights_daily_campaign_day", "campaign_id", "day"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    level: Mapped[str] = mapped_column(String(10), nullable=False)
    object_id: Mapped[str] = mapped_column(String(ID), nullable=False)
    campaign_id: Mapped[str] = mapped_column(String(ID), nullable=False)
    adset_id: Mapped[str] = mapped_column(String(ID), nullable=False, default="")
    day: Mapped[date] = mapped_column(Date, nullable=False)
    platform: Mapped[str] = mapped_column(String(24), nullable=False)
    # In the ad account's currency
    spend: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    impressions: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # People reached that day. Not to be added across days: the same person counts once each day.
    reach: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    clicks: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    link_clicks: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # Leads as Meta counts them (its "lead" result). None: Meta reported no lead action.
    leads: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # Every action Meta reported, for results other than leads
    actions: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class MetaReach(Base):
    """People reached over a whole period, asked of Meta for exactly that period: reach cannot be
    added up from days. Kept so a page can show it while Meta cannot be reached."""

    __tablename__ = "meta_reach"
    __table_args__ = (UniqueConstraint("scope", "date_from", "date_to", name="uq_meta_reach_period"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # "account", or a campaign's ID
    scope: Mapped[str] = mapped_column(String(ID), nullable=False)
    date_from: Mapped[date] = mapped_column(Date, nullable=False)
    date_to: Mapped[date] = mapped_column(Date, nullable=False)
    reach: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class MetaSyncRun(Base):
    """One attempt to copy results from Meta. Its message never holds a token or a secret."""

    __tablename__ = "meta_sync_runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    status: Mapped[str] = mapped_column(String(12), index=True, nullable=False)
    date_from: Mapped[date] = mapped_column(Date, nullable=False)
    date_to: Mapped[date] = mapped_column(Date, nullable=False)
    rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    # token, permission, throttled, unavailable, invalid or config
    error_code: Mapped[str] = mapped_column(String(20), nullable=False, default="", server_default=text("''"))
    message: Mapped[str] = mapped_column(String(500), nullable=False, default="", server_default=text("''"))
    requested_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MetaCampaignLink(Base):
    """A website campaign value (utm_campaign) that staff have tied to a Meta campaign, for links
    that do not carry the campaign's ID."""

    __tablename__ = "meta_campaign_links"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    utm_campaign: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    campaign_id: Mapped[str] = mapped_column(String(ID), nullable=False)
    created_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

class MetaCredentials(Base):
    """The Meta details an admin entered in the CMS: one row, used only while the server's
    settings file has none. The token and the app secret are stored encrypted (see
    credentials.py) and never leave the server."""

    __tablename__ = "meta_credentials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # The ad account's number, without "act_"
    ad_account_id: Mapped[str] = mapped_column(String(25), nullable=False)
    app_id: Mapped[str] = mapped_column(String(25), nullable=False, default="", server_default=text("''"))
    token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    app_secret_encrypted: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # The token's last 4 characters, so staff can tell which token is saved
    token_hint: Mapped[str] = mapped_column(String(4), nullable=False, default="", server_default=text("''"))
    updated_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
