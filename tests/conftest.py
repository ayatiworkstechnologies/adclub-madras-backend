"""Tests run on a separate local MySQL database, `<DB_NAME>_test`, built by the
real migrations. The development database is never opened."""

import os
import shutil
import tempfile
from pathlib import Path

from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[1]
_env = {**dotenv_values(ROOT / ".env"), **os.environ}

if _env.get("DB_HOST", "127.0.0.1") not in {"127.0.0.1", "localhost"}:
    raise RuntimeError("Tests only run against a local MySQL server")

_name = _env["DB_NAME"]
TEST_DB = _name if _name.endswith("_test") else f"{_name}_test"

# Set before the app is imported, because settings load at import time.
os.environ.update(
    DB_NAME=TEST_DB,
    APP_ENV="development",
    DEBUG="false",
    FRONTEND_ORIGIN="http://localhost:3000",
    # Tests never call a website. Those about refreshing set their own.
    FRONTEND_INTERNAL_URL="",
    REVALIDATE_SECRET="",
    MEDIA_ROOT=tempfile.mkdtemp(prefix="adclub-media-test-"),
)

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

import app.db.model_registry  # noqa: F401
from app.core.config import settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.main import app as fastapi_app
from app.modules.media.storage import get_storage
from app.modules.roles.model import Role, UserRole
from app.modules.roles.seed import seed_roles
from app.modules.users.model import User


ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = "correct-horse-battery"
PASSWORD_HASH = hash_password(PASSWORD)


@pytest.fixture(scope="session", autouse=True)
def database():
    assert engine.url.database == TEST_DB and TEST_DB.endswith("_test")

    server = create_engine(settings.DATABASE_URL.set(database=""))
    with server.begin() as connection:
        connection.execute(text(f"CREATE DATABASE IF NOT EXISTS `{TEST_DB}` CHARACTER SET utf8mb4"))
    server.dispose()

    config = Config(str(ROOT / "alembic.ini"))
    command.upgrade(config, "head")
    yield config
    engine.dispose()
    shutil.rmtree(settings.media_root, ignore_errors=True)


@pytest.fixture(autouse=True)
def no_mail_from_env(monkeypatch):
    """Every test starts with mail off and the built-in mail settings, whatever the developer's
    .env holds, so that no test can reach a real mail server or depend on its settings."""
    from app.core.config import Settings

    for name in (
        "SMTP_HOST", "SMTP_PORT", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM", "SMTP_FROM_NAME",
        "SMTP_STARTTLS", "SMTP_SSL", "ENQUIRY_NOTIFY_EMAILS", "ENQUIRY_NOTIFY_EMAILS_CONTACT",
        "ENQUIRY_NOTIFY_EMAILS_PGDA", "ENQUIRY_NOTIFY_EMAILS_JOB", "ENQUIRY_NOTIFY_ALLOWED_DOMAINS",
    ):
        monkeypatch.setattr(settings, name, Settings.model_fields[name].default)


@pytest.fixture(autouse=True)
def no_meta_from_env(monkeypatch):
    """Every test starts with Meta Ads not set up, so none can reach Meta. Tests of the
    integration set their own values and a stand-in for Meta."""
    from app.core.config import Settings

    for name in ("META_API_VERSION", "META_APP_ID", "META_APP_SECRET", "META_ACCESS_TOKEN", "META_AD_ACCOUNT_ID", "META_SYNC_DAYS", "META_GRAPH_URL"):
        monkeypatch.setattr(settings, name, Settings.model_fields[name].default)


@pytest.fixture
def media_root(tmp_path, monkeypatch) -> Path:
    """An empty media folder for one test."""
    monkeypatch.setattr(settings, "MEDIA_ROOT", tmp_path / "media")
    get_storage.cache_clear()
    yield tmp_path / "media"
    get_storage.cache_clear()


@pytest.fixture(autouse=True)
def clean_tables(database):
    with engine.begin() as connection:
        # Content sections and their revisions point at each other.
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 1"))


@pytest.fixture
def db():
    with SessionLocal() as session:
        seed_roles(session)
        session.commit()
        yield session


@pytest.fixture
def client():
    with TestClient(fastapi_app, headers=ORIGIN) as test_client:
        yield test_client


@pytest.fixture
def make_user(db):
    def make(*roles: str, email: str = "user@example.com", active: bool = True) -> User:
        user = User(full_name="Test User", email=email, password_hash=PASSWORD_HASH, is_active=active)
        db.add(user)
        db.flush()
        for code in roles:
            role = db.scalar(select(Role).where(Role.code == code))
            db.add(UserRole(user_id=user.id, role_id=role.id))
        db.commit()
        return user

    return make


@pytest.fixture
def login(client):
    def do_login(email: str = "user@example.com", password: str = PASSWORD):
        return client.post("/api/v1/auth/login", json={"email": email, "password": password})

    return do_login
