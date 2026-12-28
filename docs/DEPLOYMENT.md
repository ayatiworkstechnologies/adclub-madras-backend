# Production deployment

How to put Module 1 of the Ad Club Madras website on a production server, update it, and roll it back.

The deployment is native on one Ubuntu 24.04 VPS: no Docker or Docker Compose. Both applications run under **PM2**, from a Python virtual environment (API) and a Node.js install (website). nginx and certbot handle HTTPS. MySQL and the media folder live on the same server.

Every value in angle brackets (`<site-domain>`, passwords, SMTP details) must come from the club or its host. None is invented in this repository. The ready-made files are in `deploy/`:

| File | Installed as |
|---|---|
| `deploy/env/backend.env.example` | `/etc/adclub/api.env` |
| `deploy/env/frontend.env.example` | `/etc/adclub/web.env` |
| `deploy/pm2/ecosystem.config.js` | used in place: PM2 runs `adclub-api`, `adclub-web`, `adclub-notify-retry` and `adclub-meta-sync` from it |
| `deploy/backup/adclub-backup.service`, `.timer` | `/etc/systemd/system/` (the daily backup) |
| `deploy/nginx/adclubmadras.conf` | `/etc/nginx/sites-available/adclubmadras.conf` |

### First deployment, in order

Each step points to the section with the exact commands. Do not start a step before the one above it has passed.

1. **Server:** install the packages, create the `adclub` user and the folders (section 1). Check out the release into `/srv/adclub/releases/<release-tag>/` and point `current` at it.
2. **Database:** create `adclub_madras` and the admin account, then `alembic upgrade head` and `seed_roles` (section 2).
3. **Content and media:** restore the development backup (option A) or run the imports (option B) into the database and `/srv/adclub/media` (section 3). After a restore, run `alembic upgrade head` again.
4. **Limited account:** `create_app_user` (section 2). Run it after step 3, so it covers every table.
5. **Environment files:** fill `api.env` and `web.env`, including `CREDENTIALS_KEY`; copy that key to the club's password manager (section 4).
6. **Super Admin:** `create_super_admin` (section 5).
7. **PM2:** start the API, check `/health/database`, build the website from an empty cache, then start the website, the email retry job and the Meta sync job; `pm2 save` and `pm2 startup` (section 6).
8. **nginx and HTTPS:** certificate, `nginx -t`, reload (section 7).
9. **Backups:** install the backup timer, take the first backup and `verify` it (docs/BACKUP_AND_RECOVERY.md, section 1).
10. **Checks:** section 8, then the client's UAT (`handover/CLIENT-UAT-CHECKLIST.md`).
11. **Meta Ads (when the club gives access):** an admin enters the details in **Integration Settings › Meta details**, then compares one week with Ads Manager.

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
- Python 3.12 with `python3.12-venv`, Node.js 22 LTS, PM2 6, MySQL 8.0, nginx 1.24 or newer, certbot.
- Install them natively, for example:
  ```text
  sudo apt install python3.12 python3.12-venv mysql-server nginx certbot apache2-utils
  # Node.js 22 LTS from NodeSource or the official binaries, then:
  sudo npm install -g pm2@6
  ```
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

On 22 Dec 2026 a 12th migration was added, `f4a7c2e9b1d5`, which tracks enquiry emails and adds four columns to `enquiries`. On a new, empty database, `upgrade head`, `check`, `downgrade -1`, `upgrade head` and `check` each exited 0. It was then applied to the development database. A server that already runs the earlier release needs `alembic upgrade head` (section 9, step 4). `create_app_user` does not need to run again, because no table was added.

On 23 Dec 2026 two more were added. `b3c8e1f6a2d4` (PGDA campaigns and leads) adds the table `enquiry_notes`. `c7d2a9f4e1b8` (Meta Ads reporting) adds three columns to `enquiries` and eight `meta_*` tables. On the test databases, `upgrade head`, `check`, `downgrade -1`, `upgrade head` and `check` each exited 0; both were then applied to the development database. A server on the earlier release needs `alembic upgrade head`, **then `create_app_user` again**, so the limited account gets rights on the new tables.

On 24 Dec 2026 `d1e5b7a3c9f2` added the table `meta_credentials` (the Meta details entered in the CMS, token and secret encrypted). On a test database, `downgrade -1`, `upgrade head` and `check` each exited 0; it was then applied to the development database. A server on the earlier release needs `alembic upgrade head`, then `create_app_user` again, and `CREDENTIALS_KEY` in `api.env`.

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
- SMTP. Leave `SMTP_HOST` empty until the club gives a mail server; nothing is sent then, and staff check **Enquiries**. With it set, each new enquiry or job is emailed with its details to `ENQUIRY_NOTIFY_EMAILS`, or to the form's own list (`ENQUIRY_NOTIFY_EMAILS_CONTACT`, `_PGDA`, `_JOB`) when that is filled in. Answering the email answers the sender. Use `SMTP_SSL=true` for port 465.
  - The enquiry is always saved first. Each enquiry shows under **Enquiries** whether its email was sent, failed (with the mail server's reason) or was off.
  - Failed emails are tried again every 15 minutes by the PM2 job `adclub-notify-retry`, 5 attempts at most, and never sent twice. `python -m scripts.retry_notifications --list` shows what is waiting.
  - These emails carry personal details (name, email, phone, message) to the recipients' mailboxes. Two rules are enforced:
    - **Club addresses only.** `ENQUIRY_NOTIFY_ALLOWED_DOMAINS` lists the club's mail domains, and every recipient must be at one of them. Otherwise the API does not start, and says which address is wrong.
    - **TLS only.** `SMTP_STARTTLS=true` (port 587) or `SMTP_SSL=true` (port 465) is required, and the certificate must verify. A server without TLS gets nothing.
  - The failure reason shown to staff is a fixed sentence, such as "The mail server refused the sign-in (code 535)". It never repeats the mail server's own text, host names or addresses.

- Meta Ads (CMS > Digital Marketing). Until it is connected, the CMS shows "Not connected" and nothing calls Meta. What to ask for: `docs/META_ADS_INTEGRATION_PLAN.md` §3.
  - **`CREDENTIALS_KEY`**: set it once, at least 32 random characters (`python3 -c "import secrets; print(secrets.token_urlsafe(48))"`). Keep a copy with the backup recovery notes. Changing or losing it makes the Meta details saved in the CMS unreadable; they must then be entered again.
  - **Usual way:** an admin enters the ad account ID, the system user's token (`ads_read` only, for a system user given the ad account with "View performance"), and optionally the app ID and secret in **Integration Settings › Meta details**. The CMS checks them with Meta before saving, refuses a token that can change ads, stores the token and app secret encrypted (Fernet, key derived from `CREDENTIALS_KEY`), shows only the token's last 4 characters, and records the change in the audit log without the values. The values are sent once from the admin's browser over HTTPS; they never come back to a browser and are never logged or exported.
  - **Or** set `META_AD_ACCOUNT_ID`, `META_ACCESS_TOKEN`, `META_APP_ID` and `META_APP_SECRET` in `/etc/adclub/api.env`. These win over the CMS, which then shows them read-only.
  - Then press **Sync now**, or run `.venv/bin/python -m scripts.meta_sync --check`, and load history with `--since YYYY-MM-DD` (30 days at a time). Both read the details from either place.

The API refuses to start in production with `DEBUG=true` or insecure cookies. API documentation pages are off.

## 5. Super Admin

```text
cd /srv/adclub/current/backend
.venv/bin/python -m scripts.create_super_admin
```

The script asks for the name, an email address the club controls, and the password (12 to 128 characters, never echoed). This closes blocker B1. The Super Admin then adds every other person under **Users & Roles**.

## 6. Build and start with PM2

PM2 runs as the `adclub` user, whose home is `/srv/adclub`, so PM2 keeps its state in `/srv/adclub/.pm2`. Run every `pm2` command as that user, as shown. Only that user can read `/etc/adclub/*.env`.

`deploy/pm2/ecosystem.config.js` defines these processes:

| Process | Runs | Listens on |
|---|---|---|
| `adclub-api` | `.venv/bin/python -m uvicorn app.main:app --workers 2 --timeout-keep-alive 75 --proxy-headers --forwarded-allow-ips 127.0.0.1` | 127.0.0.1:8000 |
| `adclub-web` | `next start --keepAliveTimeout 75000` | 127.0.0.1:3000 |
| `adclub-notify-retry` | `python -m scripts.retry_notifications` every 15 minutes, then exits | nothing |
| `adclub-meta-sync` | `python -m scripts.meta_sync` every 3 hours (minute 15), then exits; does nothing until Meta is connected (details in Integration Settings, or the `META_*` values) | nothing |

It reads `/etc/adclub/api.env` and `web.env` each time it is loaded, without shell expansion, and refuses to start while a template placeholder such as `<site-domain>` is still in either file. The file itself holds no secret.

```text
P='sudo -u adclub -H'
ECO=/srv/adclub/current/backend/deploy/pm2/ecosystem.config.js

# API first
$P pm2 start $ECO --only adclub-api
curl -fsS http://127.0.0.1:8000/api/v1/health/database

# Website: build while the API runs, from an empty cache, with the production environment
$P bash -c 'cd /srv/adclub/current/frontend && npm ci && rm -rf .next && set -a && . /etc/adclub/web.env && set +a && npm run build'
$P pm2 start $ECO --only adclub-web
$P pm2 start $ECO --only adclub-notify-retry    # shows "stopped" between its runs
$P pm2 start $ECO --only adclub-meta-sync       # likewise

# Start both again after a reboot
$P pm2 save
sudo env PATH=$PATH pm2 startup systemd -u adclub --hp /srv/adclub    # creates pm2-adclub.service
sudo chmod 700 /srv/adclub/.pm2       # PM2 keeps the processes' environment in its saved list

# Keep the logs from filling the disk
$P pm2 install pm2-logrotate
$P pm2 set pm2-logrotate:max_size 20M
$P pm2 set pm2-logrotate:retain 14
```

Everyday commands: `$P pm2 status`, `$P pm2 logs adclub-api`, `$P pm2 restart adclub-api adclub-web`. After changing an env file, run `$P pm2 startOrReload $ECO --update-env`; a plain restart keeps the old values. Logs are in `/srv/adclub/.pm2/logs/`.

The **empty cache** matters. A `.next/cache` left from a build against another database leaves event pages answering 404 and images missing (blocker B10).

### Timeouts

These must stay in this order, or reused connections fail now and then with "connection reset" (blocker B9):

| Layer | Setting | Value |
|---|---|---|
| nginx → apps | upstream `keepalive_timeout` | 60 s |
| uvicorn | `--timeout-keep-alive` | 75 s |
| Next.js | `next start --keepAliveTimeout` | 75 s (its default, 5 s, is shorter than nginx's 60 s) |
| nginx | `proxy_read_timeout`, `proxy_send_timeout` | 120 s (large uploads) |
| nginx | `client_max_body_size` | 25 MB (one file of at most 20 MB per request) |

## 7. nginx and HTTPS

```text
sudo cp deploy/nginx/adclubmadras.conf /etc/nginx/sites-available/
sudo sed -i 's/<site-domain>/adclubmadras.com/g' /etc/nginx/sites-available/adclubmadras.conf   # the confirmed domain
sudo mkdir -p /var/www/letsencrypt
# The HTTPS blocks need the certificate before nginx accepts the file: issue it first, with
# nginx stopped for a few seconds.
sudo certbot certonly --standalone -d <site-domain> -d www.<site-domain> \
  --pre-hook "systemctl stop nginx" --post-hook "systemctl start nginx"
sudo ln -s /etc/nginx/sites-available/adclubmadras.conf /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
# Renew through nginx from now on, without stopping it:
sudo certbot certonly --webroot -w /var/www/letsencrypt -d <site-domain> -d www.<site-domain> --force-renewal
sudo certbot renew --dry-run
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

**Tested on 22 Dec 2026** in Docker, with nginx 1.24 (the Ubuntu 24.04 version) and 1.27, in front of a production build. The file first failed on 1.24 with `unknown directive "http2"`. It now puts `http2` on the `listen` line, which passes on both. On 1.25 and newer, `nginx -t` warns that this form is deprecated; the warning is harmless. Through the file, `scripts/smoke_test.py` passed every check, and a forged `X-Forwarded-For` was replaced by the real address. Details: `docs/STAGING_DEPLOYMENT.md`, section 6. Docker served only as a stand-in nginx on the development machine for that test. It is not part of development, staging or production, and checks from now on run natively on the VPS (`docs/STAGING_DEPLOYMENT.md`, section 11).

## 8. Checks after deployment

```text
curl -fsS http://127.0.0.1:8000/api/v1/health            # "status": "healthy"
curl -fsS http://127.0.0.1:8000/api/v1/health/database   # "status": "healthy" once MySQL answers
curl -sI https://<site-domain>/ | grep -i -E 'strict-transport|content-security|x-frame'
curl -s https://<site-domain>/sitemap.xml | head -5       # addresses use https://<site-domain>
```

From any other machine, `python -m scripts.smoke_test https://<site-domain>` runs about 40 read-only checks of pages, headers, routing and closed endpoints (`docs/STAGING_DEPLOYMENT.md`, section 9).

Then, in a browser:

1. Log in as the Super Admin.
2. Publish one small change and see it on the site.
3. Upload one image.
4. Send a test message from the Contact page and find it under **Enquiries**.
5. Try a wrong password once, and confirm the API log shows the visitor's real address, not `127.0.0.1`:
   ```text
   grep "Login failed" /srv/adclub/.pm2/logs/adclub-api-*.log | tail -1
   ```
6. Run `systemctl list-timers adclub-backup.timer` and confirm the next backup is scheduled.
7. Run `sudo -u adclub -H pm2 status`: `adclub-api` and `adclub-web` are `online`, and `adclub-notify-retry` and `adclub-meta-sync` are listed. Reboot once, and confirm they come back by themselves.
8. With SMTP set: send one message from each form (Contact, PGDA, Careers). Each recipient list gets its email. Under **Enquiries**, each shows "Email alert: Sent".

The full client test list is `handover/CLIENT-UAT-CHECKLIST.md`.

## 9. Updating to a new release

1. Back up: `python -m scripts.backup create --to /srv/adclub/backups`.
2. Check out the new release into `/srv/adclub/releases/<new-tag>/`. Install with `pip install -r requirements.txt` and `npm ci`.
3. Build the website in the new folder from an empty cache, as in section 6, while the **current** API runs.
4. If the release has migrations: `alembic upgrade head` with the admin account, then `create_app_user` again.
5. Switch: `ln -sfn /srv/adclub/releases/<new-tag> /srv/adclub/current`.
6. Restart: `sudo -u adclub -H pm2 startOrReload /srv/adclub/current/backend/deploy/pm2/ecosystem.config.js --update-env`, then `sudo -u adclub -H pm2 save`.
7. Run the checks in section 8.

## 10. Rolling back

**Code only (no migration in the release):** point `current` back, then restart. This takes about a minute:

```text
ln -sfn /srv/adclub/releases/<previous-tag> /srv/adclub/current
sudo -u adclub -H pm2 startOrReload /srv/adclub/current/backend/deploy/pm2/ecosystem.config.js --update-env
sudo -u adclub -H pm2 save
```

**The release ran a migration:**

1. If the release notes say the migration can be undone without losing data, run `alembic downgrade <previous-revision>` with the admin account before switching back.
2. Otherwise restore the backup taken in step 1 of section 9 (docs/BACKUP_AND_RECOVERY.md, section 3). Restoring loses the changes made since that backup, including new enquiries. If the site was live in between, note the new enquiries under **Enquiries** first: there is no export.

Keep the last three release folders, so that a rollback never needs a new build.

## 11. Monitoring

- Check `/api/v1/health/database` from the server or the monitoring host (add it to the `allow` lines in nginx) every minute.
- Read the logs with `sudo -u adclub -H pm2 logs`, in `/srv/adclub/.pm2/logs/`, and in `/var/log/nginx/adclub.error.log`.
- `pm2 status` shows the restart count. A count that keeps rising means a process crashes on start: read its error log.
- Watch disk space under `/srv/adclub` (media and backups).
- Renew the TLS certificate with the certbot timer. Test it with `sudo certbot renew --dry-run`.
