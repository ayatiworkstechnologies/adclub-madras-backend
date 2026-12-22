"""Creates (or updates) the limited MySQL account that the API runs with in production.

The account may read and change content, but cannot alter tables, change roles or rewrite
history:

- audit_logs: SELECT and INSERT only, so the audit log cannot be changed or deleted;
- roles, permissions, role_permissions, alembic_version: SELECT only (and LOCK TABLES on the
  database, which a locking read of roles needs; it changes no data);
- every other table: SELECT, INSERT, UPDATE, DELETE.

Migrations (`alembic upgrade head`) and the seed and import scripts run with a separate
account that may change tables. A table added by a later migration needs its grant here.

Run with an administrator account in the environment (DB_USER, DB_PASSWORD as usual):

    APP_DB_PASSWORD=... python -m scripts.create_app_user --user adclub_app --host localhost
    python -m scripts.create_app_user --user adclub_app --host localhost --print   # SQL only

The password is read from APP_DB_PASSWORD and never printed.
"""

import argparse
import os
import sys

from sqlalchemy import create_engine, inspect, text

from app.core.config import settings


READ_ONLY = {"roles", "permissions", "role_permissions", "alembic_version"}
APPEND_ONLY = {"audit_logs"}
FULL = "SELECT, INSERT, UPDATE, DELETE"


def grants(database: str, tables: list[str], account: str) -> list[str]:
    statements = []
    for table in sorted(tables):
        rights = "SELECT" if table in READ_ONLY else "SELECT, INSERT" if table in APPEND_ONLY else FULL
        statements.append(f"GRANT {rights} ON `{database}`.`{table}` TO {account}")
    return statements


def plan(database: str, user: str, host: str, tables: list[str]) -> list[str]:
    account = f"'{user}'@'{host}'"
    return [
        f"CREATE USER IF NOT EXISTS {account} IDENTIFIED BY :password",
        f"ALTER USER {account} IDENTIFIED BY :password",
        # Start from nothing, so that a re-run also takes away rights given by hand
        f"REVOKE ALL PRIVILEGES, GRANT OPTION FROM {account}",
        *grants(database, tables, account),
        # Changes to accounts wait for each other by locking the Super Admin role row
        # (SELECT ... FOR UPDATE, users/service.py). MySQL allows a locking read only with
        # UPDATE, DELETE or LOCK TABLES as well; LOCK TABLES changes no data, so roles stay
        # read-only.
        f"GRANT LOCK TABLES ON `{database}`.* TO {account}",
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--user", required=True)
    parser.add_argument("--host", default="localhost", help="Where the API connects from (default: localhost)")
    parser.add_argument("--database", default=settings.DB_NAME)
    parser.add_argument("--print", action="store_true", help="Print the SQL instead of running it")
    args = parser.parse_args()

    engine = create_engine(settings.DATABASE_URL.set(database=args.database))
    tables = inspect(engine).get_table_names()
    missing = (READ_ONLY | APPEND_ONLY) - set(tables)
    if missing:
        sys.exit(f"{args.database} has no {', '.join(sorted(missing))}: run `alembic upgrade head` first.")
    statements = plan(args.database, args.user, args.host, tables)

    if args.print:
        print(";\n".join(s.replace(":password", "'<password>'") for s in statements) + ";")
        return
    password = os.environ.get("APP_DB_PASSWORD", "")
    if len(password) < 16:
        sys.exit("Set APP_DB_PASSWORD to at least 16 characters.")
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement), {"password": password} if ":password" in statement else {})
    engine.dispose()
    print(f"'{args.user}'@'{args.host}' may use {args.database}: {len(tables)} tables, audit log append-only.")


if __name__ == "__main__":
    main()
