from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):

    # Application settings
    APP_NAME: str = "Ad Club Madras API"
    APP_VERSION: str = "1.0.0"
    APP_ENV: str = "development"
    DEBUG: bool = False

    # API settings
    API_V1_PREFIX: str = "/api/v1"

    # Frontend settings
    FRONTEND_ORIGIN: str = "http://localhost:3000"
    # Where this server reaches the website, if not at FRONTEND_ORIGIN
    FRONTEND_INTERNAL_URL: str | None = None
    # Shared with the website, which then refreshes its pages on publish
    REVALIDATE_SECRET: SecretStr | None = None

    # Database settings
    DB_HOST: str = "127.0.0.1"
    DB_PORT: int = 3306
    DB_USER: str
    DB_PASSWORD: str
    DB_NAME: str

    # Session settings
    SESSION_COOKIE_NAME: str = "adclub_session"
    SESSION_TTL_MINUTES: int = Field(default=480, gt=0)
    SESSION_COOKIE_SECURE: bool | None = None

    # Login throttling
    LOGIN_WINDOW_MINUTES: int = Field(default=15, gt=0)
    LOGIN_MAX_FAILURES_PER_EMAIL: int = Field(default=5, gt=0)
    LOGIN_MAX_FAILURES_PER_IP: int = Field(default=30, gt=0)

    # Enquiry forms on the website. A college often shares one address.
    ENQUIRY_MAX_PER_IP_PER_HOUR: int = Field(default=20, gt=0)
    ENQUIRY_MAX_PER_PERSON_PER_DAY: int = Field(default=3, gt=0)
    # Who is emailed the details of a new enquiry, comma-separated. One list per form; a form
    # whose list is empty uses ENQUIRY_NOTIFY_EMAILS. Empty everywhere: nobody, staff check
    # the admin.
    ENQUIRY_NOTIFY_EMAILS: str = ""
    ENQUIRY_NOTIFY_EMAILS_CONTACT: str = ""
    ENQUIRY_NOTIFY_EMAILS_PGDA: str = ""
    ENQUIRY_NOTIFY_EMAILS_JOB: str = ""
    # The mail domains the club controls, comma-separated (for example adclubmadras.com). Every
    # recipient above must be at one of them, or the API does not start.
    ENQUIRY_NOTIFY_ALLOWED_DOMAINS: str = ""
    SMTP_HOST: str = ""
    SMTP_PORT: int = Field(default=587, gt=0)
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: SecretStr = SecretStr("")
    SMTP_FROM: str = ""
    # The name shown beside SMTP_FROM in the recipients' mailboxes. Replaces any name written
    # into SMTP_FROM itself.
    SMTP_FROM_NAME: str = "Ad Club Madras"
    SMTP_STARTTLS: bool = True
    # TLS from the first byte, usually on port 465. When true, SMTP_STARTTLS is not used.
    # One of the two is required, with a verified certificate; only a mail relay on this machine
    # (127.0.0.1 or localhost) may go without, and never in production.
    SMTP_SSL: bool = False

    # Media storage. A relative MEDIA_ROOT is taken from the project folder.
    MEDIA_STORAGE: Literal["local"] = "local"
    MEDIA_ROOT: Path = Path("uploads")
    MEDIA_MAX_IMAGE_MB: int = Field(default=20, gt=0)
    MEDIA_MAX_DOCUMENT_MB: int = Field(default=20, gt=0)
    MEDIA_MAX_IMAGE_SIDE: int = Field(default=10_000, gt=0)
    MEDIA_MAX_IMAGE_MEGAPIXELS: int = Field(default=40, gt=0)

    # Meta Ads reporting (read-only). All empty: the details entered by an admin in the CMS
    # (Integration Settings) are used; with neither, the CMS shows "Not connected" and nothing is
    # called. The token is a system user's, with ads_read only. Here or in the CMS, the token and
    # the app secret are never logged or sent back to the browser.
    META_API_VERSION: str = Field(default="v27.0", pattern=r"^v\d{2,3}\.\d$")
    META_APP_ID: str = Field(default="", pattern=r"^\d{0,25}$")
    META_APP_SECRET: SecretStr = SecretStr("")
    META_ACCESS_TOKEN: SecretStr = SecretStr("")
    # The ad account's number, with or without "act_"
    META_AD_ACCOUNT_ID: str = ""
    # Each scheduled sync reads this many days again: Meta keeps adjusting recent results.
    META_SYNC_DAYS: int = Field(default=28, ge=1, le=90)
    # Only tests change this, to reach a local stand-in for Meta.
    META_GRAPH_URL: str = "https://graph.facebook.com"
    # Encrypts the Meta token and app secret entered in the CMS. At least 32 random characters,
    # made once per server (e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"`).
    # Empty: the CMS cannot store them. Changing it makes stored ones unreadable: enter them again.
    CREDENTIALS_KEY: SecretStr = SecretStr("")

    @field_validator("CREDENTIALS_KEY")
    @classmethod
    def long_enough(cls, value: SecretStr) -> SecretStr:
        if value.get_secret_value() and len(value.get_secret_value()) < 32:
            raise ValueError("CREDENTIALS_KEY must have at least 32 characters")
        return value

    @field_validator("META_AD_ACCOUNT_ID", mode="before")
    @classmethod
    def account_number(cls, value: object) -> str:
        value = str(value or "").strip().removeprefix("act_")
        if value and not (value.isascii() and value.isdecimal() and len(value) <= 25):
            raise ValueError("META_AD_ACCOUNT_ID must be the ad account's number, e.g. act_1234567890")
        return value

    @field_validator("META_GRAPH_URL")
    @classmethod
    def graph_url(cls, value: str) -> str:
        value = value.rstrip("/")
        local = value.startswith(("http://127.0.0.1:", "http://localhost:"))
        if not (value.startswith("https://") or local):
            raise ValueError("META_GRAPH_URL must use https")
        return value

    @property
    def meta_configured(self) -> bool:
        return bool(self.META_ACCESS_TOKEN.get_secret_value() and self.META_AD_ACCOUNT_ID)

    @field_validator("FRONTEND_INTERNAL_URL", "REVALIDATE_SECRET", mode="before")
    @classmethod
    def empty_means_unset(cls, value):
        return value or None

    @field_validator("REVALIDATE_SECRET")
    @classmethod
    def long_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value and len(value.get_secret_value()) < 32:
            raise ValueError("REVALIDATE_SECRET must have at least 32 characters")
        return value

    @property
    def site_url(self) -> str:
        return (self.FRONTEND_INTERNAL_URL or self.FRONTEND_ORIGIN).rstrip("/")

    @property
    def media_root(self) -> Path:
        return (BASE_DIR / self.MEDIA_ROOT).resolve()

    @property
    def max_request_bytes(self) -> int:
        """The largest allowed file, plus room for the multipart wrapper."""
        return (max(self.MEDIA_MAX_IMAGE_MB, self.MEDIA_MAX_DOCUMENT_MB) + 1) * 1024 * 1024

    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"

    @property
    def cookie_secure(self) -> bool:
        """Secure cookies everywhere except local development, unless overridden."""
        if self.SESSION_COOKIE_SECURE is None:
            return not self.is_development
        return self.SESSION_COOKIE_SECURE

    @model_validator(mode="after")
    def reject_unsafe_production(self):
        if self.APP_ENV == "production":
            if self.DEBUG:
                raise ValueError("DEBUG must be false in production")
            if not self.cookie_secure:
                raise ValueError("SESSION_COOKIE_SECURE must be true in production")
            if self.META_GRAPH_URL != "https://graph.facebook.com":
                raise ValueError("META_GRAPH_URL may only be changed outside production")
        return self

    @property
    def enquiry_recipient_lists(self) -> dict[str, list[str]]:
        lists = {
            "ENQUIRY_NOTIFY_EMAILS": self.ENQUIRY_NOTIFY_EMAILS,
            "ENQUIRY_NOTIFY_EMAILS_CONTACT": self.ENQUIRY_NOTIFY_EMAILS_CONTACT,
            "ENQUIRY_NOTIFY_EMAILS_PGDA": self.ENQUIRY_NOTIFY_EMAILS_PGDA,
            "ENQUIRY_NOTIFY_EMAILS_JOB": self.ENQUIRY_NOTIFY_EMAILS_JOB,
        }
        return {name: [a.strip() for a in value.split(",") if a.strip()] for name, value in lists.items()}

    @property
    def enquiry_allowed_domains(self) -> frozenset[str]:
        return frozenset(d.strip().lower().lstrip("@") for d in self.ENQUIRY_NOTIFY_ALLOWED_DOMAINS.split(",") if d.strip())

    def smtp_problem(self) -> str | None:
        """Why the enquiry email settings may not be used, or None when they are safe."""
        recipients = [(name, a) for name, addresses in self.enquiry_recipient_lists.items() for a in addresses]
        if not (self.SMTP_HOST and recipients):
            return None
        allowed = self.enquiry_allowed_domains
        if not allowed:
            return "Set ENQUIRY_NOTIFY_ALLOWED_DOMAINS to the mail domains the club controls"
        for name, address in recipients:
            local, at, domain = address.rpartition("@")
            if not (local and at and domain) or any(c.isspace() or c in "<>\"" for c in address):
                return f"{name} holds an address that is not valid: {address}"
            if domain.lower() not in allowed:
                return f"{name}: {address} is not at an approved domain ({', '.join(sorted(allowed))})"
        if not (self.SMTP_SSL or self.SMTP_STARTTLS):
            local_relay = self.SMTP_HOST in ("127.0.0.1", "::1", "localhost")
            if self.APP_ENV == "production" or not local_relay:
                return "The mail server needs TLS: set SMTP_STARTTLS=true, or SMTP_SSL=true for port 465"
        return None

    @model_validator(mode="after")
    def reject_unsafe_mail(self):
        if problem := self.smtp_problem():
            raise ValueError(problem)
        return self

    @property
    def DATABASE_URL(self) -> URL:
        return URL.create(
            drivername="mysql+pymysql",
            username=self.DB_USER,
            password=self.DB_PASSWORD,
            host=self.DB_HOST,
            port=self.DB_PORT,
            database=self.DB_NAME,
            query={"charset": "utf8mb4"},
        )

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # A settings error at start-up names the problem, never the values (passwords included).
        hide_input_in_errors=True,
    )


settings = Settings()
