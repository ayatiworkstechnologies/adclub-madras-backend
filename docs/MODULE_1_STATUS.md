# Module 1 Status

Audited 16 Dec 2026. Updated 17 Dec 2026 after Phase 11 (Careers, News and Enquiries). Target 28 Dec 2026.

**Summary:** Authentication, roles, the admin shell, the media library and the publishing core work end to end. The public UI is mostly complete. The homepage, About Us, the events calendar with its 103 events, the gallery with its 50 albums and 1,834 photographs, the membership page, careers with its job listings, the 58 press articles, the Headline newsletters, PGDA and the three programme pages are in the CMS, and Contact and PGDA enquiries reach one admin inbox. They show CMS content once `CMS_ENABLED=true`, which is **not yet set** in the development environment.

**Confirmed scope**
- Current release: Module 1 only (public website, admin CMS, media, publishing, public enquiries, admin-managed job listings), due 28 Dec 2026.
- Not in this release: MADDYS (route, navigation and admin menu item removed; assets and data kept for later), Member Login and the Member Portal (not developed until Module 1 is complete), and Module 2 (member accounts, registration, approvals, renewals, payments, event registration).
- Secure admin authentication stays as it is.
- Media is stored on persistent server disk behind an interface that can later use S3.
- Editors save drafts; authorised publishers publish directly. There is no separate review step.

## 1. Current implementation status

### Backend (`adclub-madras-backend`)

| Area | Status | Evidence |
|---|---|---|
| FastAPI app, CORS, settings | Done | `app/main.py`, `app/core/config.py` |
| Routes | Partial | Health, `/auth/*`, `/admin/roles`, `/admin/dashboard/summary`, `/admin/media/*`, `/admin/content/*`, `/admin/enquiries`, public `/media/*`, `/content/{slug}`, `POST /enquiries/pgda` and `POST /enquiries/contact` |
| MySQL connection | Done | MySQL 8.0.46, connects successfully |
| Alembic | Done | At head `b7e1c4a2d9f0` (contact enquiries: `company`, `message`, index on source and date); `alembic check` finds no drift |
| User, role, permission models | Done | 4 admin roles and 14 permissions seeded |
| Password hashing | Done | Argon2, `app/core/security.py` |
| Login, sessions, permission checks | Done | `app/modules/auth/` |
| CSRF protection | Done | Origin check, `app/core/csrf.py` |
| Login throttling | Done | Per email and per IP, stored in MySQL |
| Role seed, super admin command | Done | `scripts/seed_roles.py`, `scripts/create_super_admin.py` |
| CMS core and publishing | Done | `app/modules/content/`: page registry, drafts, publishing, history, SEO, and collections of records, by hand or in date order. Saved content that no longer fits tightened rules is kept whole and shown with its problems; it cannot be saved until fixed |
| Homepage CMS | Done | `content/homepage.py` (9 sections and SEO), `scripts/import_homepage.py`, website refresh in `content/site.py` |
| About Us CMS | Done | `content/about.py`: 6 sections, SEO, and collections for milestones, presidents and committee years; `scripts/import_about.py` |
| Events CMS | Done | `content/events.py`: introduction, pillars, list, SEO, and the `events` collection in date order with posters, fees, notes and SEO for each event; upcoming, on now and past in Chennai time; `scripts/import_events.py` |
| Gallery CMS | Done | `content/gallery.py`: grid heading and SEO, and the `albums` collection in date order with cover, ordered photographs (up to 500), optional event, homepage choice and SEO; `scripts/import_gallery.py` (audit, dry run, checksum reuse, `--albums`, `--max-photos`, JSONL log) |
| Membership CMS | Done | `content/membership.py`: banner (copy and artwork), introduction, the four benefits with their icons, the fees of each membership (yellow word, fee, GST, optional eligibility), button, SEO; `scripts/import_membership.py`. Information only: no registration, approval, renewal or payment |
| Careers CMS | Done | `content/careers.py`: introduction, job board copy, SEO, and the `listings` collection, newest first (role, company, location, type, date, description, application email, website, optional logo). The public Post a Job form is switched off |
| Press and Headline CMS | Done | `content/news.py`: Press list copy, SEO and the `articles` collection (publisher, link, date, year; each link once); Headline copy, SEO and the `issues` collection with optional PDF. `scripts/import_news.py` imports careers, press and headline |
| PGDA CMS | Done | `content/pgda.py`: 10 sections, SEO, and collections for highlights, modules and mentors; `scripts/import_pgda.py` |
| Programme pages CMS | Partial | `content/programmes.py`: AdTalks, SPARKS, Workshops have a title and text only. There are no designs yet |
| Enquiries | Done | `app/modules/enquiries/`: PGDA and Contact forms. Validation, honeypot and timing check, per-IP and per-person limits (across both forms), duplicates stored once, IP addresses erased after an hour; admin list filtered by form, status, notes, delete. Optional email alert to staff without personal details (`notify.py`), off until SMTP is set |
| Media library | Done | `app/modules/media/`: upload, checks, optimised copies, thumbnails, usage protection |
| Tests | Partial | 373 auth, permission, dashboard, media, content, homepage, About, events, gallery, membership, careers, press, headline, PGDA, enquiry and contact tests |
| Audit log | Partial | `audit_logs` table and `record()` exist; media and content activity is recorded. No viewer yet |

### Frontend (`adclub-madras-frontend`)

| Area | Status | Evidence |
|---|---|---|
| TypeScript, ESLint | Passing | 0 errors, 6 lint warnings. Production build passes |
| Home | Done | Reads the CMS when it is on; `src/services/homepage.service.ts`, `src/lib/cms/`. The tickets show published events that are on now or still to come; none are, so it shows its empty message |
| Gallery and album pages | Done | Read the CMS when it is on; `src/services/gallery.service.ts`, `src/lib/cms/gallery.ts`. Grids and strips load thumbnails; only one page of photos loads at a time |
| Events and event pages | Done | Read the CMS when it is on; `src/services/events.service.ts`, `src/lib/cms/events.ts`, `src/lib/events/timing.ts` |
| Membership | Done | Reads the CMS when it is on; `src/services/membership.service.ts`, `src/lib/cms/membership.ts`. Identical to the design with the imported content |
| About | Done | Reads the CMS when it is on; `src/services/about.service.ts`, `src/lib/cms/about.ts` |
| Careers, Press, Headline | Done | Read the CMS when it is on; `src/services/{careers,press,headline}.service.ts`, `src/lib/cms/careers.ts`, `src/lib/cms/news.ts`. Identical to the design with the imported content. Post a Job form hidden, code kept (`PostJobForm`) |
| Contact, Legal ×3 | UI done | Pages import `src/data/*` directly. The contact form posts to the backend |
| PGDA 2026–2027 | Done | Reads the CMS when it is on; `src/services/pgda.service.ts`, `src/lib/cms/pgda.ts`. The enquiry form posts to the backend |
| `/programmes`, `/events/register` | **Placeholder** | Render `PagePlaceholder`. `/maddys` is removed and redirects to `/events` |
| `/programmes/{adtalks,sparks,workshops}` | Partial | Placeholder until the CMS is on; then the published title and text in a plain layout |
| Post a Job form | Hidden | Nothing receives its submissions; listings are entered in the CMS |
| Enquiries inbox | Done | `/admin/enquiries`: search, form and status filters, details (company and message for Contact), status and note, delete |
| Login, logout, route protection | Done | Sessions verified by the backend in `proxy.ts` and in each page |
| Admin shell and dashboard | Done | Sidebar, mobile drawer, breadcrumbs, profile, summary; `src/components/admin/` |
| Media Library and MediaPicker | Done | `/admin/media`, `src/components/admin/media/` |
| Pages editor | Done | `/admin/pages`, lists of records at `/admin/pages/{page}/{collection}`, preview at `/cms-preview/{slug}`; `src/components/admin/content/` |
| Other admin sections | Pending | 9 sections listed and marked Soon; none built |
| Member area | Partial | Layout and an empty dashboard; later module |
| Frontend tests | Pending | No test script or runner |

### Content to migrate

| Content | Records | Notes |
|---|---|---|
| Events | 103 | Imported with 102 posters. 2017-05-03 to 2026-01-23; none upcoming. See the import notes below |
| Gallery | 50 albums, 1,834 photos | Imported and published. 1,868 files stored once (53 identical copies reused, 42 repeats inside albums left out), about 980 MB with web copies and thumbnails. 5 albums have no cover, 5 no photos; 4 addresses with “(1)” became “-1” |
| Press | 58 | Imported. 13 articles of 2026 have no date; “27th October, 2025” style dates now show as “Oct 27, 2025” |
| Newsletters | 2 | Imported; Maddy’s 2025 has no PDF (404 on the live site) |
| Past presidents | 45 | Imported, with photos |
| Historical milestones | 7 | Imported |
| Executive committee | 18 terms | Imported; five groups per term |
| Jobs | 0 | None on the live site; entered by staff |

### Editable sections by page

| Page | Sections |
|---|---|
| Home | hero, heartbeat, advertisingDna, maddys, education, industryGrowth, membership, upcomingEvents, gallery |
| About | legacy, journey, past-presidents, executive-committee, facilities, legendary-journey. The banner stays in code |
| Events (done) | intro, pillars, list, and each event. The banner and detail-page artwork stay in code |
| Gallery | grid heading, text and empty message; albums (banner and detail-page labels stay in code) |
| Careers | intro, job board copy, listings, SEO. The banner stays in code |
| Press / Headline | list copy, articles / issues, SEO. Banners stay in code; year filters follow the records |
| Contact | banner, form labels, office details (still in code) |
| Membership | banner (copy and artwork), intro, benefits (copy and icons), fees with eligibility, SEO |
| Legal ×3 | banner, title, sections, effective date |
| PGDA (done) | hero, stats, about, industry, batch, execution, curriculum, faculty, audience, admissions. Navigation follows the sections |
| Global | header, footer, contact details, social links (footer is hardcoded in `lib/constants/nav.ts`) |

Keep artwork geometry, animation settings and decorative assets in code. Editors should change copy, links, photos and records only.

## 2. Required database tables

**Existing, keep:** `users`, `roles`, `permissions`, `user_roles`, `role_permissions`, `user_sessions`, `login_attempts`, `media_assets`, `audit_logs`, `content_sections`, `content_revisions`, `content_media`, `enquiries` (`source` pgda or contact).

`content_sections` holds one row per page section, and one per record of a collection (key `collection~id`), with pointers to its draft and published revision. Revisions never change. `content_media` links the files that the draft or published content uses. Pages and sections themselves are defined in code, so there is no `pages` table.

Presidents, committee years with their members, milestones, events, gallery albums, job listings, press articles and newsletter issues are collections in `content_sections`, so they need no tables. Event registration (Module 2) can refer to an event's `content_sections.id`.

Section JSON should match the shapes in `src/types/*`. Site-wide content (header, footer, contact details) can be a registered page, so it needs no table.

## 3. Required API endpoints

All under `/api/v1`. Paths marked † are already called by the frontend.

**Auth**
- Done: `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`
- Pending: `POST /auth/change-password`

**Public (published content only)**
- `GET /media/{public_id}/{web|thumb}` (done): public assets only, never an image's original
- `GET /content/{slug}` (done): published sections, their records, and SEO only. Records are left out while the section that shows them is unpublished. An unpublished section is left out. A published one that no longer fits its model gives 503, so the website keeps its last good copy
- Events (done) are part of `GET /content/events`; the website works out upcoming, on now and past
- Gallery albums (done) are part of `GET /content/gallery`; each picture has `url` and `thumb`
- Job listings, press articles and newsletter issues (done) are part of `GET /content/careers`, `/content/press` and `/content/headline`
- `POST /enquiries/pgda` and `POST /enquiries/contact` (done): 201, or 422 or 429
- `POST /careers/jobs` † (multipart): not built; the form that calls it is hidden

**Admin (`/admin/...`, permission-checked)**
- Content (done), under `/content/pages`: list; `/{slug}`, `/{slug}/preview`, `POST /{slug}/publish`, `POST /{slug}/refresh`; `GET` and `PUT /{slug}/sections/{key}`, then `/publish`, `/unpublish`, `/revisions`, `/revisions/{n}`, `/revisions/{n}/restore`
- Collections (done), under `/content/pages/{slug}`: `GET /collections/{name}`, `POST /collections/{name}/records`, `PUT /collections/{name}/order`, `POST /collections/{name}/order/publish`, `DELETE /sections/{key}`. A record uses the section endpoints with its key
- Events (done) use the collection endpoints. The list gives `orderable: false`, `filters` and each record's `facts` (`when`, `pillar`, `date`); reordering answers 409
- Gallery (done) uses the collection endpoints; album photos are a field of the record
- Workflow for each record type: `POST .../publish`, `/unpublish`
- Media (done): `GET` and `POST /media`, `GET /media/limits`, `GET`, `PATCH` and `DELETE /media/{id}`, `PUT /media/{id}/visibility`, `GET /media/{id}/files/{original|web|thumb}`
- Enquiries (done): `GET /enquiries` (`search`, `status`, `source`), `PATCH` and `DELETE /enquiries/{id}`
- Users: list, create, update, deactivate, reset password, assign roles
- `GET /dashboard/summary` (done): sections the role may not see are null
- `GET /roles` (done), `GET /audit-logs`

**Frontend route handler**
- `POST /api/revalidate` (done): protected by `REVALIDATE_SECRET` and called by the backend on publish and unpublish. It loads the new version first, and keeps the old one if that fails

## 4. CMS module dependencies

```text
Config and package fixes
  └─ Auth + sessions + RBAC seed
       ├─ Admin shell + users
       ├─ Audit log
       └─ Media library
            └─ Publishing workflow + revalidation
                 ├─ Page sections + site settings
                 ├─ Events ─────────┐
                 ├─ Gallery ────────┴─ Homepage (featured events, photos)
                 ├─ Presidents + committee ─ About
                 └─ Careers, press, newsletters (done)
Contact enquiries (done): public POST is independent; admin inbox needs auth
```

## 5. Recommended implementation order

1. ~~Fix the foundation~~ Done.
2. ~~Auth~~ Done.
3. ~~Admin shell and component library~~ Done.
4. ~~Media library~~ Done.
5. ~~Publishing core~~ Done, with website refresh.
6. ~~Events, Gallery~~ done.
7. **Page sections and settings:** ~~Home, About, PGDA, Membership~~ done; header and footer next; then the remaining pages.
8. ~~Press, newsletters, careers, presidents, committee~~ done.
9. ~~Contact and PGDA enquiries~~ done. Public job submissions are out of this release.
10. **Hardening:** permission tests, rate limits, backups, production build, responsive regression check.

**Cut line for 28 Dec:** Steps 1–7 and the contact form are the core. If time runs short, defer newsletters and job moderation. Their pages keep working from local data.

**Conventions**
- Mount every admin endpoint on `app/modules/admin/router.py`. It requires `admin.access`; add `Depends(require_permission(...))` for the specific permission. A test walks all admin routes and fails if one is open.
- Call `requireAdmin()` in every admin page, not only the layout.
- `src/lib/admin/modules.ts` drives the sidebar, breadcrumbs and dashboard. When a section's page exists, add its route and set `available: true` there. Until then it shows as Soon and is never a link.
- Build sections from `src/components/admin/ui/`. See every component at `/admin/ui-reference` (development only).
- Read admin endpoints in server components with `adminGet()`. It returns failures as values, so one panel can fail alone.
- Only floating elements (menus, dialogs, notifications) use the hard shadow. Italic capitals are for page titles only.
- Media: store `media_assets.id` with a plain foreign key and `info={"media_label": "Event poster"}`. That alone blocks deleting or hiding an asset in use. For ids inside JSON, use `@register_usage_finder` (`app/modules/media/references.py`).
- Uploads start private. Publishing a record must check that its media is public, or make it public. Build public addresses with `public_url(asset)`.
- In forms use `MediaField` (one item) or `MediaPicker` (several) with `mediaAbilities(permissions)`.
- To add a CMS page, copy `app/modules/content/sample.py`: one model per section, then `register_page()`, and import the module in `pages.py`. The editor, validation, history, SEO section and media protection follow from the model.
- On the frontend, build the page as a component that takes content, add it to `PAGES` in `src/app/cms-preview/[page]/page.tsx`, and use `contentMetadata()` for its SEO.
- `required` applies when publishing. Drafts may be unfinished, but not invalid.
- Every content write sends the `version` it was based on. A 409 means someone else saved first.
- Publishing content that uses private files returns 428 with the list. Publish again with their ids in `make_public` once the person agrees. Unpublishing does not make them private again.
- Record every admin change with `audit.service.record()` before the commit.
- Keep `proxyClientMaxBodySize` in `next.config.ts` above the backend's `MEDIA_MAX_*_MB`. Next.js silently cuts off larger bodies.
- Browser code calls `/api/v1` on the site's own origin; Next.js forwards it to `BACKEND_API_URL`.
- CMS content stays off until `CMS_ENABLED=true`. The homepage and About Us then use the CMS only: a section that is not published is not drawn, and local content never replaces it. Build later pages the same way.
- A page that reads the CMS needs: a cached function tagged `contentTag(slug)` that throws on failure, an entry in `LOADERS` in `src/app/api/revalidate/route.ts`, its address in `headers()` in `next.config.ts` (otherwise a returning visitor's browser shows the old copy once), and `path` in its `register_page()`.
- If the CMS is down, the last good page stays. The refresh route expires the page again 10 seconds later, which covers a visitor who loaded it during the publish. If a refresh is lost, the page catches up within about five minutes, and the editor shows a notice with a retry button. A new alt text in the media library also takes up to five minutes.
- Headlines use the `Heading` field: one line of text per line on the page, highlighted words between `*stars*`. Its limits keep text inside the design at 320px. PGDA sections have fixed heights on desktop, so their limits are tighter; the third audience group, which sits just above the form, takes 110 characters of text.
- For a list whose records are edited one by one, add a `Collection` to `register_page()`. Drafts, history, ordering, publishing and the list screen follow from it. Use `Items` inside a section for short lists that are published together, such as the members of one committee year.
- Order has a draft and a published version. Reordering changes the website only after Publish order. A newly published record appears after the live record before it.
- Only unpublished records can be deleted. The row stays, marked as deleted, so the import never brings the record back.
- A committee term can be published once. The website opens with the first committee in the list. Without presidents, or without committee years, their section and its button are left out.
- Pass `unoptimized={isDraftFile(src)}` to `next/image` for CMS pictures, or drafts do not load in the preview.
- Copy, links and photographs are in the CMS. Artwork, lettering and motion stay in `src/data/homepage.ts`, `src/data/about.ts` and the components. Upcoming Events and Gallery hold only their heading, text and button. The tickets come from the events collection, the collage from the published albums (CMS on only; without the CMS it keeps the design's prints).
- Member Portal (after Module 1): reuse `users` and `user_sessions`, and grant a new `member.access` permission through member roles. The frontend guard already checks for it.
- Write idempotent import scripts that read the existing `src/data` archives.
- A collection with `sort` keeps its records in the order of their content, such as a date, and has no Publish order. `facts` and `filters` give the admin list its filters, `prepare` fills in a new record (an event's address from its title), and `unique_field` must differ between published records. The list pages long collections 25 at a time.
- `Text(input="date" | "time")` stores `YYYY-MM-DD` or 24-hour `HH:MM` and shows the browser's picker.
- Event times are Chennai time (UTC+5:30, no daylight saving). An event without an end time lasts to the end of its last day. `timing()` in `content/events.py` and `src/lib/events/timing.ts` must agree.
- An event page reads its event through its own cached function, not the whole calendar: a new event's page is drawn from the build's fallback, which still holds the calendar of build time.
- The homepage tickets are cached under the events tag, so publishing an event refreshes the homepage too; they are worked out again at least every five minutes, so a finished event leaves within about five minutes.
- `MediaList` stores files in order (an album's photographs); each is protected, checked and made public like a `Media` field, and `cover_field` lets the editor set the cover from the list. `RecordLink` stores another collection's record id; the website shows the link only while that record is published.
- Published pictures carry `thumb` as well as `url`; use it for grids and strips.
- The homepage collage shows 11 album covers: albums marked "Show on the homepage" first, then the newest others. It is cached under the gallery tag, so publishing an album refreshes the homepage too.
- The gallery import writes its log to `import-logs/gallery.jsonl` (ignored by git). It never touches an album saved in the CMS and never changes the original files.
- `python -m scripts.check_content` validates every saved version of every section against the current fields and exits 1 if a draft or published one fails. Run it after tightening a limit. Such content is kept whole: the editor shows its problems, history and restore keep it, and a save is refused until it fits.
- Changes to published content found by a script (`update_maddys_links`, `repair_import_text`) are shown first and applied only with `--apply`. `update_maddys_links` saves drafts for a publisher to review; `repair_import_text` repairs and republishes only sections nobody has touched since the import, and lists the rest.
- Contact and PGDA enquiries share the per-person limit. Email alerts need `SMTP_HOST`, `SMTP_FROM` and `ENQUIRY_NOTIFY_EMAILS` (optionally `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_STARTTLS`); without them nothing is sent. Alerts never carry personal details, and spam never triggers one.
- Membership benefits are exactly four: their bubble artwork and colours follow their place. Limits (title 22, text 124 characters) keep text inside the smallest bubble at 1024px. Fees are whole rupees; the website adds the GST total. Eligibility is optional and shown under the ticket only when filled.

### Setup

```text
# Backend
pip install -r requirements-dev.txt
alembic upgrade head
python -m scripts.seed_roles
python -m scripts.create_super_admin
python -m scripts.import_homepage --images ../adclub-madras-frontend/public/images/home    # never overwrites
python -m scripts.import_about --images ../adclub-madras-frontend/public/images/about     # never overwrites
python -m scripts.import_pgda --images ../adclub-madras-frontend/public/images/pgda       # never overwrites
python -m scripts.import_events --images ../adclub-madras-frontend/public/images/events/posters  # never overwrites
python -m scripts.import_membership --images ../adclub-madras-frontend/public/images/membership  # never overwrites
python -m scripts.import_news --images ../adclub-madras-frontend/public/pdfs   # careers, press, headline; never overwrites
python -m scripts.import_gallery --images ../adclub-madras-frontend/public/images/gallery/albums  # never overwrites
pytest                      # uses a separate local <DB_NAME>_test database

# Frontend: copy .env.example to .env.local if the defaults do not fit
```

**Switch the website to the CMS:** run the imports. Put the same `REVALIDATE_SECRET` (32 or more random characters) in both environments. Set `FRONTEND_INTERNAL_URL` in the backend if it cannot reach the site at its public address. Set `CMS_ENABLED=true` in the frontend. Then restart both; in production, build the frontend while the backend is running.

## 6. Existing issues and blockers

### Blockers

| # | Issue | Action |
|---|---|---|
| B1 | Super Admin exists in the development database only | Run `python -m scripts.create_super_admin` in production with an address the club controls |
| B2 | Login and enquiry IP limits rely on `X-Forwarded-For`, which a client can fake if it reaches Next.js directly. The per-email and per-person limits still apply | In production, put a reverse proxy in front that overwrites the header; keep FastAPI private |
| B3 | Production media folder is not set | Set `MEDIA_ROOT` to an absolute path on the persistent disk, outside the release folder, and back it up with the database |
| B4 | The website does not show CMS content yet: `CMS_ENABLED` and `REVALIDATE_SECRET` are not set in development | Follow "Switch the website to the CMS" in section 5 |

Resolved in Phase 1: forgeable admin cookie, empty role tables, mismatched API URLs, stale `.env.example`, `app/core/__init__.py` directory, UTF-16 `requirements.txt`.

### Integration issues

- **Remote images:** `next.config.ts` has no `images.remotePatterns`. Uploaded media on another host will fail in `next/image`; local-IP hosts are also blocked by default.

### Content and launch issues

- Two public routes are placeholders. `/events/register` is Module 2. `/maddys` redirects to `/events`. In the development database, `update_maddys_links --apply` saved two drafts (homepage MADDYS button → `/events`, events pillars programme link removed); **a publisher must review and publish them**. Run it in any other database that holds older content. AdTalks, SPARKS and Workshops have no designs; their CMS pages hold a title and text only.
- Enquiry email alerts are built but off: SMTP settings are not set in any environment, and no credentials were invented. Until they are, staff must check `/admin/enquiries`.
- The PGDA copy in `src/data/pgdam.ts` (now imported) is a draft and needs the Club's approval.
- The About heading reads "THE ACTUALLY MEETS" on screen; screen readers now hear the same words. Confirm the intended wording.
- No event is upcoming, so the homepage shows its empty message until one is published.
- Event import notes (also printed by `import_events`): the Brand Quiz has no poster; 8 sports and lecture events had an end time before their start (afternoon times read as PM in the archive), so their end time was left out; `5th-ad-club-tennis-ball-cricket-tournament-2018-(2)` became `…-2018-2`. Check them in the CMS.
- An unknown event address shows the not-found page with status 200, because the event is read inside a streamed section (as before this phase). Search engines are told not to index it.
- LinkedIn and Instagram URLs are missing.
- No `robots` or `sitemap`; the production domain is unconfirmed. Set `SITE_URL` in the frontend once it is, so that shared links carry the right image address.

### Media and operations

- `public/` is 691 MB and is committed to Git. 235 images exceed 600 KB; the largest is 15.7 MB. Generate web-sized derivatives during import. Keep originals until that is verified.
- The development database uses the MySQL `root` user. Create a limited user for production.
- The frontend working tree has uncommitted deletions under `.claude/skills`. Resolve them before starting feature branches.

### Security and validation checklist

- [x] Login rate limit; generic login errors
- [x] CSRF protection (Origin check) on cookie-authenticated writes
- [x] Permission check on every admin endpoint, with tests for denied access
- [x] Uploads: type verified by content, size and dimension limits, generated filenames, SVG refused, metadata stripped from website copies, PDFs with scripts or attachments refused
- [x] Rate limit and spam protection on the PGDA enquiry form
- [x] Rate limit and spam protection on the contact form (the job form is hidden)
- [x] Allow only `http(s)`, `mailto`, `tel` and relative URLs in CMS links
- [x] Store structured text, not raw HTML
- [x] Production refuses `DEBUG=true` and insecure cookies; API docs are off
- [ ] Security headers, database backups

### Decisions needed from the owner

1. Placeholder pages: supply designs or remove their links for launch.
2. Production domains for the site and API.
3. Post a Job is hidden and its code kept. Decide whether it returns later as a submission for approval.
4. Who receives enquiry alerts, and which mail server sends them.

Resolved: the media library accepts JPEG photographs as well as PNG and PDF. The existing gallery is imported into the development database.
