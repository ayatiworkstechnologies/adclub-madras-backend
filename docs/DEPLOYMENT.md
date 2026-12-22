# Production deployment

How to put Module 1 of the Ad Club Madras website on a production server, update it, and roll it back.

Every value in angle brackets (`<site-domain>`, passwords, SMTP details) must come from the club or its host. None is invented in this repository. The ready-made files are in `deploy/`:

| File | Installed as |
|---|---|
| `deploy/env/backend.env.example` | `/etc/adclub/api.env` |
| `deploy/env/frontend.env.example` | `/etc/adclub/web.env` |
| `deploy/systemd/adclub-api.service` | `/etc/systemd/system/adclub-api.service` |
| `deploy/systemd/adclub-web.service` | `/etc/systemd/system/adclub-web.service` |
| `deploy/backup/adclub-backup.service`, `.timer` | `/etc/systemd/system/` |
| `deploy/nginx/adclubmadras.conf` | `/etc/nginx/sites-available/adclubmadras.conf` |

## 1. What production looks like

```text
browser ──HTTPS──▶ nginx :443 ──┬── /api/v1/*  ──▶ FastAPI (uvicorn) 127.0.0.1:8000 ──▶ MySQL 127.0.0.1:3306
                                │                                       └──▶ /srv/adclub/media
                                └── everything else ──▶ Next.js 127.0.0.1:3000 ──▶ FastAPI (server-side reads)
FastAPI ──▶ Next.js 127.0.0.1:3000/api/revalidate   (refreshes pages after a publish)
```

- Only nginx listens on the internet (ports 80 and 443). The API, the website and MySQL listen on `127.0.0.1` only.
- nginx **overwrites** `X-Forwarded-For` with the real client address. uvicorn trusts that header only from `127.0.0.1`. The login and enquiry limits per IP therefore see the real visitor (blocker B2).
- One domain serves both the site and the API (`https://<site-domain>/api/v1/…`). A separate API domain is not needed.

### Server requirements

- Ubuntu 24.04 LTS or similar: 2 vCPU, 4 GB RAM, and 40 GB disk or more. The media folder is about 1.1 GB today and grows with every album.
- Python 3.12, Node.js 22 LTS, MySQL 8.0, nginx, certbot.
- A DNS `A` record for `<site-domain>` and `www.<site-domain>` pointing at the server.

### Folder layout

```text
/srv/adclub/
  releases/<release-tag>/backend     one folder per release (git checkout)
  releases/<release-tag>/frontend
  current -> releases/<release-tag>  symlink; the services run from here
  media/                             MEDIA_ROOT: persistent, never inside a release (blocker B3)
  backups/                           daily backups (docs/BACKUP_AND_RECOVERY.md)
/etc/adclub/api.env, web.env, backup.env   mode 600; never in Git
```

```text
sudo useradd --system --home /srv/adclub --shell /usr/sbin/nologin adclub
sudo mkdir -p /srv/adclub/{releases,media,backups} /etc/adclub
sudo chown -R adclub:adclub /srv/adclub
```

## 2. Database

Three MySQL accounts, each with only what it needs:

| Account | Used by | Rights |
|---|---|---|
| `adclub_admin` (or root) | migrations, seeds, imports, restores | all on `adclub_madras` |
| `adclub_app` | the running API | made by `scripts/create_app_user.py`: no table changes, roles read-only, audit log `SELECT` and `INSERT` only, plus `LOCK TABLES` (needed for the lock that keeps account changes in order; it changes no data) |
| `adclub_backup` | the backup timer | `SELECT, SHOW VIEW, TRIGGER, LOCK TABLES, PROCESS` |

```sql
CREATE DATABASE adclub_madras CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'adclub_admin'@'localhost' IDENTIFIED BY '<password>';
GRANT ALL ON adclub_madras.* TO 'adclub_admin'@'localhost';
```

Run the steps below with the admin account in the environment (`DB_USER=adclub_admin`), never with the app's file:

```text
cd /srv/adclub/current/backend
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
export $(grep -v '^#' /etc/adclub/admin.env | xargs)     # DB_* of adclub_admin, kept apart from api.env
.venv/bin/alembic upgrade head                           # creates every table
.venv/bin/python -m scripts.seed_roles
APP_DB_PASSWORD='<password of adclub_app>' .venv/bin/python -m scripts.create_app_user --user adclub_app --host localhost
```

`create_app_user` can first print its SQL with `--print`. Run it again after any migration that adds a table: a new table needs its grant.

**Tested on 21 Dec 2026:** `e2e_app`, made by the same script, ran the whole browser suite. Changing or deleting audit entries, changing roles, altering tables and dropping tables were each refused by MySQL. The first such run found that adding an account failed under this account: the API locks the Super Admin role row, and MySQL allows that only with `LOCK TABLES` as well. The script now grants it.

### Migration history

Alembic has 11 migrations in one line, head `e8b2d4f7a1c3`. On an empty, isolated database the following each exited 0, with no drift: `upgrade head`, `check`, `downgrade base`, `upgrade head` again, and `seed_roles` (log: `qa-reports/release/migrations.log`).

## 3. Content and media

Choose **one** of these, with the club:

**A. Move the development content (recommended).** The development database holds the imported content and every edit made in the CMS since. Move it with the backup tool:

1. On the development machine: `python -m scripts.backup create --to <folder>`, then `verify`.
2. Copy the backup folder to the server.
3. Restore it into `adclub_madras` and `/srv/adclub/media` (docs/BACKUP_AND_RECOVERY.md, section 3, steps 4 to 6).
4. In the CMS, deactivate any development-only accounts under **Users & Roles**.

**B. Start from the archives.** Run the imports in the order shown in `MODULE_1_STATUS.md` section 5 (Setup), then `python -m scripts.launch_corrections --apply`. They never overwrite content already saved in the CMS. Edits made in development are not carried over.

In both cases, `MEDIA_ROOT` must be `/srv/adclub/media`, owned by `adclub`.

## 4. Environment files

```text
sudo cp deploy/env/backend.env.example  /etc/adclub/api.env
sudo cp deploy/env/frontend.env.example /etc/adclub/web.env
sudo chmod 600 /etc/adclub/*.env && sudo chown adclub:adclub /etc/adclub/*.env
```

Fill in every `<…>`:

- `FRONTEND_ORIGIN` (API) and `SITE_URL` (website): `https://<site-domain>`, with no trailing slash. `SITE_URL` must be set **before** `next build`. Canonical links, the sitemap and share links are built from it (blocker B6).
- `REVALIDATE_SECRET`: the same new value in both files. Generate it with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`. Never reuse the development value.
- `DB_USER=adclub_app` and its password.
- `CMS_ENABLED=true` (blocker B4).
- SMTP. Leave `SMTP_HOST` empty until the club gives a mail server; nothing is sent then, and staff check **Enquiries**. With it set, `ENQUIRY_NOTIFY_EMAILS` receive an alert, without personal details, for each new enquiry or job.

The API refuses to start in production with `DEBUG=true` or insecure cookies. API documentation pages are off.

## 5. Super Admin

```text
cd /srv/adclub/current/backend
.venv/bin/python -m scripts.create_super_admin
```

The script asks for the name, an email address the club controls, and the password (12 to 128 characters, never echoed). This closes blocker B1. The Super Admin then adds every other person under **Users & Roles**.

## 6. Build and start

```text
# API
sudo cp deploy/systemd/adclub-api.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now adclub-api
curl -fsS http://127.0.0.1:8000/api/v1/health/database

# Website: build while the API runs, from an empty cache, with the production environment
cd /srv/adclub/current/frontend
npm ci
rm -rf .next
set -a; . /etc/adclub/web.env; set +a
npm run build
sudo cp ../backend/deploy/systemd/adclub-web.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now adclub-web
```

The **empty cache** matters. A `.next/cache` left from a build against another database leaves event pages answering 404 and images missing (blocker B10).

### Timeouts

These must stay in this order, or reused connections fail now and then with "connection reset" (blocker B9):

| Layer | Setting | Value |
|---|---|---|
| nginx → apps | upstream `keepalive_timeout` | 60 s |
| uvicorn | `--timeout-keep-alive` | 75 s |
| nginx | `proxy_read_timeout`, `proxy_send_timeout` | 120 s (large uploads) |
| nginx | `client_max_body_size` | 25 MB (one file of at most 20 MB per request) |

## 7. nginx and HTTPS

```text
sudo cp deploy/nginx/adclubmadras.conf /etc/nginx/sites-available/
sudo sed -i 's/<site-domain>/adclubmadras.com/g' /etc/nginx/sites-available/adclubmadras.conf   # the confirmed domain
sudo ln -s /etc/nginx/sites-available/adclubmadras.conf /etc/nginx/sites-enabled/
sudo certbot certonly --webroot -w /var/www/letsencrypt -d <site-domain> -d www.<site-domain>
sudo nginx -t && sudo systemctl reload nginx
```

The file:

- redirects HTTP to HTTPS, and `www` to the bare domain;
- allows TLS 1.2 and 1.3 only;
- sends HSTS for two years. Add `preload` only once the club agrees, because it cannot quickly be undone;
- overwrites the forwarded client address;
- blocks `/api/revalidate` from outside;
- serves build files with a one-year cache;
- lets only the server itself reach the health checks.

The Content-Security-Policy is sent by the website itself (`next.config.ts`). A browser test opens every public page and the main admin screens and fails on any CSP violation.

The nginx file could not be run on the development machine. `nginx -t` on the server is its first check.

## 8. Checks after deployment

```text
curl -fsS http://127.0.0.1:8000/api/v1/health            # "status": "healthy"
curl -fsS http://127.0.0.1:8000/api/v1/health/database   # "status": "healthy" once MySQL answers
curl -sI https://<site-domain>/ | grep -i -E 'strict-transport|content-security|x-frame'
curl -s https://<site-domain>/sitemap.xml | head -5       # addresses use https://<site-domain>
```

Then, in a browser:

1. Log in as the Super Admin.
2. Publish one small change and see it on the site.
3. Upload one image.
4. Send a test message from the Contact page and find it under **Enquiries**.
5. Try a wrong password once, and confirm the API log shows the visitor's real address, not `127.0.0.1`:
   ```text
   journalctl -u adclub-api | grep "Login failed" | tail -1
   ```
6. Run `systemctl list-timers adclub-backup.timer` and confirm the next backup is scheduled.

The full client test list is `handover/CLIENT-UAT-CHECKLIST.md`.

## 9. Updating to a new release

1. Back up: `python -m scripts.backup create --to /srv/adclub/backups`.
2. Check out the new release into `/srv/adclub/releases/<new-tag>/`. Install with `pip install -r requirements.txt` and `npm ci`.
3. Build the website in the new folder from an empty cache, as in section 6, while the **current** API runs.
4. If the release has migrations: `alembic upgrade head` with the admin account, then `create_app_user` again.
5. Switch: `ln -sfn /srv/adclub/releases/<new-tag> /srv/adclub/current`.
6. Restart: `sudo systemctl restart adclub-api adclub-web`.
7. Run the checks in section 8.

## 10. Rolling back

**Code only (no migration in the release):** point `current` back, then restart. This takes about a minute:

```text
ln -sfn /srv/adclub/releases/<previous-tag> /srv/adclub/current
sudo systemctl restart adclub-api adclub-web
```

**The release ran a migration:**

1. If the release notes say the migration can be undone without losing data, run `alembic downgrade <previous-revision>` with the admin account before switching back.
2. Otherwise restore the backup taken in step 1 of section 9 (docs/BACKUP_AND_RECOVERY.md, section 3). Restoring loses the changes made since that backup, including new enquiries. If the site was live in between, note the new enquiries under **Enquiries** first: there is no export.

Keep the last three release folders, so that a rollback never needs a new build.

## 11. Monitoring

- Check `/api/v1/health/database` from the server or the monitoring host (add it to the `allow` lines in nginx) every minute.
- Read the logs with `journalctl -u adclub-api`, `journalctl -u adclub-web` and `/var/log/nginx/adclub.error.log`.
- Watch disk space under `/srv/adclub` (media and backups).
- Renew the TLS certificate with the certbot timer. Test it with `sudo certbot renew --dry-run`.
