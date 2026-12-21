"""Backs up the database and the media folder, and checks a backup by restoring it.

    python -m scripts.backup create --to /var/backups/adclub
    python -m scripts.backup verify /var/backups/adclub/2026-12-28T0200 --scratch /var/tmp/adclub-restore-check

`create` writes one folder per backup, named by its time (UTC):

- `database.sql.gz`: `mysqldump --single-transaction` of DB_NAME (a consistent copy while
  the site runs; tables, data, routines and triggers);
- `media.tar.gz`: everything under MEDIA_ROOT (originals, website copies, thumbnails);
- `manifest.json`: the row count of every table and the size and SHA-256 of every media file,
  taken at the same time, so that a restore can be checked against them.

`verify` restores a backup into an **isolated** database (`<DB_NAME>_restore_check`, made
for the check and removed afterwards) and a scratch folder, then compares both with the
manifest. It never touches DB_NAME or MEDIA_ROOT. To restore for real, see
docs/BACKUP_AND_RECOVERY.md.

Database credentials come from the usual environment (DB_HOST, DB_PORT, DB_USER,
DB_PASSWORD); they are passed to the MySQL tools in a temporary option file, never on the
command line. The account needs SELECT, SHOW VIEW, TRIGGER, LOCK TABLES and PROCESS for
`create`, and CREATE and DROP for `verify`. MYSQL_BIN may name the folder of mysqldump and mysql.
"""

import argparse
import contextlib
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

from app.core.config import settings


RESTORE_SUFFIX = "_restore_check"


def tool(name: str) -> str:
    folder = os.environ.get("MYSQL_BIN")
    found = shutil.which(name, path=folder) if folder else shutil.which(name)
    if not found:
        sys.exit(f"{name} was not found. Install the MySQL client tools or set MYSQL_BIN.")
    return found


@contextlib.contextmanager
def option_file() -> Iterator[str]:
    """The connection details for the MySQL tools, readable by this user only."""
    handle, path = tempfile.mkstemp(suffix=".cnf")
    try:
        with os.fdopen(handle, "w") as f:
            f.write(
                "[client]\n"
                f"host={settings.DB_HOST}\nport={settings.DB_PORT}\n"
                f"user={settings.DB_USER}\npassword=\"{settings.DB_PASSWORD}\"\n"
            )
        os.chmod(path, 0o600)
        yield path
    finally:
        os.remove(path)


def table_counts(database: str) -> dict[str, int]:
    engine = create_engine(settings.DATABASE_URL.set(database=database))
    with engine.connect() as connection:
        tables = inspect(connection).get_table_names()
        counts = {t: connection.execute(text(f"SELECT COUNT(*) FROM `{t}`")).scalar_one() for t in tables}
    engine.dispose()
    return counts


def media_files(root: Path) -> dict[str, dict[str, int | str]]:
    files = {}
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        digest = hashlib.sha256()
        with path.open("rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                digest.update(block)
        files[path.relative_to(root).as_posix()] = {"size": path.stat().st_size, "sha256": digest.hexdigest()}
    return files


def create(destination: Path) -> Path:
    folder = destination / datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    folder.mkdir(parents=True)
    with option_file() as options:
        dump = subprocess.Popen(
            [tool("mysqldump"), f"--defaults-extra-file={options}", "--single-transaction", "--routines",
             "--triggers", "--hex-blob", "--default-character-set=utf8mb4", "--set-gtid-purged=OFF",
             "--no-tablespaces", settings.DB_NAME],
            stdout=subprocess.PIPE,
        )
        with gzip.open(folder / "database.sql.gz", "wb") as out:
            shutil.copyfileobj(dump.stdout, out)
        if dump.wait() != 0:
            sys.exit("mysqldump failed; the backup is incomplete.")
    counts = table_counts(settings.DB_NAME)

    root = settings.media_root
    with tarfile.open(folder / "media.tar.gz", "w:gz") as archive:
        archive.add(root, arcname="media")
    manifest = {
        "created_at": datetime.now(UTC).isoformat(),
        "database": settings.DB_NAME,
        "tables": counts,
        "media": media_files(root),
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1))
    size = sum(p.stat().st_size for p in folder.iterdir())
    print(f"Backup {folder}: {len(counts)} tables, {len(manifest['media'])} media files, {size / 1e6:.1f} MB.")
    return folder


def verify(folder: Path, scratch: Path) -> None:
    manifest = json.loads((folder / "manifest.json").read_text())
    database = f"{settings.DB_NAME}{RESTORE_SUFFIX}"
    if scratch.resolve() == settings.media_root or scratch.resolve().is_relative_to(settings.media_root):
        sys.exit("The scratch folder must be outside MEDIA_ROOT.")

    server = create_engine(settings.DATABASE_URL)
    with server.begin() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS `{database}`"))
        connection.execute(text(f"CREATE DATABASE `{database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"))
    problems: list[str] = []
    try:
        with option_file() as options, gzip.open(folder / "database.sql.gz", "rb") as sql:
            load = subprocess.Popen(
                [tool("mysql"), f"--defaults-extra-file={options}", "--default-character-set=utf8mb4", database],
                stdin=subprocess.PIPE,
            )
            shutil.copyfileobj(sql, load.stdin)  # the tool reads the dump unpacked
            load.stdin.close()
        if load.wait() != 0:
            sys.exit("The database dump did not load.")
        restored = table_counts(database)
        for table, count in manifest["tables"].items():
            if restored.get(table) != count:
                problems.append(f"table {table}: {restored.get(table)} rows restored, {count} in the manifest")

        if scratch.exists():
            shutil.rmtree(scratch)
        scratch.mkdir(parents=True)
        with tarfile.open(folder / "media.tar.gz", "r:gz") as archive:
            archive.extractall(scratch, filter="data")
        files = media_files(scratch / "media")
        for name, expected in manifest["media"].items():
            if files.get(name) != expected:
                problems.append(f"media {name}: missing or different")
        extra = files.keys() - manifest["media"].keys()
        problems += [f"media {name}: not in the manifest" for name in sorted(extra)]
    finally:
        with server.begin() as connection:
            connection.execute(text(f"DROP DATABASE IF EXISTS `{database}`"))
        server.dispose()
        shutil.rmtree(scratch, ignore_errors=True)

    if problems:
        print("\n".join(problems[:50]))
        sys.exit(f"The backup does NOT restore cleanly: {len(problems)} differences.")
    print(f"Backup {folder.name} restores cleanly: {len(manifest['tables'])} tables with "
          f"{sum(manifest['tables'].values())} rows and {len(manifest['media'])} media files match the manifest.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("create", help="Back up the database and media")
    make.add_argument("--to", required=True, type=Path, help="Folder that holds the backups")
    check = commands.add_parser("verify", help="Restore a backup into an isolated database and folder and compare")
    check.add_argument("backup", type=Path)
    check.add_argument("--scratch", required=True, type=Path, help="Empty folder for the restored media")
    args = parser.parse_args()
    if args.command == "create":
        create(args.to)
    else:
        verify(args.backup, args.scratch)


if __name__ == "__main__":
    main()
