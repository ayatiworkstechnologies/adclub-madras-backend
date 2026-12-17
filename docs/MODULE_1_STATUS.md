# Module 1 Status

Audited 16 Dec 2026. Updated 17 Dec 2026 after Phase 9 (Gallery CMS). Target 28 Dec 2026.

**Summary:** Authentication, roles, the admin shell, the media library and the publishing core work end to end. The public UI is mostly complete. The homepage, About Us, the events calendar with its 103 events, the gallery with its 50 albums and 1,834 photographs, PGDA and the three programme pages are in the CMS, and PGDA enquiries reach an admin inbox. They show CMS content once `CMS_ENABLED=true`, which is **not yet set** in the development environment.

**Confirmed scope**
- Module 1: public website, admin CMS, media, publishing, public enquiries, admin-managed job listings.
- Module 2: member accounts, payments, event registration. Module 3: MADDYS award management.
- Media is stored on persistent server disk behind an interface that can later use S3.
- Editors save drafts; authorised publishers publish directly. There is no separate review step.

## 1. Current implementation status

### Backend (`adclub-madras-backend`)

| Area | Status | Evidence |
|---|---|---|
| FastAPI app, CORS, settings | Done | `app/main.py`, `app/core/config.py` |
| Routes | Partial | Health, `/auth/*`, `/admin/roles`, `/admin/dashboard/summary`, `/admin/media/*`, `/admin/content/*`, `/admin/enquiries`, public `/media/*`, `/content/{slug}` and `POST /enquiries/pgda` |
| MySQL connection | Done | MySQL 8.0.46, connects successfully |
| Alembic | Done | At head `0a91d4d9a553` (enquiries); `alembic check` finds no drift |
| User, role, permission models | Done | 4 admin roles and 14 permissions seeded |
| Password hashing | Done | Argon2, `app/core/security.py` |
| Login, sessions, permission checks | Done | `app/modules/auth/` |
| CSRF protection | Done | Origin check, `app/core/csrf.py` |
| Login throttling | Done | Per email and per IP, stored in MySQL |
| Role seed, super admin command | Done | `scripts/seed_roles.py`, `scripts/create_super_admin.py` |
| CMS core and publishing | Done | `app/modules/content/`: page registry, drafts, publishing, history, SEO, and collections of records, by hand or in date order. Press, newsletters and jobs are pending |
| Homepage CMS | Done | `content/homepage.py` (9 sections and SEO), `scripts/import_homepage.py`, website refresh in `content/site.py` |
| About Us CMS | Done | `content/about.py`: 6 sections, SEO, and collections for milestones, presidents and committee years; `scripts/import_about.py` |
| Events CMS | Done | `content/events.py`: introduction, pillars, list, SEO, and the `events` collection in date order with posters, fees, notes and SEO for each event; upcoming, on now and past in Chennai time; `scripts/import_events.py` |
| Gallery CMS | Done | `content/gallery.py`: grid heading and SEO, and the `albums` collection in date order with cover, ordered photographs (up to 500), optional event, homepage choice and SEO; `scripts/import_gallery.py` (audit, dry run, checksum reuse, `--albums`, `--max-photos`, JSONL log) |
| PGDA CMS | Done | `content/pgda.py`: 10 sections, SEO, and collections for highlights, modules and mentors; `scripts/import_pgda.py` |
| Programme pages CMS | Partial | `content/programmes.py`: AdTalks, SPARKS, Workshops have a title and text only. There are no designs yet |
| PGDA enquiries | Done | `app/modules/enquiries/`: validation, honeypot and timing check, per-IP and per-person limits, duplicates stored once, IP addresses erased after an hour; admin list, status, notes, delete |
| Media library | Done | `app/modules/media/`: upload, checks, optimised copies, thumbnails, usage protection |
| Tests | Partial | 308 auth, permission, dashboard, media, content, homepage, About, events, gallery, PGDA and enquiry tests |
| Audit log | Partial | `audit_logs` table and `record()` exist; media and content activity is recorded. No viewer yet |

### Frontend (`adclub-madras-frontend`)

| Area | Status | Evidence |
|---|---|---|
| TypeScript, ESLint | Passing | 0 errors, 6 lint warnings. Production build passes |
| Home | Done | Reads the CMS when it is on; `src/services/homepage.service.ts`, `src/lib/cms/`. The tickets show published events that are on now or still to come; none are, so it shows its empty message |
| Gallery and album pages | Done | Read the CMS when it is on; `src/services/gallery.service.ts`, `src/lib/cms/gallery.ts`. Grids and strips load thumbnails; only one page of photos loads at a time |
| Events and event pages | Done | Read the CMS when it is on; `src/services/events.service.ts`, `src/lib/cms/events.ts`, `src/lib/events/timing.ts` |
| About | Done | Reads the CMS when it is on; `src/services/about.service.ts`, `src/lib/cms/about.ts` |
| Press, Headline, Careers, Contact, Membership, Legal ×3 | UI done | Typed, but pages import `src/data/*` directly |
| PGDA 2026–2027 | Done | Reads the CMS when it is on; `src/services/pgda.service.ts`, `src/lib/cms/pgda.ts`. The enquiry form posts to the backend |
| `/maddys`, `/programmes`, `/events/register` | **Placeholder** | Render `PagePlaceholder` |
| `/programmes/{adtalks,sparks,workshops}` | Partial | Placeholder until the CMS is on; then the published title and text in a plain layout |
| Contact and Post a Job forms | Partial | UI and validation done; backend endpoints do not exist |
| Enquiries inbox | Done | `/admin/enquiries`: search, status filter, details, status and note, delete |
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
| Press | 58 | External links |
| Newsletters | 2 | 1 without a PDF |
| Past presidents | 45 | Imported, with photos |
| Historical milestones | 7 | Imported |
| Executive committee | 18 terms | Imported; five groups per term |
| Jobs | 0 | |

### Editable sections by page

| Page | Sections |
|---|---|
| Home | hero, heartbeat, advertisingDna, maddys, education, industryGrowth, membership, upcomingEvents, gallery |
| About | legacy, journey, past-presidents, executive-committee, facilities, legendary-journey. The banner stays in code |
| Events (done) | intro, pillars, list, and each event. The banner and detail-page artwork stay in code |
| Gallery | grid heading, text and empty message; albums (banner and detail-page labels stay in code) |
| Press / Headline / Careers / Contact | banner, main section copy, form labels, office details |
| Membership | banner, intro, benefits, fees |
| Legal ×3 | banner, title, sections, effective date |
| PGDA (done) | hero, stats, about, industry, batch, execution, curriculum, faculty, audience, admissions. Navigation follows the sections |
| Global | header, footer, contact details, social links (footer is hardcoded in `lib/constants/nav.ts`) |

Keep artwork geometry, animation settings and decorative assets in code. Editors should change copy, links, photos and records only.

## 2. Required database tables

**Existing, keep:** `users`, `roles`, `permissions`, `user_roles`, `role_permissions`, `user_sessions`, `login_attempts`, `media_assets`, `audit_logs`, `content_sections`, `content_revisions`, `content_media`, `enquiries` (PGDA; the contact form can add a `source`).

`content_sections` holds one row per page section, and one per record of a collection (key `collection~id`), with pointers to its draft and published revision. Revisions never change. `content_media` links the files that the draft or published content uses. Pages and sections themselves are defined in code, so there is no `pages` table.

| New table | Key columns |
|---|---|
| `press_items` | title, publisher, date_text, year, url |
| `newsletter_issues` | title, issue_month, year, pdf_media_id |
| `job_postings` | Fields from `lib/validators/careers.ts`, logo_media_id, moderation status |

Presidents, committee years with their members, milestones, events and gallery albums are collections in `content_sections`, so they need no tables. Event registration (Module 2) can refer to an event's `content_sections.id`.

Record tables also need `status` (draft, published), `published_at`, `created_by`, `updated_by` and timestamps. Index status with the date or sort column.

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
- `GET /press`, `GET /newsletters`, `GET /careers/jobs`
- `POST /enquiries/pgda` (done): 201, or 422 or 429
- `POST /contact` †, `POST /careers/jobs` † (multipart)

**Admin (`/admin/...`, permission-checked)**
- Content (done), under `/content/pages`: list; `/{slug}`, `/{slug}/preview`, `POST /{slug}/publish`, `POST /{slug}/refresh`; `GET` and `PUT /{slug}/sections/{key}`, then `/publish`, `/unpublish`, `/revisions`, `/revisions/{n}`, `/revisions/{n}/restore`
- Collections (done), under `/content/pages/{slug}`: `GET /collections/{name}`, `POST /collections/{name}/records`, `PUT /collections/{name}/order`, `POST /collections/{name}/order/publish`, `DELETE /sections/{key}`. A record uses the section endpoints with its key
- Events (done) use the collection endpoints. The list gives `orderable: false`, `filters` and each record's `facts` (`when`, `pillar`, `date`); reordering answers 409
- Gallery (done) uses the collection endpoints; album photos are a field of the record
- CRUD: `press`, `newsletters`
- Workflow for each record type: `POST .../publish`, `/unpublish`
- Media (done): `GET` and `POST /media`, `GET /media/limits`, `GET`, `PATCH` and `DELETE /media/{id}`, `PUT /media/{id}/visibility`, `GET /media/{id}/files/{original|web|thumb}`
- Enquiries (done): `GET /enquiries`, `PATCH` and `DELETE /enquiries/{id}`. Pending: jobs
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
                 └─ Press, newsletters
Contact + jobs: public POST is independent; admin inbox needs auth
```

## 5. Recommended implementation order

1. ~~Fix the foundation~~ Done.
2. ~~Auth~~ Done.
3. ~~Admin shell and component library~~ Done.
4. ~~Media library~~ Done.
5. ~~Publishing core~~ Done, with website refresh.
6. ~~Events, Gallery~~ done.
7. **Page sections and settings:** ~~Home, About, PGDA~~ done; header and footer next; then the remaining pages.
8. **Press, newsletters.** ~~Presidents, committee~~ done.
9. **Contact and job submissions** with admin inboxes. ~~PGDA enquiries~~ done.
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
- Member Portal: reuse `users` and `user_sessions`, and grant a new `member.access` permission through member roles. The frontend guard already checks for it.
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
pytest                      # uses a separate local <DB_NAME>_test database

# Frontend: copy .env.example to .env.local if the defaults do not fit
```

**Switch the website to the CMS:** run the four imports. Put the same `REVALIDATE_SECRET` (32 or more random characters) in both environments. Set `FRONTEND_INTERNAL_URL` in the backend if it cannot reach the site at its public address. Set `CMS_ENABLED=true` in the frontend. Then restart both; in production, build the frontend while the backend is running.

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

- Three public routes are placeholders. `/maddys` is linked from Home and Events. `/events/register` is Module 2. AdTalks, SPARKS and Workshops have no designs; their CMS pages hold a title and text only.
- New PGDA enquiries send no email alert; staff must check `/admin/enquiries`.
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
- [ ] Rate limit and spam protection on contact and job forms
- [x] Allow only `http(s)`, `mailto`, `tel` and relative URLs in CMS links
- [x] Store structured text, not raw HTML
- [x] Production refuses `DEBUG=true` and insecure cookies; API docs are off
- [ ] Security headers, database backups

### Decisions needed from the owner

1. Placeholder pages: supply designs or remove their links for launch.
2. Production domains for the site and API.
3. The careers page has a public "Post a Job" form, but job listings are now admin-managed. Keep it as a submission for approval, or remove it.

Resolved: the media library accepts JPEG photographs as well as PNG and PDF. The existing gallery is imported into the development database.
