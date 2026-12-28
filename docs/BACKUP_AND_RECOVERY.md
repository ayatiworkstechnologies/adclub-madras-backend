# Backup and recovery

The website keeps its data in two places. A backup is only complete when it holds **both**:

| What | Where | Holds |
|---|---|---|
| MySQL database `DB_NAME` | the MySQL server | every page, event, album, job, enquiry, account, revision and audit entry |
| Media folder `MEDIA_ROOT` | `/srv/adclub/media` in production | every uploaded image and PDF: originals, website copies and thumbnails |

The files under `public/` in the website's repository are part of the release, not of the backup: they come back with any deployment.

## 1. Taking a backup

```text
cd /srv/adclub/current/backend
.venv/bin/python -m scripts.backup create --to /srv/adclub/backups
```

This writes one folder per backup, named by its time in UTC (for example `2026-12-28T020000Z`):

- `database.sql.gz`: a consistent `mysqldump --single-transaction` copy, taken while the site runs. It holds tables, data, routines and triggers.
- `media.tar.gz`: the whole media folder.
- `manifest.json`: the row count of every table, and the size and SHA-256 of every media file, taken at the same time.

The database password is passed to `mysqldump` in a temporary file readable only by its owner, never on the command line. Use a **backup account** with `SELECT, SHOW VIEW, TRIGGER, LOCK TABLES, PROCESS`, not the website's own account:

```sql
CREATE USER 'adclub_backup'@'localhost' IDENTIFIED BY '<password>';
GRANT SELECT, SHOW VIEW, TRIGGER, LOCK TABLES ON adclub_madras.* TO 'adclub_backup'@'localhost';
GRANT PROCESS ON *.* TO 'adclub_backup'@'localhost';
```

Put its details in `/etc/adclub/backup.env` (mode 600), in the same form as the API's environment: `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`, `MEDIA_ROOT`.

### Schedule

`deploy/backup/adclub-backup.service` and `adclub-backup.timer` take a backup every day at 02:00 and keep 14 days on the server:

```text
sudo cp deploy/backup/adclub-backup.* /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now adclub-backup.timer
systemctl list-timers adclub-backup.timer     # shows the next run
```

### Off-server copies

A backup on the same disk does not survive the loss of the server. Copy each new backup folder to storage the club controls, such as the hosting provider's object storage or another server, and keep at least:

- the last 14 daily backups;
- one backup per month for 12 months.

The tool to use depends on the host; it is a client decision (see the pending requirements list).

### Before every deployment

Take a backup by hand before running migrations or replacing a release:

```text
.venv/bin/python -m scripts.backup create --to /srv/adclub/backups
```

## 2. Checking a backup

A backup that has never been restored is not proven. Check one each month, and after any change to the backup setup:

```text
.venv/bin/python -m scripts.backup verify /srv/adclub/backups/2026-12-28T020000Z --scratch /var/tmp/adclub-restore-check
```

`verify` works only on **isolated** storage:

1. It restores the database into a new database `<DB_NAME>_restore_check`.
2. It unpacks the media into the scratch folder.
3. It compares the row count of every table, and the size and SHA-256 of every file, with the manifest.
4. It always drops the check database and empties the scratch folder, even when the check fails.

It never reads or writes `DB_NAME` or `MEDIA_ROOT`. The account in the environment needs `CREATE` and `DROP` on `<DB_NAME>_restore_check`. On success it prints, for example:

```text
restores cleanly: 15 tables with 11973 rows and 6187 media files match the manifest
```

It exits with code 1 and names the table or file that differs if anything does not match.

**Tested on 21 Dec 2026** against a full copy of the development data:

- backup: 116 s, 1.12 GB, 15 tables, 6,187 media files;
- verify: 137 s, every table and file matched, exit code 0.

## 3. Restoring

Restore only when the live data is lost or damaged. A restore replaces everything changed since the backup was taken, including enquiries received since then.

1. **Put the site into maintenance.** Stop the website and the API so that nothing writes during the restore:
   ```text
   sudo -u adclub -H pm2 stop adclub-web adclub-api
   ```
2. **Keep the damaged state.** Take a backup of it first, in case something in it is needed later:
   ```text
   .venv/bin/python -m scripts.backup create --to /srv/adclub/backups/before-restore
   ```
3. **Check the backup you will restore:** run `verify` (section 2) on it.
4. **Restore the database** with an administrator account:
   ```text
   mysql -u root -p -e "DROP DATABASE adclub_madras; CREATE DATABASE adclub_madras CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
   gunzip -c /srv/adclub/backups/<backup>/database.sql.gz | mysql -u root -p adclub_madras
   ```
   Dropping the database keeps the grants of `adclub_app`, because they are given per database name. Check with `SHOW GRANTS FOR 'adclub_app'@'localhost';`.
5. **Restore the media.** Move the old folder aside, then unpack. The archive holds a top folder named `media`:
   ```text
   sudo mv /srv/adclub/media /srv/adclub/media.before-restore
   sudo tar -xzf /srv/adclub/backups/<backup>/media.tar.gz -C /srv/adclub/
   sudo chown -R adclub:adclub /srv/adclub/media
   ```
6. **Bring the schema up to date**, in case the backup is older than the release:
   ```text
   .venv/bin/alembic upgrade head
   ```
7. **Start the API, then rebuild the website** from an empty cache, so that pages built from the old data are not served:
   ```text
   sudo -u adclub -H pm2 start adclub-api
   curl -fsS http://127.0.0.1:8000/api/v1/health/database
   sudo -u adclub -H bash -c 'cd /srv/adclub/current/frontend && rm -rf .next/cache && set -a && . /etc/adclub/web.env && set +a && npm run build'
   sudo -u adclub -H pm2 start adclub-web
   ```
8. **Check the site:** the homepage, one event, one album, an admin login and the Media Library.
9. Once the site is confirmed, remove `/srv/adclub/media.before-restore`.

### Restoring one file or one page

- **A page section or a record:** do not restore the database. Open it in the CMS, choose **History**, and restore an earlier version. Every saved version is kept.
- **A deleted media file:** unpack the backup into a scratch folder, `tar -xzf media.tar.gz -C /var/tmp/x`, and upload the file again in the Media Library.

## 4. What is not in the backup

- **Environment files** (`/etc/adclub/*.env`): keep a copy in the club's password manager, never in Git.
- **`CREDENTIALS_KEY`** (in `api.env`) deserves its own note. The database backup holds the Meta access token and app secret only encrypted with it. Restoring a backup on a server with the same key brings the Meta connection back; with another key, or none, Integration Settings says the saved details "can no longer be read", and an Admin enters them again (nothing else is lost). So: keep the key in the password manager, separately from the backups, and never change it on a running server unless the Meta details will be entered again. Losing the key never exposes the token: the backup alone cannot be decrypted.
- **TLS certificates:** renewed by Let's Encrypt; they can be issued again.
- **The application code:** in Git; each release is a tagged commit.
