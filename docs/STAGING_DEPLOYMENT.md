# Staging deployment plan

Prepared 22 Dec 2026. Nothing has been deployed. This plan puts the Module 1 release on a
password-protected staging server, so the club can run the acceptance test
(`handover/CLIENT-UAT-CHECKLIST.md`) before launch. Staging uses the production files and
steps from `docs/DEPLOYMENT.md`. This document lists only what differs, the order of work,
what must be supplied first (section 10) and what can only be checked on the VPS (section 11).

The deployment is native: Ubuntu 24.04, a Python virtual environment with uvicorn for the API,
Node.js for the website, PM2 for both processes, MySQL, nginx and certbot. Docker and Docker
Compose are not used in development, testing, staging or production.

## 1. Release to deploy

| Repository | Branch | Commit | State on 22 Dec |
|---|---|---|---|
| adclub-madras-backend | main | `7d79278` "final" | clean, same as origin/main |
| adclub-madras-frontend | main | `1423aab` "final" | clean, same as origin/main |

Changes since then, not yet committed:

- this document, `deploy/nginx/adclubmadras-staging.conf` and `scripts/smoke_test.py`;
- an nginx fix in `deploy/nginx/adclubmadras.conf` (section 6);
- `deploy/pm2/ecosystem.config.js`, which replaces the two systemd service files for the apps
  (`deploy/systemd/` is removed; the backup timer stays a systemd timer);
- the PM2 steps in `DEPLOYMENT.md` and `BACKUP_AND_RECOVERY.md`.
Commit them, then tag both repositories (for example `v1.0.0-rc1`). The server checks out
the tag, never a moving branch.

## 2. Environment templates

`deploy/env/backend.env.example` and `deploy/env/frontend.env.example` are complete. Every
setting the code reads is either in them or safely left at its default. They hold
placeholders only. Staging uses them unchanged, except for these values:

| File | Setting | Staging value |
|---|---|---|
| api.env | `FRONTEND_ORIGIN` | `https://<staging-domain>` |
| web.env | `SITE_URL` | `https://<staging-domain>` (set before `next build`) |
| both | `REVALIDATE_SECRET` | a new value made on the server, never the development or production one |
| api.env | `DB_PASSWORD` | a new password for staging's own `adclub_app` |
| api.env | `SMTP_HOST` | empty, or a test inbox: staging must not send alerts to club staff |
| api.env | `ENQUIRY_NOTIFY_EMAILS` and `_CONTACT`, `_PGDA`, `_JOB` | empty, or the test inbox |

Keep `APP_ENV=production` and `CMS_ENABLED=true` on staging, so it behaves exactly as live.
Two more files are needed that have no template:

- `/etc/adclub/admin.env`: `DB_USER=adclub_admin`, its password, `DB_NAME`, and `MEDIA_ROOT`.
  It is used only for migrations, `create_app_user` and restores.
- `/etc/adclub/backup.env`: a copy of `api.env` with `DB_USER=adclub_backup` and its password.

All four files: mode 600, owner `adclub`, never in Git.

## 3. Frontend and backend configuration

The same as production (`DEPLOYMENT.md` sections 1, 4 and 6):

- **API:** PM2 process `adclub-api` runs `.venv/bin/python -m uvicorn` on 127.0.0.1:8000 with 2 workers, `--timeout-keep-alive 75` and `--proxy-headers --forwarded-allow-ips 127.0.0.1`.
- **Website:** PM2 process `adclub-web` runs `next start` on 127.0.0.1:3000.
- **Settings:** both processes take their settings from `/etc/adclub/api.env` and `web.env`, read by `deploy/pm2/ecosystem.config.js`. It refuses to start while any `<…>` placeholder is left.
- **Build:** build from an empty `.next` with `web.env` loaded, while the API runs.
- **Boot:** `pm2 save` and `pm2 startup` bring both back after a reboot. `pm2-logrotate` keeps the logs small.
- **Server software:** Ubuntu 24.04, Python 3.12 with venv, Node.js 22 LTS, PM2 6, MySQL 8.0, nginx 1.24 or newer, certbot.

Staging and production may later share one server. In that case staging needs its own:

- folder (`/srv/adclub-staging`), database, media folder and `/etc` files;
- ports, for example 3100 and 8100, set in its env files and nginx upstreams;
- PM2 names.

The PM2 file takes these from `ADCLUB_NAME`, `ADCLUB_ROOT`, `ADCLUB_ENV_DIR`, `ADCLUB_API_PORT` and
`ADCLUB_WEB_PORT`; its header lists them. A separate small server is simpler, and this plan
assumes one.

## 4. Database and content transfer

1. Create the database and the three accounts: `DEPLOYMENT.md` section 2. Run `alembic upgrade head`, `seed_roles` and `create_app_user`.
2. Move the content: option A in `DEPLOYMENT.md` section 3.
   - On the development machine, run `python -m scripts.backup create --to <folder>`, then `verify`. The last test took 116 s and made 1.1 GB.
   - Copy the folder to the server, for example with `scp -r`.
   - Restore it: `BACKUP_AND_RECOVERY.md` section 3, steps 4 to 6. Then run `alembic upgrade head`; it reports nothing to do.
3. Under **Users & Roles**, deactivate the development and test accounts that came with the copy.

**Decision for the club:** after staging opens, edits should be made in one place only. The
recommendation is to stop editing in development from the day of the copy. Corrections made
during the acceptance test are then made on staging, and production is later restored from a
staging backup. That way nothing is typed twice.

## 5. Media storage and backups

- `MEDIA_ROOT=/srv/adclub/media`. It lives outside the release folders, is owned by `adclub`, and is the only folder the API service may write (`ReadWritePaths`).
- Install `deploy/backup/adclub-backup.service` and `.timer`. They take a daily backup at 02:00 and keep 14 days.
- After the first night, run `python -m scripts.backup verify <folder>` once. It restores into a scratch database and folder and compares.
- An off-server copy is optional for staging. For production it is required (`BACKUP_AND_RECOVERY.md`, "Off-server copies").

## 6. nginx, HTTPS, API routing and security

`deploy/nginx/adclubmadras-staging.conf` is the production file with four differences:

- one host name;
- a password on every page (HTTP basic auth), which nginx removes before it passes a request on;
- `X-Robots-Tag: noindex`;
- HSTS for 5 minutes only, without `includeSubDomains`.

The routing is the same as production:

- `/api/v1/` goes to the API, with uploads unbuffered and capped at 25 MB.
- Everything else goes to the website.
- `/api/revalidate` answers 404 from outside.
- The health checks are open to the server itself only.
- `X-Forwarded-For` is overwritten with the real address.

```text
sudo apt install apache2-utils           # for htpasswd
sudo htpasswd -c /etc/nginx/adclub-staging.htpasswd <staging user>
sudo cp deploy/nginx/adclubmadras-staging.conf /etc/nginx/sites-available/
sudo sed -i 's/<staging-domain>/staging.example.org/g' /etc/nginx/sites-available/adclubmadras-staging.conf   # the real name
```

The HTTPS block refers to certificate files that do not exist yet, so `nginx -t` fails until
the certificate is issued. Issue it first, with nginx stopped for a few seconds:

```text
sudo mkdir -p /var/www/letsencrypt
sudo certbot certonly --standalone -d <staging-domain> \
  --pre-hook "systemctl stop nginx" --post-hook "systemctl start nginx"
sudo ln -s /etc/nginx/sites-available/adclubmadras-staging.conf /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
# Renew through nginx from now on, without stopping it:
sudo certbot certonly --webroot -w /var/www/letsencrypt -d <staging-domain> --force-renewal
sudo certbot renew --dry-run
```

**Tested on 22 Dec 2026** on the development machine, with nginx 1.24 (the Ubuntu 24.04
version) and 1.27, in front of a production build and the API running with
`APP_ENV=production`. Docker supplied the nginx binaries there only, because nginx is not
installed on that machine; it is not part of any deployment. The results stand, and section
11 repeats each check natively on the VPS:

- **Ubuntu 24.04 fix:** `nginx -t` failed on 1.24 with `unknown directive "http2"`. Both files now put `http2` on the `listen` line. This passes on 1.24. On 1.25 and newer it gives a harmless "deprecated" warning.
- **Smoke test:** `scripts/smoke_test.py` passed every check through both files.
- **Forwarded address:** a login sent with a forged `X-Forwarded-For: 203.0.113.99` was logged with the address nginx saw, not the forged one and not 127.0.0.1.
- **Staging password:** the admin login, `/auth/me`, the dashboard and logout worked behind it. The session cookie was `Secure`.
- **Page refresh:** the hook answered 200 with the right secret and 401 with a wrong one.

## 7. Super Admin

The Super Admin comes over with the content copy, so do not create a new one with the same
email. On staging:

1. Deactivate the development accounts (section 4, step 3).
2. Run `.venv/bin/python -m scripts.create_super_admin` with `admin.env` loaded, for the person the club names. It asks for the password; it is never typed into a file or a chat.
3. That person logs in and adds the testers under **Users & Roles**, with the lowest role that fits: Editor, Publisher or Admin.

## 8. CMS and page refreshes

- `CMS_ENABLED=true` in `web.env`, before the build.
- `REVALIDATE_SECRET`: one new value in both `api.env` and `web.env`. Make it with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`.
- `FRONTEND_INTERNAL_URL=http://127.0.0.1:3000` in `api.env`. After each publish, the API calls the website directly, not through nginx.
- If the two secrets differ, the site keeps showing old content after a publish, and the API log shows the refresh call refused. Fix the value, then restart both services.

## 9. Smoke tests and rollback

**From your own machine**, once staging is up:

```text
cd adclub-madras-backend
SMOKE_PASSWORD='<staging password>' python -m scripts.smoke_test https://<staging-domain> --staging --user <staging user>
```

This takes under a minute. It checks the redirect to HTTPS, the staging password, noindex,
the security headers, every public page (and one event and one album taken from the
sitemap), the sitemap and robots addresses, the public API, media and resized images, the
build-file cache, that the health checks and the refresh hook are closed, and that a wrong
login is refused. It changes nothing. Exit 0 means every check passed.

**On the server:** the checks in `DEPLOYMENT.md` section 8:

- health "healthy";
- log in;
- publish a small change and see it on the site;
- upload one image;
- send a Contact message and find it under **Enquiries**;
- try a wrong password once and confirm the log shows the real address;
- confirm the backup timer is listed;
- run `pm2 status` and confirm both processes are `online`.

Then the club runs `handover/CLIENT-UAT-CHECKLIST.md`.

**Rollback:**

- **First deployment:** nothing depends on staging, so stop and fix:
  ```text
  sudo -u adclub -H pm2 stop adclub-web adclub-api
  sudo rm /etc/nginx/sites-enabled/adclubmadras-staging.conf && sudo systemctl reload nginx
  ```
  To start the data again, restore the same development backup (section 4).
- **Later staging releases:** `DEPLOYMENT.md` sections 9 and 10. Take a backup first, switch the `current` link back, and run `pm2 startOrReload … --update-env`.

## 10. What is needed before deployment

Send names and addresses only. Passwords and secrets are made on the server and stay
there; none is needed in chat or email.

**Server**

1. Its public IP address and provider. Its OS: Ubuntu 24.04 LTS is assumed.
2. Its size: at least 2 vCPU, 4 GB RAM and 40 GB disk.
3. SSH access for the deployment: a user with `sudo`, by key.
4. Whether MySQL runs on the same server (assumed) or is a managed database. If managed: its host, port and an admin account.
5. Ports 80 and 443 open to the internet, and 22 for SSH. Nothing else.
6. Whether production will later use this server or a separate one (section 3).

**Domain and HTTPS**

7. The staging host name, for example `staging.<club-domain>`, and who can add its DNS `A` record.
8. The production domain, and whether it is used with or without `www`. This is needed now, so that staging tests the same form.
9. An email address of the club for Let's Encrypt expiry notices.

**Code**

10. How the server gets the code: a read-only deploy key on both GitHub repositories (recommended), or a release archive.
11. Approval to commit the files listed in section 1 and to tag the release.

**People and content**

12. The staging Super Admin: full name and an email address the club controls.
13. The testers: names, emails and roles.
14. The staging password user name. The password itself is made on the server and given to testers directly.
15. Confirmation that the development content as of the copy date is what staging starts from, and that editing in development stops from then (section 4).

**Email (optional on staging)**

16. Either nothing (no alerts; staff check **Enquiries**), or a test inbox with SMTP host, port, user and sender address. The SMTP password goes only into `/etc/adclub/api.env`.

**Monitoring (optional)**

17. The IP address of a monitoring service, to allow it to reach the health checks.

The environment variables these answers fill:

| Variable | File | Comes from |
|---|---|---|
| `FRONTEND_ORIGIN`, `SITE_URL` | api.env, web.env | item 7 |
| `REVALIDATE_SECRET` | api.env, web.env | made on the server |
| `DB_HOST`, `DB_PORT`, `DB_NAME` | api.env, admin.env, backup.env | item 4 (defaults 127.0.0.1, 3306, adclub_madras) |
| `DB_USER`, `DB_PASSWORD` | each file its own account | made on the server |
| `MEDIA_ROOT` | api.env, admin.env, backup.env | fixed: `/srv/adclub/media` |
| `FRONTEND_INTERNAL_URL`, `BACKEND_API_URL` | api.env, web.env | fixed: 127.0.0.1:3000 and :8000 |
| `CMS_ENABLED`, `APP_ENV`, `DEBUG` | web.env, api.env | fixed: true, production, false |
| `SMTP_*`, `ENQUIRY_NOTIFY_EMAILS` | api.env | item 16, or empty |
| `SESSION_TTL_MINUTES` | api.env | default 480 (8 hours) unless the club asks otherwise |

## 11. Checks that need the VPS

These depend on the real server, and nothing on the development machine can stand in for
them. Run each one during the staging deployment and record the result in
`MODULE_1_STATUS.md`.

**Process management (PM2)**

1. `sudo -u adclub -H pm2 status` shows `adclub-api` and `adclub-web` as `online`, and their restart counts stay still for 5 minutes.
2. `sudo reboot`. Both processes come back by themselves through `pm2-adclub.service`.
3. `sudo ss -ltnp | grep -E ':(3000|8000|3306)'` shows only `127.0.0.1` addresses, and `sudo ss -ltnp` shows nginx alone on 80 and 443.
4. `ls -ld /srv/adclub/.pm2` shows mode `drwx------`.
5. `pm2 install pm2-logrotate` works. It needs internet access to npm.
6. After an env file change, `pm2 startOrReload … --update-env` picks up the new value.
7. After switching the `current` link, `pm2 startOrReload` starts the new release. `readlink /proc/$(pgrep -u adclub -f 'next start' | head -1)/cwd` shows the new release folder.

**nginx and HTTPS**

8. `sudo nginx -t` passes. On nginx 1.25 and newer, the only warning allowed is the "listen ... http2 is deprecated" one.
9. `certbot certonly --standalone` issues the certificate. Moving renewal to the webroot works, and `certbot renew --dry-run` passes.
10. `scripts/smoke_test.py` passes from a machine outside the server (staging: with `--staging`).
11. A wrong login from outside is logged with your own public address, not `127.0.0.1` and not the server's address.

**Application**

12. `curl http://127.0.0.1:8000/api/v1/health/database` returns "healthy" while the API uses the `adclub_app` account.
13. Admin login sets a `Secure; HttpOnly; SameSite=Lax` cookie. A login sent from a foreign `Origin` is refused with 403.
14. The browser console shows no Content-Security-Policy violation on the homepage, Contact, Careers, PGDA and the admin dashboard.
15. Publishing a small change appears on the public page within seconds, without a rebuild. This proves `REVALIDATE_SECRET` matches and `FRONTEND_INTERNAL_URL` is right.
16. An image upload lands in `/srv/adclub/media`, owned by `adclub`, and is shown on the site. The upload limit of 20 MB holds through nginx: a 19 MB image passes; a 30 MB one is refused.
17. Adding a user under **Users & Roles** works under `adclub_app`. This is the lock that needed `LOCK TABLES` (D4).

**Backups**

18. `sudo systemctl start adclub-backup.service` writes a backup folder. `python -m scripts.backup verify <folder>` passes on the server.
19. `systemctl list-timers adclub-backup.timer` shows the next run at 02:00.

**Email (once SMTP details are given)**

20. A message from each form (Contact, PGDA, Careers) reaches its recipient list, through the real mail server, with the details, and Reply-To is the sender. It does not land in spam: check SPF/DKIM for the `SMTP_FROM` domain with the mail provider.
21. With a wrong `SMTP_PASSWORD`, a test enquiry is still saved, shows "Email alert: Not sent" with the server's reason, and is sent by `adclub-notify-retry` once the password is corrected, exactly once.

**Tested on the development machine on 22 Dec 2026, without nginx:** PM2 6 ran both
processes from `deploy/pm2/ecosystem.config.js`, against the test database and media.

- Both came up `online` on 127.0.0.1:8000 and 127.0.0.1:3000 only. After `startOrReload --update-env`, both were `online` again.
- The env reader kept `ENQUIRY_NOTIFY_EMAILS=a@example.com, b@example.com` whole. It refused a file that still held `SMTP_FROM=<website@club-domain>`.
- The API ran in production mode: `/docs` answered 404.
- Login with a foreign `Origin` was refused with 403. With the site's `Origin` it returned 200, with a `Secure; HttpOnly; SameSite=Lax` cookie.
- A login sent from 127.0.0.1 with `X-Forwarded-For: 203.0.113.5` was logged as `ip=203.0.113.5`. This shows the proxy is trusted, as it will be behind nginx.
- The homepage carried the CSP. A media file was served from `MEDIA_ROOT` as `image/png`.
- The website's refresh hook answered 200 with the right secret and 401 with a wrong one. The API's own refresh call, with the settings PM2 loaded, was confirmed by the website.
- **Windows-only test adjustment:** the test ran from a scratch copy of the file in which `python` read `python.exe`. Windows cannot run a program named without its extension; Ubuntu runs the file unchanged.
