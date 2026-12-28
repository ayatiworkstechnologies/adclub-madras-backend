# Meta Ads integration: audit and plan

Status: **approved 23 Dec 2026 and implemented the same day, without Instant Forms, Meta Pixel or the Conversions API** (each needs separate approval). Not deployed. MODULE_1_STATUS.md §26 has what was built and checked.
Date: 23 Dec 2026. The Meta API version and permissions were checked against Meta's documentation the same day.

**As built, where it differs from the plan below**
- (24 Dec, at the owner's request) The details can be entered by an Admin in Integration Settings › Meta details instead of the server's settings file. They are checked with Meta before saving; the token and app secret are stored encrypted with `CREDENTIALS_KEY` and never returned (MODULE_1_STATUS.md §30). The settings file still wins when set. `ads_read` only: a token with `ads_management` is refused.
- Website leads carry Meta's IDs in their own parameters (`meta_campaign_id`, `meta_adset_id`, `meta_ad_id`, digits only). The UTM values stay as they were, so `utm_campaign` can keep the campaign's name. The link template is in §5 and in Integration Settings.
- A run fetches 30 days at a time, newest first, and halves a period when Meta asks for less. Meta's asynchronous report jobs were not needed for one ad account.
- Daily reach for "all campaigns" comes from account-level rows, because campaigns' reach overlaps. Weekly and monthly reach are not shown; period reach is asked of Meta for the exact period and stored.
- Sync Now fetches the last 7 days. It is refused for 5 minutes after the last one, and while a sync runs.

## 1. What exists today (audit)

| Area | Today | Reuse for Meta |
|---|---|---|
| UTM capture | `CampaignCapture.tsx` keeps `utm_source/medium/campaign/content/term` for 30 days and sends them with the PGDA form. Stored on `enquiries` (100 characters each). | It joins website leads to Meta campaigns, through the ads' URL parameters (§5). |
| PGDA Leads | `/admin/pgda/leads` reads `enquiries` where source is `pgda`. Lead status, assignee, follow-up, notes, CSV/xlsx export. | Unchanged. Meta figures never write to `enquiries`. |
| PGDA Reports | `/admin/pgda/reports`: leads, enrolled, conversion, by status, source and campaign, and trends. Computed live from MySQL, in India days. | Its enrolment figures feed the "website leads vs Meta leads" report. |
| Charts and tables | `ReportCharts.tsx` (bars, `green-bright` #279a72, table view, keyboard tooltips), DataTable, FilterBar with date slot, Pager, Panel, `spreadsheet.py` (CSV + xlsx, no extra dependency). | All reused. |
| Scheduling | PM2 `adclub-notify-retry` runs a script every 15 minutes with `cron_restart` and exits. | Same pattern for `adclub-meta-sync`. |
| Secrets | Held in `/etc/adclub/api.env`, readable only by the `adclub` user. `pydantic-settings` uses `SecretStr`. Secrets scan is part of the checks. | The Meta token is kept the same way as the SMTP password. |
| Permissions | `enquiries.view` (Super Admin, Admin, Publisher), `enquiries.manage` and `settings.manage` (Super Admin, Admin). | No new roles (§7). |
| Outbound HTTP | None at runtime. `httpx` is a development dependency only. | A small client on Python's standard library, so no new dependency. |
| Meta Pixel | **Not on the website.** | Matters for the "Meta-reported leads" figure (§5). |
| Reference | `admin.ayatiworks.com/meta-ads` is a JavaScript app behind a sign-in, so its layout could not be read. | Screenshots are needed to match it (§10). |

**No Meta code, tables or settings exist yet.**

## 2. Meta API facts this plan relies on

- **Version:** Graph and Marketing API **v27.0**, released 4 Nov 2026, is current. v25.0 is supported until 23 Feb 2027. The version is pinned in configuration (`META_API_VERSION=v27.0`), so it can be upgraded without a code change.
- **Endpoints, all read-only:**
  - `GET /act_{id}`: name, currency, timezone and account status.
  - `GET /act_{id}/campaigns`, `/adsets` and `/ads`: IDs, names, objective, status, effective status, budgets and dates.
  - `GET /act_{id}/insights`:
    - `level=campaign|adset|ad`;
    - `time_increment=1` for daily rows;
    - `breakdowns=publisher_platform` for Facebook and Instagram;
    - fields: `spend, impressions, reach, clicks, inline_link_clicks, ctr, cpc, actions, cost_per_action_type`.
  - Large backfills use asynchronous insights jobs (`POST …/insights`, then poll `report_run_id`).
  - Instant Forms, only if used: `GET /{page_id}/leadgen_forms`, then `GET /{form_id}/leads`. Meta keeps leads for 90 days only.
- **Rate limits:**
  - Business Use Case limits apply per ad account.
  - The headers `x-business-use-case-usage`, `x-ad-account-usage` and `x-fb-ads-insights-throttle` report usage. The client slows down above 75% and stops above 95%.
  - Throttling errors are codes 4, 17, 32, 613, 80000–80014, 1504022 and 1504039. The client retries them with exponential backoff and jitter, up to 5 attempts.
  - A Development-tier app has a small insights quota (about 600 points plus 400 per active ad, per hour). That is enough for one club account synced a few times a day.
- **Tokens:** error 190 means the token is invalid or expired; subcodes 460 and 463 mean the password changed or the token expired. The sync then stops, the connection shows **Needs reconnecting**, and stored data stays as it is.
- **Pagination:** cursor-based. The client follows `paging.next` until it ends, and caps the number of pages per run.

## 3. Credentials and permissions the club must provide

These must come from whoever controls the club's Meta Business portfolio. **None will be invented, and none will go into Git, the browser, logs or exports.**

| # | Item | How the club gets it | Kept in |
|---|---|---|---|
| 1 | Business portfolio ID, with someone who has admin access | business.facebook.com > Settings | not secret, in `api.env` |
| 2 | Ad account ID (`act_…`) that runs the PGDA ads | Ads Manager, account menu | `META_AD_ACCOUNT_ID` |
| 3 | A Meta app (type **Business**) owned by the club's portfolio, with the **Marketing API** product | developers.facebook.com > My Apps | `META_APP_ID` |
| 4 | App secret, with **Require app secret** turned on so every call sends `appsecret_proof` | App > Settings > Basic | `META_APP_SECRET` (secret) |
| 5 | A **system user** (Employee role) in the portfolio, given the ad account with **View performance** only, and given the app | Settings > Users > System users | not stored |
| 6 | That system user's token, scope **`ads_read`** (plus `business_management` only if listing accounts is wanted) | System user > Generate token | `META_ACCESS_TOKEN` (secret) |
| 7 | *Instant Forms only:* the Facebook Page ID; the Page assigned to the system user; scopes `leads_retrieval`, `pages_show_list`, `pages_read_engagement`, `pages_manage_ads`; the CRM access in the Page's Lead Access Manager | Page settings > Lead access | `META_PAGE_ID` |

Notes:
- **App review:** reading the club's *own* ad account with `ads_read` at Standard access needs **no App Review**. Advanced access, and the higher-limit **Ads Management Standard Access**, are needed only if limits become a problem.
- **Token lifetime:**
  - Prefer a non-expiring system-user token.
  - If the club picks an expiring one, the Integration Settings screen shows its expiry (read with `debug_token`) and warns 14 days before.
  - Rotating it means editing `api.env` and running `pm2 reload`.
- **Least privilege:** no `ads_management` and no write scopes. The app cannot create, pause or change ads, even by mistake.

## 4. Storage (MySQL, one Alembic migration)

| Table | Purpose |
|---|---|
| `meta_account` | One row: ad account ID, name, **currency**, **timezone**, status, and last checked. |
| `meta_campaigns`, `meta_adsets`, `meta_ads` | Meta IDs (as strings), name, objective, status, effective status, budgets, start and stop dates, parent ID, `updated_time`, synced at. Upserted. Never deleted, so a campaign removed in Meta still has its history. |
| `meta_insights_daily` | Unique on (`level`, `object_id`, `day`, `platform`). `day` is in the **ad account's timezone**. `platform` is `all`, `facebook`, `instagram`, `audience_network` or `messenger`. Money is `DECIMAL(14,2)` in account currency. Counts are `BIGINT`. **Every metric column is nullable**: a value Meta did not return is stored as NULL and shown as "—", never as 0. `actions` is kept as JSON, so other result types can be reported later without a resync. |
| `meta_reach_cache` | Reach is **not additive**: daily reach cannot be summed into a period total. Period reach is asked from Meta for the exact range and campaign selection, then cached with a fetched-at time. During an outage, the cached value is shown with its date. |
| `meta_sync_runs` | Started, finished, kind (scheduled, manual or backfill), range, status (running, succeeded, partial or failed), rows written, error code, and a **message with secrets removed**. It is the source of "last successful sync". |
| `meta_campaign_links` | An optional manual mapping, from a website `utm_campaign` value to a Meta campaign ID, for links made before the convention in §5. |
| `meta_leads` *(phase 2, only if Instant Forms are used)* | `leadgen_id` (**unique**, which prevents duplicates), form, ad, campaign, created time, and the answers. Personal data, so it needs `enquiries.manage` (§6). |

**Safe syncing**
- Each window is written in **one transaction per object and day range**: a failed run leaves the previous good rows untouched.
- A MySQL `GET_LOCK('meta_sync')` stops a scheduled run and **Sync Now** from overlapping.

## 5. Linking website leads to Meta campaigns

- **URL parameters on each Meta ad** (set once by whoever runs the ads; as built):
  `utm_source={{site_source_name}}&utm_medium=paid_social&utm_campaign={{campaign.name}}&utm_content={{ad.name}}&meta_campaign_id={{campaign.id}}&meta_adset_id={{adset.id}}&meta_ad_id={{ad.id}}`
  - Meta fills these in itself. `site_source_name` gives `fb`, `ig`, `an` or `msg`.
  - The existing capture already stores all five, so **no website change is needed**.
- **Matching**, in order:
  1. `utm_campaign` equals a Meta campaign ID;
  2. a row in `meta_campaign_links`;
  3. `utm_campaign` equals a campaign name, ignoring case.
  - Anything else stays in the existing PGDA source and campaign groups.
- **The two sources are kept apart:**
  - **Website leads** are PGDA enquiries matched as above. Their status and enrolments come from the existing Leads data.
  - **Meta-reported leads** are what Meta counts in `actions`: `lead` and `onsite_conversion.lead_grouped` for Instant Forms, and `offsite_conversion.fb_pixel_lead` for a Pixel.
  - The two are labelled separately and never added together.
  - Because the website has **no Meta Pixel**, website-form ads will show Meta-reported leads as "—". That is correct, not zero.
  - Adding a Pixel would change the public site and needs consent wording, so it is **out of scope** unless approved.
- **Enrolment conversion** = enrolled website leads ÷ website leads, from the existing data.
- **Cost per website lead** = Meta spend ÷ matched website leads. It is shown only when both exist.
- **Instant Form sync (phase 2)**, only if the club confirms it uses Instant Forms:
  - Leads are pulled every sync and de-duplicated on `leadgen_id`.
  - They are shown in their own "Meta form leads" list. They are **not** written into `enquiries`, so no staff email is sent and the SMTP flow is untouched.
  - If the club later wants them in PGDA Leads, that is a separate, approved step.

## 6. Backend modules and API

- `app/modules/meta_ads/`:
  - `client.py`: urllib, `appsecret_proof`, pagination, throttle headers, backoff, and error classification. **The token never appears in a log, an exception or `meta_sync_runs`.** Messages are cleaned with a filter that removes `access_token=` and `appsecret_proof=`.
  - `sync.py`, `model.py`, `schemas.py`, `reports.py` and `router.py`.
- Config, all optional: `META_API_VERSION`, `META_APP_ID`, `META_APP_SECRET` (SecretStr), `META_ACCESS_TOKEN` (SecretStr), `META_AD_ACCOUNT_ID`, `META_PAGE_ID`, `META_SYNC_DAYS=28`. When they are empty, the feature shows **Not connected** and the rest of the site is unaffected.
- **Script:** `python -m scripts.meta_sync`.
  - With no options, it re-reads the **last 28 days**, because Meta keeps updating attributed results for up to 28 days.
  - `--since YYYY-MM-DD` backfills in 30-day chunks through asynchronous jobs. Meta keeps insights for about 37 months.
  - `--check` tests the connection only.
- **PM2:** `adclub-meta-sync`, with `cron_restart: '15 */3 * * *'` (every 3 hours), `autorestart: false`, and the same `api.env`. Documented in DEPLOYMENT.md.
- **Endpoints** under `/api/v1/admin/meta/`. All are GET except Sync Now.
  - `status`: connection, account, currency, timezone, token expiry, last success, last error and running state.
  - `dashboard?from&to&campaign`: totals, daily trend and the platform split.
  - `campaigns`, `campaigns/{id}`: details with ad sets and ads.
  - `reports`, `reports/export?format=csv|xlsx`.
  - `POST sync`: Sync Now. It starts a background run for the last 7 days and returns 202. It refuses when a run is under way, and allows at most one manual run every 10 minutes.
  - `POST campaign-links`, `DELETE campaign-links/{id}`.
- **Audit log:**
  - `meta.sync_requested`;
  - `meta.campaign_link_changed`;
  - `meta.report_exported`.

## 7. Permissions (existing codes, no new roles)

| Screen or action | Permission | Who |
|---|---|---|
| Meta Ads Dashboard, Campaigns, Campaign Reports and their export | `enquiries.view` | Super Admin, Admin, Publisher |
| Integration Settings (status, Sync Now, campaign links) | `settings.manage` | Super Admin, Admin |
| Meta form leads (personal data) and their export | `enquiries.manage` | Super Admin, Admin |

Editors see none of it. **No screen accepts or shows a token**: the settings screen shows only "Token set", the account, the scopes and the expiry.

## 8. Admin UI: a new sidebar group, "Digital Marketing"

The UI reuses PageHeader, Panel, FilterBar (date presets, chosen dates and a campaign filter), DataTable, Pager, ReportCharts (`green-bright` bars, table views, keyboard tooltips) and toasts. It uses no new colours, and it is checked at 1440 px and 375 px.

1. **Meta Ads Dashboard**
   - Figures: spend, reach, impressions, link clicks, CTR, CPC, Meta-reported leads and cost per lead. Each figure is "—" when missing.
   - A daily trend chart, with one measure at a time (spend, clicks or leads), so there is never a second axis.
   - Facebook vs Instagram bars.
   - A "Data as of …" line, and a banner when the last sync failed.
2. **Campaigns**
   - A table with ID, name, objective, status, spend, impressions, clicks and results.
   - A detail view with ad sets, then ads, each with the same figures.
   - It is read-only, and links out to Ads Manager.
3. **Campaign Reports**
   - Campaign-wise and date-wise tables.
   - The Facebook vs Instagram split.
   - **Website leads vs Meta-reported leads**, side by side.
   - Cost per lead, and enrolment conversion.
   - CSV and Excel export, built with `spreadsheet.py` with formula escaping.
4. **Integration Settings**
   - Connection status, account, currency and timezone, token expiry, and last sync (time and result).
   - Sync Now.
   - The run history (last 20).
   - The UTM-to-campaign links.
   - The ad URL-parameter template, to copy.

All money is shown in the **account currency**. All dates follow the **account timezone**, which is stated on screen. If that timezone is not Asia/Kolkata, the website-vs-Meta report says so, because PGDA leads are counted in India days.

## 9. Testing and verification

- **Backend tests on isolated fixtures**, with no network.
  - The fixtures are JSON in the shape of Meta's responses, kept in `tests/fixtures/meta/`, and used only by tests against the test database. **Nothing of this goes into the development or production data, or the UI.**
  - They cover:
    - pagination;
    - throttling and backoff;
    - expired tokens (190/463);
    - partial failure keeping the old rows;
    - NULL vs 0;
    - currency and timezone;
    - de-duplication of Instant Form leads;
    - UTM matching;
    - token redaction in logs, run records and exports;
    - permissions in the matrix;
    - the migration up, down and up again.
- **Frontend:** tsc, eslint and the build. The admin e2e specs check the sidebar for each role and the not-connected state, against an isolated API whose Meta client points at a local fixture server.
- **Live verification, once credentials exist:**
  1. `meta_sync --check`;
  2. a 30-day sync;
  3. compare spend, impressions, reach, link clicks and leads for 3 campaigns and 2 date ranges with **Ads Manager**, using the same attribution setting (the account's unified setting). Small differences in reach and leads can come from attribution delays, and will be recorded.
- **Full regression:** the backend suite, the admin and public Playwright runs, the production build, and the secrets scan.

## 10. Open questions and risks

1. **Credentials (§3) are the critical path.** Without them, everything except live verification can be built and tested.
2. **Timeline:** delivery is 28 Dec 2026. A realistic estimate:
   - backend and sync: ~2 days;
   - admin UI: ~2 days;
   - tests and verification: ~1 day.
   - Instant Form sync adds ~1 day, and verification against Ads Manager cannot happen without access.
3. **Instant Forms:** does the club run Meta lead-form ads, or only ads that send people to the website?
4. **Meta Pixel:** out of scope unless approved. Without it, website-form ads show no Meta-reported leads.
5. **The reference dashboard** at admin.ayatiworks.com needs a sign-in. Screenshots would let the layout match it.
6. **Ad URL parameters** (§5) must be added to the live ads by whoever manages them. Earlier clicks can be linked by hand in Integration Settings.

## Sources

- [Marketing API changelog (latest v27.0)](https://developers.facebook.com/documentation/ads-commerce/marketing-api/marketing-api-changelog)
- [Marketing API v27.0 changes](https://tofuads.com/resources/meta-marketing-api-v27-lead-forms-lookalikes)
- [Marketing API rate limiting](https://developers.facebook.com/docs/marketing-api/overview/rate-limiting)
- [Insights limits and best practices](https://developers.facebook.com/docs/marketing-api/insights/best-practices)
- [Insights error codes](https://developers.facebook.com/documentation/ads-commerce/marketing-api/insights/error-codes)
- [Marketing API authorization](https://developers.facebook.com/docs/marketing-api/get-started/authorization)
