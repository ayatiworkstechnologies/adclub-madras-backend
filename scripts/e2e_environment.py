"""Builds the isolated database and media folder for the browser regression tests.

    E2E_PASSWORD=... python -m scripts.e2e_environment --media C:/path/to/e2e-media

Copies the development database (`DB_NAME`, read only) into `<DB_NAME>_e2e`, links its media
files into the given folder, and creates one test account per role: `e2e-super-admin@example.com`,
`e2e-admin@`, `e2e-publisher@` and `e2e-editor@`, all with the password in `E2E_PASSWORD`. The
password is read from the environment only, never from the command line or this file.

Run the API for the tests with `DB_NAME=<DB_NAME>_e2e` and `MEDIA_ROOT=<the folder>`. Running
this again starts the tests from a fresh copy. The development database and media are never
written: the copy is made with SELECT, and media files are hard links (a test that replaces or
deletes a file replaces or removes only its own link) or copies where links are not possible.
"""

import argparse
import os
import shutil
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.db.model_registry  # noqa: F401
from app.core.config import settings
from app.core.security import MIN_PASSWORD_LENGTH, hash_password
from app.modules.roles.model import Role, UserRole
from app.modules.users.model import User
from scripts import create_app_user as app_user

ROLES = ("super_admin", "admin", "publisher", "editor")


def account_email(role: str) -> str:
    return f"e2e-{role.replace('_', '-')}@example.com"


def clone_database(source: str, target: str) -> int:
    if not target.endswith("_e2e") or target == source:
        raise SystemExit("The test database name must end in _e2e and differ from the source.")
    engine = create_engine(settings.DATABASE_URL)
    with engine.begin() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS `{target}`"))
        connection.execute(text(f"CREATE DATABASE `{target}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"))
        connection.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        tables = connection.scalars(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = :s AND table_type = 'BASE TABLE'"),
            {"s": source},
        ).all()
        for table in tables:
            connection.execute(text(f"CREATE TABLE `{target}`.`{table}` LIKE `{source}`.`{table}`"))
            connection.execute(text(f"INSERT INTO `{target}`.`{table}` SELECT * FROM `{source}`.`{table}`"))
        connection.execute(text("SET FOREIGN_KEY_CHECKS=1"))
    engine.dispose()
    return len(tables)


def link_media(source: Path, target: Path) -> int:
    if target.resolve() == source.resolve() or target.resolve().is_relative_to(source.resolve()):
        raise SystemExit("The test media folder must be outside the development media folder.")
    if target.exists():
        shutil.rmtree(target)
    count = 0
    for file in source.rglob("*"):
        if not file.is_file():
            continue
        destination = target / file.relative_to(source)
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(file, destination)
        except OSError:
            shutil.copy2(file, destination)
        count += 1
    return count


def create_accounts(target: str, password: str) -> None:
    engine = create_engine(settings.DATABASE_URL.set(database=target))
    with Session(engine) as db:
        for role_code in ROLES:
            role = db.scalar(select(Role).where(Role.code == role_code))
            user = User(
                full_name=f"E2E {role.name}", email=account_email(role_code), password_hash=hash_password(password)
            )
            db.add(user)
            db.flush()
            db.add(UserRole(user_id=user.id, role_id=role.id))
        db.commit()
    engine.dispose()


APP_USER, APP_HOST = "e2e_app", "localhost"


def create_app_user(target: str, password: str) -> None:
    """The production database account (scripts/create_app_user.py), for the test copy, and a
    check that it cannot change the audit log or the tables."""
    engine = create_engine(settings.DATABASE_URL.set(database=target))
    with engine.begin() as connection:
        for statement in app_user.plan(target, APP_USER, APP_HOST, inspect(engine).get_table_names()):
            connection.execute(text(statement), {"password": password} if ":password" in statement else {})
    engine.dispose()
    limited = create_engine(settings.DATABASE_URL.set(database=target, username=APP_USER, password=password))
    with limited.connect() as connection:
        connection.execute(text("SELECT COUNT(*) FROM audit_logs"))
        # What the API does when accounts change: lock the Super Admin role row.
        connection.execute(text("SELECT id FROM roles WHERE code = 'super_admin' FOR UPDATE"))
        connection.rollback()
        for refused in ("UPDATE audit_logs SET action = action", "DELETE FROM audit_logs", "UPDATE roles SET name = name",
                        "ALTER TABLE users ADD COLUMN e2e_probe INT", "DROP TABLE enquiries"):
            try:
                connection.execute(text(refused))
            except OperationalError as error:
                if error.orig.args[0] not in (1142, 1143):  # command denied to user
                    raise
                connection.rollback()
            else:
                raise SystemExit(f"The limited account was allowed: {refused}")
    limited.dispose()


def drop_app_user() -> None:
    engine = create_engine(settings.DATABASE_URL)
    with engine.begin() as connection:
        connection.execute(text(f"DROP USER IF EXISTS '{APP_USER}'@'{APP_HOST}'"))
    engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--media", type=Path, help="Folder for the test media files")
    parser.add_argument("--drop-app-user", action="store_true", help=f"Remove the {APP_USER} account and stop")
    args = parser.parse_args()
    if args.drop_app_user:
        drop_app_user()
        return
    if args.media is None:
        raise SystemExit("--media is required.")
    password = os.environ.get("E2E_PASSWORD", "")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise SystemExit(f"Set E2E_PASSWORD (at least {MIN_PASSWORD_LENGTH} characters).")

    source, target = settings.DB_NAME, f"{settings.DB_NAME}_e2e"
    tables = clone_database(source, target)
    files = link_media(settings.media_root, args.media)
    create_accounts(target, password)
    print(f"{target}: {tables} tables copied from {source}; {files} media files in {args.media}; "
          f"accounts: {', '.join(account_email(r) for r in ROLES)}")
    # With E2E_DB_APP_PASSWORD the API runs as the limited production account (e2e/run.mjs).
    if app_password := os.environ.get("E2E_DB_APP_PASSWORD"):
        create_app_user(target, app_password)
        print(f"Limited account {APP_USER}@{APP_HOST} created for {target}; audit log, roles and tables protected.")


if __name__ == "__main__":
    sys.exit(main())
