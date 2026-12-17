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
    # Who is told of a new enquiry, comma-separated. Empty: nobody; staff check the admin.
    # The email says only that one arrived, never who sent it or what it says.
    ENQUIRY_NOTIFY_EMAILS: str = ""
    SMTP_HOST: str = ""
    SMTP_PORT: int = Field(default=587, gt=0)
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: SecretStr = SecretStr("")
    SMTP_FROM: str = ""
    SMTP_STARTTLS: bool = True

    # Media storage. A relative MEDIA_ROOT is taken from the project folder.
    MEDIA_STORAGE: Literal["local"] = "local"
    MEDIA_ROOT: Path = Path("uploads")
    MEDIA_MAX_IMAGE_MB: int = Field(default=20, gt=0)
    MEDIA_MAX_DOCUMENT_MB: int = Field(default=20, gt=0)
    MEDIA_MAX_IMAGE_SIDE: int = Field(default=10_000, gt=0)
    MEDIA_MAX_IMAGE_MEGAPIXELS: int = Field(default=40, gt=0)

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
    )


settings = Settings()
