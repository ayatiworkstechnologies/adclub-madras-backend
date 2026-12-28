"""Which Meta details the integration uses: the server's settings file, or those an admin entered
in the CMS (Integration Settings).

The settings file wins whenever it names a token and an ad account. Otherwise the CMS row is used.
Its access token and app secret are encrypted with Fernet (AES-128-CBC with an HMAC), under a key
derived from CREDENTIALS_KEY in the settings file, so a copy of the database or a backup alone
does not reveal them. They are decrypted only to call Meta, and never returned to the browser:
the CMS shows the token's last 4 characters at most."""

import base64
from dataclasses import dataclass

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.db.session import SessionLocal
from app.modules.meta_ads.model import MetaCredentials


SERVER = "server"
CMS = "cms"
ROW = 1


def _fernet() -> Fernet | None:
    key = settings.CREDENTIALS_KEY.get_secret_value()
    if not key:
        return None
    raw = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"adclub:meta-credentials").derive(key.encode())
    return Fernet(base64.urlsafe_b64encode(raw))


def key_ready() -> bool:
    return _fernet() is not None


def encrypt(value: str) -> str:
    fernet = _fernet()
    if fernet is None:
        raise RuntimeError("CREDENTIALS_KEY is not set")
    return fernet.encrypt(value.encode()).decode() if value else ""


def decrypt(value: str) -> str | None:
    """The plain value; "" for nothing stored; None when it cannot be read (no key, or another key)."""
    if not value:
        return ""
    fernet = _fernet()
    if fernet is None:
        return None
    try:
        return fernet.decrypt(value.encode()).decode()
    except InvalidToken:
        return None


@dataclass
class Loaded:
    config: Settings
    # SERVER, CMS, or None while nothing is set up
    source: str | None
    # Details are stored in the CMS, but this server cannot decrypt them
    unreadable: bool = False


def with_details(ad_account_id: str, token: str, app_id: str, app_secret: str) -> Settings:
    """The server's settings with these Meta details in place of its own."""
    return settings.model_copy(update={
        "META_AD_ACCOUNT_ID": ad_account_id,
        "META_ACCESS_TOKEN": SecretStr(token),
        "META_APP_ID": app_id,
        "META_APP_SECRET": SecretStr(app_secret),
    })


def stored(db: Session) -> MetaCredentials | None:
    try:
        return db.get(MetaCredentials, ROW)
    except SQLAlchemyError:  # the table does not exist before its migration
        db.rollback()
        return None


def load(db: Session | None = None) -> Loaded:
    if settings.meta_configured:
        return Loaded(settings, SERVER)
    session = db or SessionLocal()
    try:
        row = stored(session)
        if row is None:
            return Loaded(settings, None)
        account, app_id, token, secret = row.ad_account_id, row.app_id, decrypt(row.token_encrypted), decrypt(row.app_secret_encrypted)
    finally:
        if db is None:
            session.close()
    if not token or secret is None:
        return Loaded(settings, None, unreadable=True)
    return Loaded(with_details(account, token, app_id, secret), CMS)


def current(db: Session | None = None) -> Settings:
    return load(db).config
