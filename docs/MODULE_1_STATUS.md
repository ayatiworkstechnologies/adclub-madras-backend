# Module 1 Status

Audited 16 Dec 2026. Updated 18 Dec 2026 after the CMS was activated and verified in development, and 21 Dec 2026 after the admin screens were refined after the security, performance and SEO audit, and after WebP support was added, after the final automated regression run, after the Module 1 release preparation, and 22 Dec 2026 after the staging deployment preparation, the move to a native PM2 deployment, the enquiry email work, its final validation and the SMTP set-up. Target 28 Dec 2026.

**Summary:** Authentication, roles, the admin shell, the media library and the publishing core work end to end. The public UI is mostly complete. The homepage, About Us, the events calendar with its 103 events, the gallery with its 50 albums and 1,834 photographs, the membership page, careers with its job listings, the 58 press articles, the Headline newsletters, PGDA, the three programme pages, the site settings (header, menu, footer, contact details, social links, default SEO) and the three policies are in the CMS, and Contact enquiries, PGDA enquiries and submitted jobs reach one admin inbox. Submitted jobs can be turned into listings, accounts are managed under Users & Roles, and every change can be read under Audit Logs. **The CMS is active in development**: every public page shows published database content. **Development of Module 1 is complete** (section 13). Production is prepared but not set up, so the site is not ready to launch. Staging is prepared and waits for server details (section 14).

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
| Routes | Done | Health, `/auth/*`, `/admin/roles`, `/admin/permissions`, `/admin/users/*`, `/admin/audit-logs`, `/admin/dashboard/summary`, `/admin/media/*`, `/admin/content/*`, `/admin/enquiries`, public `/media/*`, `/content/{slug}`, `POST /enquiries/pgda` `POST /enquiries/contact` and `POST /enquiries/job` |
| MySQL connection | Done | MySQL 8.0.46, connects successfully |
| Alembic | Done | At head `f4a7c2e9b1d5` (enquiry email tracking, 22 Dec 2026); `alembic check` finds no drift on a new database |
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
| Careers CMS | Done | `content/careers.py`: introduction, job board copy, SEO, and the `listings` collection, newest first (role, company, location, type, date, description, application email, website, optional logo). The public Post a Job form sends to Enquiries |
| Press and Headline CMS | Done | `content/news.py`: Press list copy, SEO and the `articles` collection (publisher, link, date, year; each link once); Headline copy, SEO and the `issues` collection with optional PDF. `scripts/import_news.py` imports careers, press and headline |
| Site settings CMS | Done | `content/settings.py` (page `settings`): identity (name, tagline, optional logo and favicon), header and menu (up to 12 links with visibility, two link groups, contact block), footer (quick links, button, copyright year, policy links, credit), contact details (address, phones, emails, PAN, GSTIN), social links, default SEO. `content/legal.py` (page `legal`): policy box title and the three policies as parts of paragraphs, link lists and lines. `scripts/import_settings.py` |
| PGDA CMS | Done | `content/pgda.py`: 10 sections, SEO, and collections for highlights, modules and mentors; `scripts/import_pgda.py` |
| Programme pages CMS | Partial | `content/programmes.py`: AdTalks, SPARKS, Workshops have a title and text only. There are no designs yet |
| Enquiries | Done | `app/modules/enquiries/`: PGDA and Contact forms. Validation, honeypot and timing check, per-IP and per-person limits (across both forms), duplicates stored once, IP addresses erased after an hour; admin list filtered by form, status, notes, delete. Optional email alert to staff without personal details (`notify.py`), off until SMTP is set |
| Media library | Done | `app/modules/media/`: upload, checks, optimised copies, thumbnails, usage protection |
| Submitted jobs | Done | `enquiries/jobs.py`: a publisher or admin turns a submission into one unpublished Careers draft (filled in, made only once, logo still private) or rejects it. Publishing the draft is the approval. Draft, approval and rejection are in the audit log |
| Users & Roles | Done | `app/modules/users/`: list, add, edit, activate, deactivate, one-time password links (48 hours, stored as a hash), end sessions, change own password. Super Admin only; an Admin can view. The last active Super Admin cannot be removed, also when two changes arrive together |
| Tests | Passing | 465 backend tests: auth, users, permissions (every admin endpoint for every role), audit log, dashboard, media, content, every CMS page, gallery period, launch corrections, enquiries, submitted jobs, settings and policies |
| Audit log | Done | `app/modules/audit/`: search, filters and pages. The application refuses to change or delete an entry. The reader shows only known words, never passwords, tokens, email addresses or enquiry text |

### Frontend (`adclub-madras-frontend`)

| Area | Status | Evidence |
|---|---|---|
| TypeScript, ESLint | Passing | 0 errors, 6 lint warnings. Production build passes |
| Home | Done | Reads the CMS when it is on; `src/services/homepage.service.ts`, `src/lib/cms/`. The four tickets show only published events that are on now or still to come; without any, the section says “New events coming soon” |
| Gallery and album pages | Done | Read the CMS when it is on; `src/services/gallery.service.ts`, `src/lib/cms/gallery.ts`. Grids and strips load thumbnails; only one page of photos loads at a time |
| Events and event pages | Done | Read the CMS when it is on; `src/services/events.service.ts`, `src/lib/cms/events.ts`, `src/lib/events/timing.ts` |
| Membership | Done | Reads the CMS when it is on; `src/services/membership.service.ts`, `src/lib/cms/membership.ts`. Identical to the design with the imported content |
| About | Done | Reads the CMS when it is on; `src/services/about.service.ts`, `src/lib/cms/about.ts` |
| Careers, Press, Headline | Done | Read the CMS when it is on; `src/services/{careers,press,headline}.service.ts`, `src/lib/cms/careers.ts`, `src/lib/cms/news.ts`. Identical to the design with the imported content. Post a Job form shown as designed |
| Header, menu, footer, site metadata | Done | Read the published `settings` page when the CMS is on; `src/services/settings.service.ts`, `src/lib/cms/settings.ts`, defaults in `src/data/settings.ts`. The admin area and member layout never read them |
| Contact | Done | Office details come from the settings' contact details; the form posts to the backend |
| Legal ×3 | Done | Read the published `legal` page when the CMS is on; `src/services/legal.service.ts`, `src/lib/cms/legal.ts`, `PolicyPage.tsx`. Banners and text animations stay in code |
| PGDA 2026–2027 | Done | Reads the CMS when it is on; `src/services/pgda.service.ts`, `src/lib/cms/pgda.ts`. The enquiry form posts to the backend |
| `/programmes`, `/events/register`, `/maddys` | Redirect | The PGDA page is the Programmes page; the other two lead to `/events`. The placeholder pages are deleted |
| `/programmes/{adtalks,sparks,workshops}` | Hidden | Answer 404 and are linked nowhere until something is published for them in the CMS; then the title and text in a plain layout |
| Post a Job form | Done | Below the job board. Posts to `/enquiries/job`; staff open the job under Enquiries and choose Create job draft or Reject |
| Enquiries inbox | Done | `/admin/enquiries`: search, form and status filters, details (company and message for Contact), status and note, delete |
| Login, logout, route protection | Done | Sessions verified by the backend in `proxy.ts` and in each page |
| Admin shell and dashboard | Done | Sidebar, mobile drawer, breadcrumbs, profile with Change password. Dashboard: quick actions by permission, drafts, new enquiries, jobs to check, published content counts, recent activity; `src/components/admin/` |
| Media Library and MediaPicker | Done | `/admin/media`, `src/components/admin/media/` |
| Pages editor | Done | `/admin/pages`, lists of records at `/admin/pages/{page}/{collection}`, preview at `/cms-preview/{slug}`; `src/components/admin/content/` |
| Site Settings | Done | `/admin/settings`: status of every settings and policy section, with edit, preview and publish links. `/admin/policies` redirects to the policies |
| Users & Roles | Done | `/admin/users` with the read-only permission table; `/set-password` for the one-time link |
| Audit Logs | Done | `/admin/audit-log` |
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
| Jobs | 0 | None on the live site; entered by staff, or made from a submitted job |

### Editable sections by page

| Page | Sections |
|---|---|
| Home | hero, heartbeat, advertisingDna, maddys, education, industryGrowth, membership, upcomingEvents, gallery |
| About | legacy, journey, past-presidents, executive-committee, facilities, legendary-journey. The banner stays in code |
| Events (done) | intro, pillars, list, and each event. The banner and detail-page artwork stay in code |
| Gallery | grid heading, text and empty message; albums (banner and detail-page labels stay in code) |
| Careers | intro, job board copy, listings, SEO. The banner stays in code |
| Press / Headline | list copy, articles / issues, SEO. Banners stay in code; year filters follow the records |
| Contact | office details (from the settings' contact details). Banner and form labels stay in code |
| Membership | banner (copy and artwork), intro, benefits (copy and icons), fees with eligibility, SEO |
| Legal ×3 (done) | policy box title; each policy's title, effective date and parts. Banners stay in code |
| PGDA (done) | hero, stats, about, industry, batch, execution, curriculum, faculty, audience, admissions. Navigation follows the sections |
| Global (done) | identity, header and menu, footer, contact details, social links, default SEO |

Keep artwork geometry, animation settings and decorative assets in code. Editors should change copy, links, photos and records only.

## 2. Required database tables

**Existing, keep:** `users`, `roles`, `permissions`, `user_roles`, `role_permissions`, `user_sessions`, `login_attempts`, `media_assets`, `audit_logs`, `content_sections`, `content_revisions`, `content_media`, `enquiries` (`source` pgda, contact or job; `job_key` names the listing made from a submitted job, `job_rejected_at` its rejection), `password_links`. Latest migration: `e8b2d4f7a1c3`.

`content_sections` holds one row per page section, and one per record of a collection (key `collection~id`), with pointers to its draft and published revision. Revisions never change. `content_media` links the files that the draft or published content uses. Pages and sections themselves are defined in code, so there is no `pages` table.

Presidents, committee years with their members, milestones, events, gallery albums, job listings, press articles and newsletter issues are collections in `content_sections`, so they need no tables. Event registration (Module 2) can refer to an event's `content_sections.id`.

Section JSON should match the shapes in `src/types/*`. Site-wide content (header, footer, contact details) can be a registered page, so it needs no table.

## 3. Required API endpoints

All under `/api/v1`. Paths marked † are already called by the frontend.

**Auth**
- Done: `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `POST /auth/change-password` (ends the other sessions), `POST /auth/set-password` (one-time link)

**Public (published content only)**
- `GET /media/{public_id}/{web|thumb}` (done): public assets only, never an image's original
- `GET /content/{slug}` (done): published sections, their records, and SEO only. Records are left out while the section that shows them is unpublished. An unpublished section is left out. A published one that no longer fits its model gives 503, so the website keeps its last good copy
- Events (done) are part of `GET /content/events`; the website works out upcoming, on now and past
- Gallery albums (done) are part of `GET /content/gallery`; each picture has `url` and `thumb`
- Job listings, press articles and newsletter issues (done) are part of `GET /content/careers`, `/content/press` and `/content/headline`
- `POST /enquiries/pgda` and `POST /enquiries/contact` (done): 201, or 422 or 429
- `POST /enquiries/job` (done, multipart with a PNG, JPEG or WebP logo up to 5 MB): 201, or 422 or 429

**Admin (`/admin/...`, permission-checked)**
- Content (done), under `/content/pages`: list; `/{slug}`, `/{slug}/preview`, `POST /{slug}/publish`, `POST /{slug}/refresh`; `GET` and `PUT /{slug}/sections/{key}`, then `/publish`, `/unpublish`, `/revisions`, `/revisions/{n}`, `/revisions/{n}/restore`
- Collections (done), under `/content/pages/{slug}`: `GET /collections/{name}`, `POST /collections/{name}/records`, `PUT /collections/{name}/order`, `POST /collections/{name}/order/publish`, `DELETE /sections/{key}`. A record uses the section endpoints with its key
- Events (done) use the collection endpoints. The list gives `orderable: false`, `filters` and each record's `facts` (`when`, `pillar`, `date`); reordering answers 409
- Gallery (done) uses the collection endpoints; album photos are a field of the record
- Workflow for each record type: `POST .../publish`, `/unpublish`
- Media (done): `GET` and `POST /media`, `GET /media/limits`, `GET`, `PATCH` and `DELETE /media/{id}`, `PUT /media/{id}/visibility`, `GET /media/{id}/files/{original|web|thumb|share}`
- Enquiries (done): `GET /enquiries` (`search`, `status`, `source`), `PATCH` and `DELETE /enquiries/{id}`, `POST /enquiries/{id}/job` (make the draft) and `POST /enquiries/{id}/job/reject`
- Users (done): `GET` and `POST /users`, `PATCH /users/{id}` (name, email, role, active), `POST /users/{id}/password-link`, `POST /users/{id}/end-sessions`
- `GET /dashboard/summary` (done): sections the role may not see are null
- `GET /roles`, `GET /permissions` (done)
- `GET /audit-logs` (`search`, `module`, `action`, `administrator`, `days`, `page`) and `GET /audit-logs/filters` (done). There is no endpoint that writes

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
7. ~~Page sections and settings~~ done: Home, About, PGDA, Membership, site settings and policies.
8. ~~Press, newsletters, careers, presidents, committee~~ done.
9. ~~Contact and PGDA enquiries~~ done. Public job submissions are done too.
10. ~~Users and roles, audit log, submitted jobs, dashboard~~ done.
11. **Hardening:** security headers, backups, production environment, launch check.

**Cut line for 28 Dec:** Steps 1–7 and the contact form are the core. If time runs short, defer newsletters and job moderation. Their pages keep working from local data.

**Conventions**
- Mount every admin endpoint on `app/modules/admin/router.py`. It requires `admin.access`; add `Depends(require_permission(...))` for the specific permission. A test walks all admin routes and fails if one is open.
- Call `requireAdmin()` in every admin page, not only the layout.
- `src/lib/admin/modules.ts` drives the sidebar, breadcrumbs and dashboard. When a section's page exists, add its route and set `available: true` there. Until then it shows as Soon and is never a link.
- Build sections from `src/components/admin/ui/`. See every component at `/admin/ui-reference` (development only). Text boxes grow with their text; on phones `FilterBar` folds its dropdowns behind a Filters button; a `DataTable` column can take a `width` so tables on one screen line up.
- No inline `<script>` in a layout: React warns whenever it renders one in the browser. `globals.css` uses `@media (scripting: enabled)` to hide animated elements before their animation starts.
- `next.config.ts` sets `instantInsights.validationLevel: 'manual-warning'`: Next.js checks a page for instant navigation in development only when it exports `instant = true`. CMS content is cached for 30 seconds and the admin checks the login on every request, so the check would always fail.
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
- The homepage tickets are cached under the events tag, so publishing an event refreshes the homepage too; they are worked out again at least every five minutes, so a finished event leaves within about five minutes. Past events never appear there.
- `MediaList` stores files in order (an album's photographs); each is protected, checked and made public like a `Media` field, and `cover_field` lets the editor set the cover from the list. `RecordLink` stores another collection's record id; the website shows the link only while that record is published.
- Published pictures carry `thumb` as well as `url`; use it for grids and strips.
- The homepage collage shows 11 album covers: albums marked "Show on the homepage" first, then the newest others. It is cached under the gallery tag, so publishing an album refreshes the homepage too.
- The gallery import writes its log to `import-logs/gallery.jsonl` (ignored by git). It never touches an album saved in the CMS and never changes the original files.
- `python -m scripts.check_content` validates every saved version of every section against the current fields and exits 1 if a draft or published one fails. Run it after tightening a limit. Such content is kept whole: the editor shows its problems, history and restore keep it, and a save is refused until it fits.
- Changes to published content found by a script (`update_maddys_links`, `repair_import_text`) are shown first and applied only with `--apply`. `update_maddys_links` saves drafts for a publisher to review; `repair_import_text` repairs and republishes only sections nobody has touched since the import, and lists the rest.
- Contact and PGDA enquiries share the per-person limit. Email alerts need `SMTP_HOST`, `SMTP_FROM` and `ENQUIRY_NOTIFY_EMAILS` (optionally `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_STARTTLS`); without them nothing is sent. Alerts never carry personal details, and spam never triggers one.
- Menu, footer and button links must be a page of this website (`SITE_PAGES` in `content/settings.py`, or an event or album address), or an `https` address with a host. Login, member, admin, preview, MADDYS, programme and event registration addresses are refused. Add a new public page to `SITE_PAGES`. Publishing the settings refreshes every page.
- An unpublished settings section is not drawn: without the header section the menu shows no links, without contact details the address blocks are left out. The club name falls back to the built-in one only for page titles and accessible names.
- Membership benefits are exactly four: their bubble artwork and colours follow their place. Limits (title 22, text 124 characters) keep text inside the smallest bubble at 1024px. Fees are whole rupees; the website adds the GST total. Eligibility is optional and shown under the ticket only when filled.
- A new admin endpoint must be added to the table in `tests/test_permissions.py`, with the roles that may use it. The test fails for any admin endpoint that is not listed.
- `permission="settings.manage"` on `register_page()` limits changes to a page to the roles with that permission. Site Settings and the policies use it: **only Admin and Super Admin can change them; Publishers and Editors can view them.**
- Nobody can give a role, or manage an account, with permissions they do not have themselves. Changing a role, deactivating, or setting a password ends that person's sessions.
- New accounts and forgotten passwords use a link that the Super Admin copies and sends. It is shown once, works once, and is replaced by a newer one.
- **Gallery period** (Site Settings → Gallery period): a switch, off by default, and a number of years, 2 by default. On, albums dated before that day leave `/gallery`, their own pages, the homepage collage and `GET /content/gallery`. Nothing is deleted or changed; the admin lists and previews every album, and all return when it is off. Publishing the setting refreshes the gallery at once. `Collection.public_rule` is the hook for such rules. A photograph's own file address still answers if somebody kept it.
- Event and album pages set `ensureStatic = 'navigation'`. Do not remove it: otherwise the first visit after a publish or unpublish can show the build's old copy of the newest event or album. Do not use `usePathname()` in the shared header either: it makes these pages fail with a 500 after a publish.
- `python -m scripts.launch_corrections` shows, and with `--apply` publishes, the launch corrections of imported content. Sections an administrator edited are listed and left alone.
- A listing marked "Members only" is never sent to the website, and its logo stays private.
- `content.service.on_publish()` runs a function inside the publishing transaction; `is_public` on a `Collection` keeps a published record away from the website.
- New audit actions need words in `app/modules/audit/reader.py`. Anything it does not know is left out, not shown as raw data.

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
python -m scripts.import_settings --images ../adclub-madras-frontend/public/images  # settings and policies; never overwrites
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
| B4 | Production has no CMS switch or secret yet (development has both) | Follow "Switch the website to the CMS" in section 5 with a **new** secret. Run the imports, then `launch_corrections --apply` |
| B5 | **Client approval pending:** the two-year gallery rule is built and tested but switched off. All 50 albums are older than two years (the newest is of 27 Sep 2024), so switching it on now empties the gallery and the homepage collage | Ask the client when to enforce it, best after newer albums are published. Then Site Settings → Gallery period |

Resolved in Phase 1: forgeable admin cookie, empty role tables, mismatched API URLs, stale `.env.example`, `app/core/__init__.py` directory, UTF-16 `requirements.txt`.

### Integration issues

- **Remote images:** `next.config.ts` has no `images.remotePatterns`. Uploaded media on another host will fail in `next/image`; local-IP hosts are also blocked by default.

### Content and launch issues

- Two decisions on job submissions are fixed in code: publishing is the approval (there is no separate review step), and a rejected or converted submission stays in Enquiries until staff delete it.
- The audit log is protected by the application, not by the database. In production, give the database user only SELECT and INSERT on `audit_logs`.
- Password links and alerts are not sent by email, because SMTP is not set. The Super Admin sends each link personally.
- `/events/register` is Module 2. The corrections of MADDYS links, programme links and the Upcoming Events message are published in the development database. Run `launch_corrections` in any other database that holds older content. AdTalks, SPARKS and Workshops have no designs; their CMS pages hold a title and text only.
- Enquiry email alerts are built but off: SMTP settings are not set in any environment, and no credentials were invented. Until they are, staff must check `/admin/enquiries`.
- The PGDA copy in `src/data/pgdam.ts` (now imported) is a draft and needs the Club's approval.
- The About heading reads "THE ACTUALLY MEETS" on screen; screen readers now hear the same words. Confirm the intended wording.
- No event is upcoming, so the homepage tickets show the four latest events until an upcoming one is published (owner's decision, 21 Dec 2026).
- Event import notes (also printed by `import_events`): the Brand Quiz has no poster; 8 sports and lecture events had an end time before their start (afternoon times read as PM in the archive), so their end time was left out; `5th-ad-club-tennis-ball-cricket-tournament-2018-(2)` became `…-2018-2`. Check them in the CMS.
- LinkedIn and Instagram URLs are missing: enter them under Site Settings → Social links. Until then the footer icons are not links, as before.
- Members Login is removed from the menu and footer until the Member Portal is built; the obsolete “Explore MADDYS” button now reads “Explore Events”.
- `robots.txt` and `sitemap.xml` exist, but the production domain is unconfirmed. Set `SITE_URL` in the frontend before the production build, so that canonical addresses, the sitemap and shared links use it.
- No default share image is set: upload one under Site Settings → SEO.

### Media and operations

- `public/` is 691 MB and is committed to Git. 235 images exceed 600 KB; the largest is 15.7 MB. Generate web-sized derivatives during import. Keep originals until that is verified.
- The development database uses the MySQL `root` user. Production uses the limited `adclub_app` account from `scripts/create_app_user.py` (section 13).
- The frontend working tree has uncommitted deletions under `.claude/skills`. Resolve them before starting feature branches.

### Security and validation checklist

- [x] Login rate limit; generic login errors
- [x] CSRF protection (Origin check) on cookie-authenticated writes
- [x] Permission check on every admin endpoint, with tests for denied access
- [x] Uploads: type verified by content, size and dimension limits, generated filenames, SVG refused, metadata stripped from website copies, PDFs with scripts or attachments refused
- [x] Rate limit and spam protection on the PGDA enquiry form
- [x] Rate limit and spam protection on the contact form and the job form
- [x] Allow only `http(s)`, `mailto`, `tel` and relative URLs in CMS links
- [x] Store structured text, not raw HTML
- [x] No role can raise its own or others' permissions; the last active Super Admin is protected
- [x] Passwords: 12 to 128 characters; resets and changes end sessions
- [x] Audit log cannot be changed or deleted through the application
- [x] Production refuses `DEBUG=true` and insecure cookies; API docs are off
- [x] Security headers on pages and API answers; CSP from the website in production (tested); HSTS in `deploy/nginx`
- [x] Database and media backups with an isolated restore check (`scripts/backup.py`); daily timer in `deploy/backup`

### Decisions needed from the owner

1. AdTalks, SPARKS and Workshops: supply designs, or leave the pages hidden.
   Also: when to enforce the two-year gallery rule (B5).
2. Production domains for the site and API.
3. ~~Post a Job~~ Decided: shown, with submissions checked by staff before anything is published.
4. Who receives enquiry alerts, and which mail server sends them.

Resolved: the media library accepts PNG, JPEG, WebP and PDF. The existing gallery is imported into the development database.

## 7. Earlier change: remaining Admin CMS functions (18 Dec 2026)

**Results**

| Check | Result |
|---|---|
| Backend tests | 457 passed, 0 failed |
| Migration `e8b2d4f7a1c3` | Upgrade, downgrade and upgrade again on the test database; applied to the development database; `alembic check` finds no difference |
| TypeScript, ESLint, production build | Passing; 0 errors, 6 earlier lint warnings. Built with the CMS on and off |
| Browser test with the CMS on | New account, password link, login, refused pages, job draft, not public before publishing, public after, audit log, deactivation |
| Admin screens, 320 to 2550px | Dashboard, Users & Roles, Audit Logs, Enquiries and the password page: no sideways scrolling, missing pictures or console errors |
| Public website, 16 pages at 320, 768, 1440 and 2550px | Same as before this change; no console errors |
| CMS on the website | Not active then; activated in section 8 |

**Fixed on the way:** when two pictures were uploaded at the same moment in a new month, Windows could make the safety check of `media/storage.py` refuse a valid file. The check now understands that form of the path and is as strict as before.

**Changed files, backend**
- New: `alembic/versions/e8b2d4f7a1c3_add_job_workflow_and_password_links.py`, `app/modules/enquiries/jobs.py`, `app/modules/users/{schemas,service,router}.py`, `app/modules/audit/{schemas,reader,router}.py`, `tests/test_{users,audit,job_workflow}.py`
- Changed in `app/modules/`: `roles/permissions.py`, `auth/{model,service}.py`, `content/{registry,router,service,careers,settings,legal}.py`, `audit/model.py`, `enquiries/{model,schemas,service,router}.py`, `admin/router.py`, `dashboard/{service,schemas}.py`, `media/storage.py`
- Changed elsewhere: `app/core/security.py`, `app/db/model_registry.py`, `app/api/v1/router.py`, `scripts/create_super_admin.py`, `tests/test_{permissions,settings,dashboard,media}.py`

**Changed files, frontend (`src/`)**
- New: `app/admin/{users,audit-log}/page.tsx`, `app/(auth)/set-password/`, `components/admin/{users,audit}/`, `components/admin/dashboard/QuickActions.tsx`, `components/admin/enquiries/JobDecision.tsx`, `components/admin/shell/ChangePasswordDialog.tsx`, `components/admin/ui/usePagedList.ts`, `lib/api/{users,audit}.ts`, `lib/validators/password.ts`
- Changed: `app/admin/dashboard/page.tsx`, `app/admin/enquiries/page.tsx`, `app/admin/pages/[page]/`, `components/admin/dashboard/{DashboardSummary,ModuleDirectory}.tsx`, `components/admin/enquiries/{EnquiryInbox,EnquiryDetails,status}.tsx`, `components/admin/shell/ProfileMenu.tsx`, `lib/admin/modules.ts`, `lib/auth/permissions.ts`, `lib/api/{auth,enquiries}.ts`, `types/admin.ts`

## 8. Earlier change: CMS activation and verification (18 Dec 2026)

**Activation in development:** `CMS_ENABLED=true` and `BACKEND_API_URL` in the frontend's `.env.local`; the same random `REVALIDATE_SECRET` in both projects. Both files are ignored by Git. API, database `adclub_madras_db` (migration `e8b2d4f7a1c3`) and media folder `uploads` (2,063 files, 1.2 GB) answer. The CMS stays on.

**Page by page.** Each section, and one record of each list, went through the whole cycle on a copy of the development database and media folder: edit, save draft (not public), preview, publish, website updated on the next visit, unpublish, file replaced, first version restored. The real content was not touched by these tests.

| Page | Sections and records tested | Result |
|---|---|---|
| Home | 10 | Pass |
| About Us | 7, with a milestone, a president and a committee | Pass |
| PGDA (Programmes) | 11, with a highlight, a module and a mentor | Pass |
| Events and event pages | 4, with 3 events | Pass after two fixes |
| Gallery and album pages | 2, with 3 albums | Pass after two fixes |
| Membership | 5 | Pass |
| Careers | 3, with a public and a members-only listing | Pass; the members-only one appears nowhere on the website |
| Press, Headline | 2 and 2, with an article and an issue | Pass |
| Header, footer, contact details, social links, default SEO | 6 settings sections | Pass |
| Privacy, Terms, Refund | 5 | Pass after one fix |
| Gallery period | off; on with 2 years; on with 4 years; off again | 50, 0, 6 and 50 albums public; the admin lists 50 throughout |
| Upcoming Events | a future, a running, a draft and a past event | Only the first two appear |

**Defects found and corrected**

| Defect | Correction |
|---|---|
| After any publish, event and album pages answered 500 in a production build | The header reads the address when the menu opens (`Header.tsx`) |
| The first visit after a publish or unpublish could show the old version of the newest event or album | `ensureStatic = 'navigation'` on both pages. Unknown addresses now also answer 404 instead of 200 |
| Past events filled the Upcoming Events tickets | Removed; “New events coming soon”, centred where the tickets were |
| “Search and sharing” of the policies had no effect | Description, share image and hiding from search now apply; each policy keeps its title |
| Empty placeholder pages, and links to MADDYS, AdTalks and Sparks pages | Pages removed or hidden, links removed |
| The two-year gallery rule did not exist | Built, switched off, waiting for the client (B5) |

**Checks**

| Check | Result |
|---|---|
| Backend tests | 465 passed, 0 failed; five parallel parts, exit code 0 each |
| `alembic current`, `alembic check` | At head; no difference; exit code 0. No new migration was needed |
| TypeScript | Exit code 0 |
| ESLint | Exit code 0; 0 errors, 5 warnings |
| Production build with the CMS on | Exit code 0 |
| 16 public pages at 320, 375, 768, 1024, 1440, 1920 and 2550px | No sideways scrolling, missing pictures or console errors |
| 20 admin pages at 320, 768, 1440 and 2550px | No sideways scrolling or missing pictures. Two pages logged a console message once; it did not come back when they were checked again |
| Links | All 32 linked pages and all 153 event and album pages answer 200. No link to login, member, MADDYS or programme pages. External links were not opened |
| Rules | Members-only jobs and submitted jobs stay private until a publisher acts (also covered by 8 workflow tests) |

**Changed files, backend:** `app/modules/content/{gallery,settings,registry,service}.py`, `scripts/launch_corrections.py` (new), `scripts/homepage_content.py`, `scripts/{events,settings}_content.json`, `tests/test_{gallery,settings}.py`, `tests/test_launch_corrections.py` (new)

**Changed files, frontend:** `next.config.ts`; in `src/`: `app/(public)/events/[slug]/page.tsx`, `app/(public)/gallery/[slug]/page.tsx`, `app/(public)/programmes/{adtalks,sparks,workshops}/page.tsx`, `app/api/revalidate/route.ts`, `components/layout/Header.tsx`, `components/sections/home/UpcomingEvents.tsx`, `components/sections/legal/PolicyPage.tsx`, `lib/cms/legal.ts`, `services/events.service.ts`, `data/{events,homepage}.ts`. Deleted: `app/(public)/programmes/page.tsx`, `app/(public)/events/register/page.tsx`, `components/layout/PagePlaceholder.tsx`

A copy of the development database from before the activation is kept as `adclub_backup_20261218` on the same server. Drop it once it is no longer needed.

## 9. Earlier change: admin screen refinement (21 Dec 2026)

The admin screens already followed one system: Barlow type, the yellow, green, ivory and ink tokens, 2px ink borders, one button set, one status tag set, and loading, empty and error states built from `components/admin/ui/`. This pass measured that system on every screen and fixed what was found. Nothing in the backend, the API, permissions, login or caching changed. The public website looks and moves as before.

**Found and fixed**

| Found | Fix |
|---|---|
| Text boxes cut off their last lines, e.g. the fourth line of the homepage hero heading | They grow with their text, from their usual height up to most of the screen (`ui/Field.tsx`) |
| The editor bar said only "Saved" or "Not saved" next to the status | One plain sentence: unsaved changes, the version the website shows, nothing saved yet, or a saved draft and who publishes it (`content/status.tsx`, `SectionEditor.tsx`) |
| History opened with an empty right half | It opens on the newest version and says when that is the latest saved one (`RevisionHistory.tsx`) |
| On phones, four dropdowns came before the first entry of Audit Logs, Enquiries, Media, Users and every list | A Filters button folds them away and shows how many are set; from 640px they stay in one row (`ui/FilterBar.tsx`) |
| The two tables of Site Settings had their columns in different places | Fixed widths for Status and Last changed (`ui/DataTable.tsx`, `app/admin/settings/page.tsx`) |
| "Encountered a script tag while rendering React component" in the console of "page not found" pages | The inline script in the root layout is gone; CSS asks the browser whether scripts run (`app/layout.tsx`, `app/globals.css`) |
| "Route … uncached data / URL data outside of `<Suspense>`" in the `npm run dev` terminal | Development check made opt-in (`next.config.ts`); see the rules in section 5 |

**Checks**

| Check | Result |
|---|---|
| 15 admin screens at 320, 768, 1440 and 2550px, and 6 of them at 375, 639, 640, 1024 and 1920px | No sideways scrolling, missing pictures or console messages |
| axe-core, WCAG 2.1 A and AA and best practice, at 320 and 1440px | No violations on any of the 15 screens, before or after |
| Keyboard | 45 tab stops on the dashboard, from "Skip to content" on; every one shows the focus ring. Menu drawer, profile menu and History close with Escape |
| Public animations | Animated elements are hidden at first paint and all visible after scrolling, on 5 pages |
| Backend tests | 465 passed, five parallel parts, exit code 0 each |
| TypeScript, ESLint, production build with the CMS on | Exit code 0; ESLint 0 errors, 5 warnings as before |

Screenshots before and after are in `screenshots/admin-ui-2026-12-21/` in the workspace folder (outside both repositories). They were taken against a copy of the development database, deleted afterwards.

Not changed here: the public pages `/` and `/membership` logged "GSAP target not found" when motion was allowed. Fixed in section 10.

**Changed files, frontend:** `next.config.ts`; in `src/`: `app/layout.tsx`, `app/globals.css`, `app/admin/settings/page.tsx`, `components/admin/ui/{Field,FilterBar,DataTable}.tsx`, `components/admin/content/{SectionEditor,RevisionHistory,status}.tsx`. Backend: none.

## 10. Earlier change: security, performance and SEO audit (21 Dec 2026)

Audited with the CMS on. Only confirmed defects were fixed; nothing was rebuilt and the public designs and animations are unchanged. Nothing was committed or deployed.

### Security findings

| Severity | Finding | Status |
|---|---|---|
| Medium | Login and enquiry IP limits trust `X-Forwarded-For`. Next.js passes the visitor's header through and FastAPI trusts it from the same host: a test login was recorded under made-up addresses. Without the header, every visitor shares one address, so the IP limits act as one site-wide limit. The per-email and per-person limits still hold | Open: blocker B2. A reverse proxy must overwrite the header |
| Low | No security headers on pages or API answers, and `X-Powered-By: Next.js` was sent | **Fixed.** Pages: `X-Frame-Options DENY`, `X-Content-Type-Options nosniff`, `Referrer-Policy strict-origin-when-cross-origin`, `Permissions-Policy`, no `X-Powered-By`. API: the first three, from FastAPI, because Next.js does not add its headers to proxied answers. New test `tests/test_security_headers.py` |
| Low | No Content-Security-Policy or HSTS | Open. HSTS belongs on the HTTPS proxy. A CSP needs testing against the inline Next.js scripts and the animations first |
| Info | Archived gallery photos keep their public file addresses (random IDs, cached 5 minutes). Hiding an album from the gallery is not access control | By design. To block a file, make it private in the Media Library; private files answer 404 to the public |
| Info | The development database holds no private media, so private-file access was checked by the test suite only | — |

Checked and in order: HttpOnly, SameSite=Lax session cookie, Secure outside development (production refuses insecure cookies and `DEBUG=true`); a cross-site POST is refused (403) and a foreign CORS preflight gets no permission; admin endpoints answer 401 without a valid session, also with a forged cookie; role checks, privilege escalation, last Super Admin, password links, session revocation, drafts and members-only jobs are covered by tests; uploads are checked by content (signature, image decoding, PDF scripts); queries go through the ORM with escaped search terms; CMS links allow only https, mailto, tel and relative addresses; no raw HTML is rendered; logs hold user IDs and addresses, no passwords or tokens; Git holds only `.env.example` files with empty secrets.

### SEO

| Found | Fix |
|---|---|
| `robots.txt` and `sitemap.xml` answered 404 | Added (`app/robots.ts`, `app/sitemap.ts`). Robots blocks admin, preview, member, login, set-password and API addresses. The sitemap lists the public pages, every event and every gallery album that is not archived: 166 addresses in a test with `SITE_URL` set |
| A first version of robots blocked `/membership` (rules match by prefix, so `/member` covered it) | Fixed before release: `/member$` and `/member/` |
| No canonical addresses | Added to every public page once `SITE_URL` is set |
| Sharing title was the club's name on Contact, the policies and albums without a cover, and the three policies shared one description | Each page has its own sharing title and description (`lib/seo/site.ts`, `PolicyPage.tsx`) |
| Login and member pages could be indexed | `noindex` added; admin and preview already had it |

Verified: unique titles and descriptions on 13 pages and 6 event and album pages; unknown pages, events, albums and unpublished programmes answer 404; admin pages redirect to login; 31 internal links answer 200 and none points to login, member or admin pages; Lighthouse finds no images without alt text. **No page has a sharing image**, because Site Settings → default share image is empty: upload one.

### Performance

Measured first. Database queries use indexes on every filtered column and lists stop at 100 rows a page. CMS pages are cached and refreshed on publishing. Fixed:

- Page banners loaded the desktop image on phones as well as the phone image, which was not resized (`PageBanner.tsx`: one `<picture>`, each screen loads one resized image).
- The About photographs used the 571 KB originals inside the SVG frame; they now use resized copies (`OrganicPhoto.tsx`).
- The paper texture is requested earlier (public and PGDA layouts).
- "GSAP target not found" warnings: they came from optional parts that a section does not have, and one leftover selector on the homepage. The leftover was removed and the warning switched off (`animations/gsap.ts`, `useHeroAnimation.ts`). No animation changed.

Left as they are: PNG artwork and JPEG photographs keep their format and quality; the GSAP and app scripts are most of the phone blocking time and are needed for the animations; the stretched decorative strips on Events and PGDA cause a best-practice warning by design. Reduced-motion users see no entrance animations, as before.

**Lighthouse 12.8.2**, production build, CMS on, one run each (results vary by a few points from run to run). Performance / Accessibility / Best practices / SEO, then LCP, CLS, TBT:

| Page | Before | After |
|---|---|---|
| Home, desktop | 69/100/100/100, 2.25s, 0, 436ms | 64/100/100/100, 2.31s, 0, 538ms |
| Home, mobile | 45/100/100/100, 7.53s, 0, 1797ms | 44/100/100/100, 6.98s, 0, 2548ms |
| About, desktop | 86/97/100/100, 1.86s, 0, 181ms | 87/97/100/100, 1.51s, 0, 202ms |
| About, mobile | 42/97/100/100, 9.91s, 0, 2237ms | 48/97/100/100, 7.25s, 0, 1193ms |
| PGDA, desktop | 92/91/96/100, 1.36s, 0, 162ms | 88/96/96/100, 1.06s, 0, 245ms |
| PGDA, mobile | 50/91/96/100, 6.61s, 0, 1432ms | 51/96/96/100, 6.46s, 0, 1310ms |
| Events, desktop | 95/100/96/100, 1.45s, 0.001, 42ms | 93/100/96/100, 1.45s, 0.001, 119ms |
| Events, mobile | 54/100/96/100, 8.59s, 0, 809ms | 55/100/96/100, 7.07s, 0, 748ms |
| Gallery, desktop | 94/96/100/100, 1.52s, 0, 51ms | 94/96/100/100, 1.53s, 0, 64ms |
| Gallery, mobile | 50/96/100/100, 9.04s, 0, 1047ms | 56/96/100/100, 7.43s, 0, 680ms |
| Membership, desktop | 95/100/100/100, 1.36s, 0, 83ms | 93/100/100/100, 1.53s, 0, 108ms |
| Membership, mobile | 53/100/100/100, 8.49s, 0, 848ms | 51/100/100/100, 4.74s, 0, 1010ms |
| Careers, desktop | 96/100/100/100, 1.35s, 0, 19ms | 95/100/100/100, 1.45s, 0, 58ms |
| Careers, mobile | 59/100/100/100, 8.39s, 0, 558ms | 53/100/100/100, 6.74s, 0, 935ms |
| Contact, desktop | 96/90/100/100, 1.35s, 0, 13ms | 95/100/100/100, 1.48s, 0, 37ms |
| Contact, mobile | 63/90/100/100, 8.45s, 0, 422ms | 64/100/100/100, 6.79s, 0, 411ms |

Phone LCP improved on every page (by 0.15 to 3.75 seconds). The homepage now shows four event tickets where it showed one line before (see below), which adds to its blocking time. Accessibility rose on Contact (description list structure, larger email link targets) and PGDA (faculty carousel roles).

Remaining warnings, not fixed because they need the client's approval of colours:

| Text | On | Contrast | Where |
|---|---|---|---|
| green `#168961` | ivory `#fffae5` | 4.19 | About, committee roles |
| ivory `#fffae5` | green `#168961` | 4.19 | PGDA, 2 elements |
| yellow `#fec902` | green `#30815f` | 3.06 | Gallery cards |
| `#eaeed8` | green `#30815f` | 3.99 | Gallery cards |

### Homepage Upcoming Events

Every event is in the past, so the homepage showed "New events coming soon". It then showed the four latest events instead. **Reverted in section 11:** past events never appear under Upcoming Events.

### Checks

| Check | Result |
|---|---|
| Backend tests | 466 passed: 465 in five parallel parts plus the new header test, exit code 0 each |
| Alembic | `current` at head `e8b2d4f7a1c3`; `check`: no new upgrade operations, exit code 0 |
| TypeScript | Exit code 0 |
| ESLint | Exit code 0; 0 errors, 5 warnings as before |
| Production build with the CMS on | Exit code 0. The first attempt stopped on a timed-out request to the development API during prerendering; the repeat passed unchanged |
| Publishing and permissions | Covered by the test suite above |
| Public animations | Hidden at first paint and all visible after scrolling on 5 pages; no GSAP warnings at 375 and 1440px |
| Responsive layouts | 11 public pages at 320, 375, 768, 1024, 1440 and 2550px: no sideways scrolling, no console errors |

**Changed files, frontend:** `next.config.ts`; in `src/`: `app/robots.ts` (new), `app/sitemap.ts` (new), `app/(auth)/login/layout.tsx` (new), `app/member/layout.tsx`, `app/(public)/layout.tsx`, `app/(pgda)/layout.tsx`, the `page.tsx` of every public page, `lib/seo/site.ts` (new), `lib/events/timing.ts`, `services/events.service.ts`, `components/animations/gsap.ts`, `components/sections/{PageBanner,home/useHeroAnimation,about/OrganicPhoto,contact/ContactSection,pgdam/FacultyCarousel,legal/PolicyPage}`. **Backend:** `app/main.py`, `app/core/security_headers.py` (new), `tests/test_security_headers.py` (new).

### Remaining production blockers

B1 to B5 in section 6 still apply, B2 most of all for security. Also before launch: set `SITE_URL` before the frontend build (canonical addresses, sitemap and robots use it), upload a default share image, and turn on HTTPS with HSTS at the proxy.

## 11. Earlier change: WebP media and final corrections (21 Dec 2026)

Nothing was committed or deployed. The CMS stays on. Existing media files were not converted or changed.

### WebP in the media library

The library now accepts PNG, JPEG, WebP and PDF, with the same size and dimension limits as before.

- **Checks:** the file name, the type the browser sent and the content must agree. A WebP must start with `RIFF…WEBP` and decode in Pillow. Damaged, empty, oversized and animated WebP files are refused with a reason. A PNG, JPEG or audio file named `.webp` is refused, and so is a WebP named `.png` or `.jpg`.
- **Stored copies:** the original is kept as sent. The website copy (up to 2,560 pixels) and the thumbnail (480 pixels) are WebP: lossless when the upload is lossless, so artwork stays exact, otherwise at quality 90. Transparency is kept. Metadata is stripped as for PNG and JPEG.
- **Link previews:** each WebP also gets a JPEG of its website copy, the same size, with transparent areas on white. It is served at `/media/{id}/share`. For a PNG or JPEG, that address serves the website copy itself, so no new file is made. Documents have none. Shared pages point at this copy (`lib/seo/site.ts`), so `og:image` is always a JPEG or PNG.
- **Unchanged:** duplicate detection, the audit log, permissions, private files (404 to the public for every copy, including `share`), protection of files in use, and deletion of every copy.
- **Admin:** upload instructions read "PNG, JPEG or WebP up to 20 MB, PDF up to 20 MB". The uploader, the picker and every CMS image field accept WebP, and the library labels it "WebP". Company logos on the Post a Job form may be WebP; the form looks the same.
- **No migration:** WebP uses the existing columns.

### Upcoming Events

First reverted to show no past events, as the task asked. The owner then asked for the ticket design back, so the section again shows events on now or ahead and, when there are none, the four latest published events. "New events coming soon" shows only when no event is published. Design and animations unchanged; checked on the development server at 1440 and 375px (4 tickets, no sideways scrolling, all animated parts visible).

### Default share image

The field is Site Settings → Search and sharing → Sharing image. It accepts PNG, JPEG and WebP. No artwork was uploaded: it is still empty and needs the club's image. Checked on a copy of the database with a WebP test pattern and `SITE_URL=https://club.example`: every page carried `og:image` and `twitter:image` as `https://club.example/api/v1/media/{id}/share`, with width 1200 and height 630, and that address answered `image/jpeg`. The test change was then reverted.

### Design rules

`DESIGN_RULES.md` now says: PNG for logos and transparent artwork, JPEG for photographs, WebP for optimised website images, PDF for documents and newsletters, with high quality at reduced file size.

### Checks

| Check | Result |
|---|---|
| Backend tests | **487 passed** in five parallel parts, exit code 0 each. 21 new: 19 in `tests/test_media_webp.py` (photograph, transparent lossless artwork, animated, 10 damaged or mismatched files, size and dimension limits, duplicates, private and public access, PNG, JPEG and PDF share behaviour, deletion), CMS publishing of a WebP share image (`test_content.py`), WebP company logo (`test_job_submissions.py`) |
| Existing PNG, JPEG and PDF tests | Unchanged, all pass |
| Alembic | `check`: no new upgrade operations, exit code 0 |
| TypeScript | Exit code 0 |
| ESLint | Exit code 0; 0 errors, 5 warnings as before |
| Production build with the CMS on | Exit code 0 |
| Admin, in the browser | Instructions list WebP; the WebP thumbnail shows as "WebP, 1200 × 630"; no console errors |
| Public pages | Homepage shows the four latest events as tickets. Animations hidden at first paint and all visible after scrolling on 5 pages. Home, Careers, Events and Membership at 320 to 2550px: no sideways scrolling, no console errors |

**Changed files, backend:** `app/modules/media/{files,service,storage,router}.py`, `app/modules/enquiries/router.py`, `tests/test_media_webp.py` (new), `tests/test_content.py`, `tests/test_job_submissions.py`. **Frontend:** `DESIGN_RULES.md`; in `src/`: `lib/admin/media.ts`, `lib/seo/site.ts`, `lib/validators/careers.ts`, `components/sections/careers/CareersBoard.tsx`, `services/events.service.ts`, `lib/events/timing.ts`.

### Remaining production blockers

As in section 10: B1 to B5 (B2, the reverse proxy, most of all for security), `SITE_URL` before the production build, a default share image from the club, and HTTPS with HSTS at the proxy.

## 12. Earlier change: final automated regression (21 Dec 2026)

A Playwright browser suite now runs the whole of Module 1 against an isolated copy, with the CMS on. Nothing was committed or deployed. The development database and media were only read. The developer's servers on ports 3000 and 8000 were left alone.

**Reports:**
- `qa-reports/FINAL-REGRESSION-REPORT.md`: counts, coverage, defects, and the history of each run.
- `qa-reports/PRODUCTION-READINESS.md`: blockers, client approvals and the acceptance checklist.
- The evidence, in `qa-reports/`: JUnit XML, Playwright HTML reports, logs, exit codes and durations.

### Test setup

- **Playwright** 1.66.1 (`@playwright/test`, a devDependency), in six projects: desktop Chromium, Firefox and WebKit, Android (Pixel 7), iPhone 14 and iPad Pro 11. Responsive widths from 320 to 2,550 pixels run in desktop Chromium.
- **Test data.** `scripts/e2e_environment.py` (backend) copies the development database into `<DB_NAME>_e2e` and links the media into a separate folder. It then adds one test account for each of the four roles, with the password from `E2E_PASSWORD` only.
- **One command.** `npm run test:e2e` (frontend, `e2e/run.mjs`) does the whole run:
  1. makes a fresh copy;
  2. starts the API on :8010;
  3. builds the site with `CMS_ENABLED=true` from an empty cache;
  4. starts it on :3010;
  5. runs the read-only public suite, then the admin suite;
  6. stops both servers.

  How to run it: `e2e/README.md`.

### Results

| Check | Exit code | Result |
|---|---|---|
| Backend tests | 0 (each of 5 parts) | 487 passed |
| Alembic | 0 | At head `e8b2d4f7a1c3`; no drift |
| TypeScript | 0 | No errors |
| ESLint | 0 | 0 errors, 5 warnings as before |
| Production build, CMS on | 0 | 192 pages |
| Playwright, public | 0 | 171 passed, 0 failed, 93 skipped by design |
| Playwright, admin | 0 | 53 passed, 0 failed |

### Defects fixed

Both changes are attributes only; the design is unchanged.

- **Page banner.** It loaded lazily despite high priority, an error from the audit in section 10. `PageBanner.tsx` now loads it eagerly.
- **Contact map.** The map did not allow full screen, so Safari logged a console error and the map's full-screen button failed. `ContactSection.tsx` now adds `allowFullScreen`.

### Findings for production

- **Clean build cache.** Build from an empty `.next/cache` against the production API. A stale cache made event pages answer 404.
- **Keep-alive.** Run uvicorn with `--timeout-keep-alive` longer than the proxy's. Otherwise the `/api` proxy occasionally fails with `ECONNRESET`.
- **Upcoming Events.** The brief asked that past events never show. The owner's decision of 21 Dec stands: when nothing is upcoming, the four latest show. The suite proves that past events never appear beside upcoming ones.
- **Not testable in the browser.** Expired sessions and the last-Super-Admin rule cannot be reached through the screens. The backend tests cover them.

### Remaining production blockers

- B1 to B5 as in section 6.
- `SITE_URL` before the build.
- HTTPS, HSTS and CSP at the proxy.
- The keep-alive and clean-cache settings above.
- A limited database user, and backups.
- Client approvals: Upcoming Events, gallery period, share image, social URLs, Maddy's 2025 PDF, colour contrast, SMTP, PGDA copy and the About heading.

**Changed files, frontend:**
- `package.json`, `package-lock.json`.
- `playwright.config.ts`.
- `.gitignore`.
- `e2e/` (new).
- `src/components/sections/PageBanner.tsx`.
- `src/components/sections/contact/ContactSection.tsx`.

**Backend:** `scripts/e2e_environment.py` (new).

## 13. Earlier change: Module 1 release preparation (21 Dec 2026)

**Development of Module 1 is complete. The site is not ready to launch.** Production does not exist yet, and the blockers below need the club or the server. None of them needs a code change. Nothing was deployed. During this work the developer committed and pushed "testing 21-12" in both repositories (backend `60db192`, frontend `c2756e8`); the D4 fix and the documents written after it are uncommitted.

**Handover:** `handover/` in the workspace holds:
- the completion report;
- the CMS user guide for staff;
- the client UAT checklist;
- the pending client requirements;
- the release review with recommended commits.

The deployment guide and the backup guide are in `adclub-madras-backend/docs/`: `DEPLOYMENT.md` and `BACKUP_AND_RECOVERY.md`. Readiness is in `qa-reports/PRODUCTION-READINESS.md`, and the test evidence in `qa-reports/FINAL-REGRESSION-REPORT.md` section 8.

### Final corrections

- **Upcoming or Recent Events.** The ticket design is unchanged. The homepage heading is the section's **Heading** while an event is on or upcoming, and its new **Heading for recent events** (default "Recent *Events.*") when the tickets show the latest past events. Content saved before the field existed gets the default. `featuredEvents()` returns `{ events, recent }`, and `withEvents()` swaps the heading.
- **One `h1` per page.** Event and album pages had two (the banner and the title). `PageBanner` takes `pageHeading={false}` there: the headline becomes a `<p>` with the same classes, plus a screen-reader copy. The title is the only `h1`. Banners were compared before and after at 1440 and 375 px, and were pixel-identical. Every public page is now tested for exactly one visible `h1`.
- **Content Security Policy** (production only, `next.config.ts`): `default-src 'self'`, no `unsafe-eval`, `frame-src` for the Google map, `frame-ancestors 'none'`, `object-src 'none'`, `form-action 'self'`. `'unsafe-inline'` remains for scripts and styles, which Next.js needs without nonces. The tests found that Zod probes `new Function` in the forms. `src/lib/validators/zod.ts` sets `jitless`, so the Contact, PGDA and Careers forms break no rule.

### Production preparation (`adclub-madras-backend/deploy/`)

- `env/backend.env.example` and `env/frontend.env.example` hold placeholders only; no credential was invented.
- `systemd/adclub-api.service` runs uvicorn on 127.0.0.1:8000 with `--workers 2 --timeout-keep-alive 75 --proxy-headers --forwarded-allow-ips 127.0.0.1`. `systemd/adclub-web.service` runs `next start` on 127.0.0.1:3000.
- `nginx/adclubmadras.conf`:
  - HTTP→HTTPS and www→bare domain redirects; TLS 1.2/1.3; HSTS for two years, without preload.
  - **`X-Forwarded-For` is overwritten** with `$remote_addr`.
  - `/api/v1/` goes straight to uvicorn (upstream keep-alive 60 s, below 75 s); `/api/revalidate` is blocked from outside.
  - Immutable cache for `/_next/static/`; health checks are local only; 25 MB body limit; 120 s proxy timeouts.
  - **Not executed locally** (no nginx): run `nginx -t` on the server.
- `scripts/create_app_user.py` makes the limited account:
  - SELECT/INSERT/UPDATE/DELETE on content tables;
  - SELECT only on roles, permissions, role_permissions and alembic_version;
  - SELECT and INSERT only on audit_logs;
  - `LOCK TABLES` on the database, because account changes lock the Super Admin role row with `SELECT … FOR UPDATE`, which MySQL allows only with UPDATE, DELETE or LOCK TABLES.

  Run it again after a migration adds a table.
- `scripts/backup.py`:
  - `create` writes `database.sql.gz` (consistent mysqldump; credentials in a temporary 0600 option file), `media.tar.gz` and `manifest.json` (row counts, file sizes and SHA-256).
  - `verify` restores into `<DB_NAME>_restore_check` and a scratch folder, compares them with the manifest, and always removes both.
  - `backup/adclub-backup.timer` runs it daily at 02:00 and keeps 14 days.
- **Health checks:** `/api/v1/health` and `/api/v1/health/database`.
- **Super Admin:** `scripts/create_super_admin.py` on the server.

### Verification

| Check | Result |
|---|---|
| Backend tests | 488 passed (one new: the recent-events heading) |
| TypeScript, ESLint | 0 errors; the same 5 warnings |
| Playwright public, 6 projects | 255 passed, 93 skipped by design, 0 failed |
| Playwright admin, API as the limited DB account | 54 passed, 0 failed |
| Production build, empty cache, CMS on | 192 pages (test environment, and real `.env.local` against the test API) |
| Backup and isolated restore | 116 s and 137 s; 15 tables, 11,973 rows, 6,187 files matched |
| Alembic on an empty isolated DB | upgrade, check, downgrade base, upgrade, seed_roles: all exit 0 |
| Forwarded address | Trusted from the local proxy only; a header sent straight to Next.js is passed on, so Next.js must stay on 127.0.0.1 behind nginx |
| Dependencies | `pip check` clean; `npm audit --omit=dev` 0; one low (`minimatch`) in dev tools |

**Defects fixed:**
- **D3:** the CSP blocked the forms' Zod probe.
- **D4:** adding an account failed under the limited DB account.

**Test fixes:**
- The album test counted the gallery page that Next.js keeps hidden after a client-side navigation. It now counts visible headings.

### Git review (details in `handover/RELEASE-REVIEW.md`)

- **Ignored files:**
  - Secrets, `.env*` (except the examples), uploads, backups, dumps, coverage and Playwright sessions and reports are ignored.
  - The backend `.gitignore` gained `.env.*`, `backups/`, `*.sql`, `*.sql.gz`, `*.cnf`, `.coverage` and `htmlcov/`.
  - No secret is tracked.
- **Large files:**
  - The frontend tracks 719 MB under `public/`; `.git` is 672 MB. The largest files are MADDYS 2021 JPEGs of up to 15 MB.
  - Leave this for a later cleanup; do not rewrite history in this release.
- **Tooling:** `.agents/skills` and `.claude/skills` (1,647 files) are developer tooling.
- **Migrations:** one line, head `e8b2d4f7a1c3`.
- **Commits:** the developer's "testing 21-12" commit was reviewed: no secrets, dumps or sessions in it. It also includes `e2e/vis.mjs`, a temporary helper now deleted in the working tree. Recommended: one backend commit (D4 fix and docs) and one frontend commit (README, helper removal), then tag `v1.0.0` after sign-off, **after approval**.

### Remaining production blockers

| # | Blocker | Owner |
|---|---|---|
| 1 | Domain (`SITE_URL`, `FRONTEND_ORIGIN`, nginx `server_name`) and a server | Club |
| 2 | Production Super Admin address and staff list (B1) | Club |
| 3 | Server setup by `DEPLOYMENT.md`: secrets, `adclub_app`, media folder, content move (restore of a development backup recommended), TLS certificate, `nginx -t`, clean build, backup timer and off-server copies | Developer, after 1 and 2 |
| 4 | SMTP and alert recipients. Optional for launch; staff check Enquiries until then | Club |
| 5 | Approvals: Recent Events, its introduction text, gallery period (B5), PGDA copy, About heading, colour contrast, share image, social URLs, Maddy's 2025 PDF | Club |
| 6 | Client UAT and sign-off | Club |
| 7 | Release commits, tag and deployment | Developer, after approval |

**Changed files:**
- **Backend:**
  - `app/modules/content/homepage.py`, `fields.py` (hint), `scripts/homepage_content.py`, `tests/test_homepage.py`.
  - New: `scripts/create_app_user.py`, `scripts/backup.py`, `deploy/`, `docs/DEPLOYMENT.md`, `docs/BACKUP_AND_RECOVERY.md`.
  - `scripts/e2e_environment.py` (limited account and its checks), `.gitignore`.
- **Frontend:**
  - `PageBanner.tsx`, the event and album pages, `events.service.ts`, `homepage.service.ts`, `lib/cms/homepage.ts`, `types/homepage.ts`, `data/homepage.ts`.
  - `next.config.ts`; `src/lib/validators/` (new `zod.ts`).
  - `e2e/`: new `public/csp.spec.ts` and `admin/csp.spec.ts`; `support/public.ts`, `public/details.spec.ts`, `public/upcoming-events.spec.ts`, `admin/cms.spec.ts`, `admin/media.spec.ts` and `run.mjs`.

## 14. Earlier change: staging deployment preparation (22 Dec 2026)

**Not deployed.** The deployment waits for the server details listed in `docs/STAGING_DEPLOYMENT.md`, section 10. No credentials were invented. No feature or design changed.

- **Release:** backend `7d79278` and frontend `1423aab` ("final"), both clean and the same as origin/main.
- **New files:**
  - `docs/STAGING_DEPLOYMENT.md`: the plan for items 1 to 10, including content transfer, Super Admin, page refreshes, smoke tests, rollback, and what is needed from the club and host.
  - `deploy/nginx/adclubmadras-staging.conf`: the production file plus a staging password, noindex and a short HSTS.
  - `scripts/smoke_test.py`: about 40 read-only checks from outside the server.
- **Defect found and fixed (D5):** both nginx files failed `nginx -t` on nginx 1.24, the Ubuntu 24.04 version, with `unknown directive "http2"`. They now set `http2` on the `listen` line.
- **Guide fix:** `DEPLOYMENT.md` section 7 ran `nginx -t` before the certificate existed. It now issues the certificate first, then moves renewal to the webroot.
- **Tested in Docker** with nginx 1.24 and 1.27, in front of a production build and the API with `APP_ENV=production`:
  - `nginx -t` passed for both files on both versions.
  - The smoke test passed every check through both files.
  - A forged `X-Forwarded-For` was replaced by the real address.
  - Admin login, the dashboard and logout worked behind the staging password, with a `Secure` cookie.
  - The page-refresh hook answered 200 with the right secret and 401 with a wrong one.
- **Uncommitted:**
  - Changed: `deploy/nginx/adclubmadras.conf` and `docs/DEPLOYMENT.md`.
  - New: the three files above.

## 15. Earlier change: native VPS deployment with PM2 (22 Dec 2026)

**Not deployed, tagged, committed or pushed.** The application code and UI are unchanged.

The deployment is native on Ubuntu 24.04, with no Docker or Docker Compose anywhere. The API
runs in a Python virtual environment under uvicorn, the website runs under Node.js, PM2 runs
both, and MySQL, nginx with certbot, and `/srv/adclub/media` complete the stack.

- **Docker:** no deployment file or step needed Docker. It had only supplied nginx binaries for the local nginx test on 22 Dec (section 14). The guides now say so, and that test's results are kept.
- **New `deploy/pm2/ecosystem.config.js`** defines `adclub-api` (`.venv/bin/python -m uvicorn`, 2 workers, keep-alive 75 s, proxy headers trusted from 127.0.0.1 only) and `adclub-web` (`next start`). Both bind to 127.0.0.1.
  - It reads `/etc/adclub/api.env` and `web.env` literally, and refuses to start while a `<…>` placeholder is left.
  - Optional `ADCLUB_*` overrides allow a staging copy on the same server.
- **Removed:** `deploy/systemd/adclub-api.service` and `adclub-web.service`. The backup stays a systemd timer.
- **Guides updated:**
  - `DEPLOYMENT.md`: the stack, packages, section 6 rewritten for PM2 (start order, `pm2 save`/`startup`, `.pm2` mode 700, log rotation), checks, update, rollback and monitoring.
  - `BACKUP_AND_RECOVERY.md`: restore steps use `pm2 stop`/`start`.
  - `STAGING_DEPLOYMENT.md`: sections 1, 3, 6 and 9, plus a new section 11 with 19 checks that need the VPS.
  - `qa-reports/PRODUCTION-READINESS.md`: B2 and B9.
- **Unchanged:** secure cookies, the CSRF Origin check, the CSP, the trusted-proxy rule, migrations, backup and restore.
- **Tested locally with PM2 6, without nginx:**
  - Both processes ran `online`, bound to 127.0.0.1 only, and came back `online` after `startOrReload --update-env`.
  - The env reader kept comma lists whole and refused a leftover placeholder.
  - The API ran in production mode: `/docs` answered 404.
  - A login from a foreign `Origin` was refused with 403. With the site's `Origin` it returned 200, with a `Secure; HttpOnly; SameSite=Lax` cookie.
  - A forwarded address sent from 127.0.0.1 was logged as the real one.
  - The CSP header was present, and a media file was served from `MEDIA_ROOT`.
  - The refresh hook answered 200 with the right secret and 401 with a wrong one, and the API's own refresh call was confirmed by the website.
- **Windows-only adjustment:** the local run used `python.exe` in a scratch copy of the PM2 file. Ubuntu runs the file unchanged.
- **Uncommitted:**
  - New: `deploy/pm2/` and the three section 14 files.
  - Deleted: `deploy/systemd/`.
  - Changed: `deploy/nginx/adclubmadras.conf`, `docs/DEPLOYMENT.md`, `docs/BACKUP_AND_RECOVERY.md` and this file.

## 16. Earlier change: form submissions and email to staff (22 Dec 2026)

**State:** all three forms save to MySQL and show under Admin → Enquiries, as before. Each
new enquiry is now emailed with its details to the recipients of its form. Delivery is tracked
on the enquiry and retried. Real delivery waits for the club's mail server (D1 and D2):
none was invented. Nothing was committed or deployed.

**Already working, checked and kept:**
- The Contact, PGDA and Careers (Post a Job) forms post to `/api/v1/enquiries/contact`, `/pgda` and `/job`.
- Validation, the hidden trap field, the 2-second minimum and the limits (20 per address per hour, 3 per person per day) are unchanged.
- Repeated identical submissions are stored once.
- Spam is kept but marked as spam.
- The success and error messages on the forms are unchanged.
- The Careers approval workflow is unchanged. A submitted job is published only after a draft listing is made from it and approved.

**Changed (backend):**
- `notify.py`:
  - The email now carries the details: name or company, email, phone, PGDA profile or job title, the message or job details, the time received in IST, and a link to the admin. Reply-To is the sender.
  - Recipients: `ENQUIRY_NOTIFY_EMAILS_CONTACT`, `_PGDA` and `_JOB`. A form whose own list is empty uses `ENQUIRY_NOTIFY_EMAILS`.
  - `SMTP_SSL=true` supports port 465.
  - Line breaks are stripped from the headers.
- **Tracking:** new columns `notify_status` (pending, sending, sent, failed, off), `notify_attempts`, `notify_error` and `notify_attempted_at`, added by migration `f4a7c2e9b1d5`. The enquiry is committed before the email is tried, and the email runs after the answer to the visitor.
- **Never twice:** an attempt first claims the row (pending or failed to sending) in one UPDATE. A second attempt at the same moment finds nothing to send.
- **Retries:** new `scripts/retry_notifications.py`, run every 15 minutes by PM2 (`adclub-notify-retry`), 5 attempts at most. An attempt cut short is retried after 15 minutes. `--list` shows what is due.
- **Admin:** the enquiry list returns the three status fields. The enquiry window shows an "Email alert" line: Sent, Not sent with the mail server's reason, or email is not set up.
- **Enquiry search (D6):** digits are matched against phone numbers only when the search holds no letters. Before this, searching an email address also matched any phone number that contained its digits. This made the browser test "robots are kept but marked as spam" fail now and then. Covered by a unit test.
- **Defect found and fixed during testing (D7):** run on its own, the retry script could not save the outcome after sending, because not every table was loaded. The email would have been sent a second time 15 minutes later. It now loads every table, and a test runs it in a separate process.
- **Privacy:** these emails put personal details into the recipients' mailboxes, as requested. The earlier test that asserted "no personal details" was replaced by tests of the new content. `DEPLOYMENT.md` advises club addresses and TLS only.

**Changed (frontend):** only the admin enquiry window, with one new "Email alert" line in the existing list style. The `EnquiryItem` type gained the three fields. The public forms are unchanged.

**Tests:**
- **Backend:** 26 files, 5 shards. 501 passed and 1 failed. The failure is `test_homepage.py::test_upcoming_events_has_a_heading_for_recent_events`, caused by an uncommitted change made outside this task: in `app/modules/content/homepage.py`, the recent-events heading default was changed to "Upcoming *Events.*" and its label to "Heading for upcoming events". It is left as found, for the developer to confirm.
- **New `tests/test_enquiry_emails.py`:** 15 tests. They cover the details in the email, the recipients per form, that the job approval still waits, a recorded failure retried once, the attempt limit, interrupted and in-progress attempts, duplicate submissions, email turned off, spam, SSL, header injection, the admin fields, the retry command, and the retry running in its own process.
- **Migration:** on a new database, upgrade, check, downgrade, upgrade and check each exited 0. Applied to the development and e2e databases.
- **Browser, end to end:**
  - The setup:
    - the API ran under the limited `e2e_app` account;
    - a real SMTP exchange went to a local capture server (127.0.0.1:2526, with login);
    - each form had its own recipient list.
  - `e2e/admin/enquiries.spec.ts` with setup: 10 passed. It fills the Contact, PGDA and Careers forms in the browser, finds each enquiry in the admin, and runs the job approval and rejection.
  - Captured emails:
    - Contact went to office@, PGDA to pgda@, and both jobs to careers@, each once, with the details and Reply-To.
    - The four spam enquiries were not emailed.
  - Outage:
    - With the mail server stopped, the enquiry was saved with `failed` and the server's reason.
    - Once the server was back, the retry sent it once (`sent`). A second retry sent nothing.
    - The admin window showed "Email alert: Sent …".
- **Frontend:** `tsc` and ESLint report 0 errors.
- **Not yet tested:** delivery to a real mailbox through the club's mail server. It needs D1 and D2 (`STAGING_DEPLOYMENT.md`, section 11, checks 20 and 21).

**Uncommitted:**
- **Backend:**
  - `app/core/config.py`, `app/modules/enquiries/{model,notify,service,router,schemas}.py`;
  - new migration `f4a7c2e9b1d5`;
  - new `scripts/retry_notifications.py`;
  - `deploy/pm2/ecosystem.config.js`, `deploy/env/backend.env.example`, `.env.example`;
  - tests (`test_enquiry_emails.py` new; `test_contact_enquiries.py`, `test_enquiries.py`);
  - docs.
- **Frontend:** `EnquiryDetails.tsx`, `types/admin.ts`, a comment in `e2e/run.mjs`, and the earlier PGDA focus-ring fix in `EnquiryForm.tsx`.

## 17. Earlier change: final enquiry and SMTP validation (22 Dec 2026)

**Result:** development is complete for the forms and email. Every automated check passes.
Real delivery to a club mailbox waits for the club's mail server, recipients and mail domains
(D1 to D3). No credentials were invented, and no email went to a real recipient. Nothing was
committed or deployed.

**1–2. Failing homepage test (investigated, behaviour restored):**
- **Cause:** `test_upcoming_events_has_a_heading_for_recent_events` failed because of an uncommitted edit to `app/modules/content/homepage.py` made outside these tasks on 22 Dec at 11:51. It changed the default of the "recent events" heading to "Upcoming *Events.*" and its label to "Heading for upcoming events".
- **Impact on the site:** the published homepage section has no saved recent heading, so the default is shown. While only past events are shown, the homepage would have read "Upcoming Events" over past events. That is against the approved rule: "Upcoming Events" when an event is coming up or on, "Recent Events" for past events.
- **Fix:** the file was restored to the committed version. The test was not changed. The homepage again reads "Recent Events." over past events, and the browser check passed.
- **Backup of the edit:** `C:/Users/Lap1623/AppData/Local/Temp/claude/s/141978100085/scratchpad/homepage-uncommitted.patch`. To show different wording, editors change "Heading for recent events" in the CMS. No code change is needed.

**4. Migration `f4a7c2e9b1d5`:**
- On a new database: `upgrade head`, `check` ("No new upgrade operations detected"), `downgrade base`, `upgrade head` and `check` each exited 0.
- The columns are `notify_status` VARCHAR(10) NULL, `notify_attempts` SMALLINT NOT NULL DEFAULT 0, `notify_error` VARCHAR(255) NOT NULL DEFAULT '' and `notify_attempted_at` DATETIME NULL, with index `ix_enquiries_notify_status`.
- The development database is at head `f4a7c2e9b1d5`, the only head.
- The limited account (`e2e_app`) read and wrote the new columns during the browser run.

**5. SMTP settings and retry job:**
- The settings are `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS` and `SMTP_SSL`, plus the recipient lists `ENQUIRY_NOTIFY_EMAILS[_CONTACT|_PGDA|_JOB]` and the new `ENQUIRY_NOTIFY_ALLOWED_DOMAINS`.
- They are documented in `.env.example`, `deploy/env/backend.env.example` and `DEPLOYMENT.md`.
- PM2 `adclub-notify-retry` runs `python -m scripts.retry_notifications` with `cron_restart */15 * * * *` and `autorestart false`, from `backend/` with `api.env`. Its definition was loaded from `ecosystem.config.js` and checked.

**6. Duplicates and recovery (tests):**
- Four workers sending the same enquiry at once delivered exactly one email.
- A crash mid-send, after the enquiry was claimed and before the result was saved:
  - The enquiry stays blocked while the attempt may still be running.
  - After 15 minutes it is marked "The attempt was interrupted", and the next retry sends it once.
- Identical submissions are stored once and emailed once.
- Retries stop after 5 attempts.

**7. Errors expose nothing sensitive (fixed):**
- The failure reason stored and shown to staff is now a fixed sentence per error kind, for example "The mail server refused the sign-in (code 535). Check SMTP_USERNAME and SMTP_PASSWORD." Before, it repeated the mail server's own text, which can name accounts, hosts or addresses.
- The log carries the same sentence, plus the enquiry number.
- Tests confirm that no password, account, host, IP address, recipient or sender detail appears in the stored reason or the log.
- Start-up errors in the settings now hide all values (`hide_input_in_errors`). Before, a pydantic error could print part of the raw settings, which could include a password. This is covered by a test.

**8. Club addresses and TLS only (new rules):**
- **Approved domains:** with a mail server and any recipient set, `ENQUIRY_NOTIFY_ALLOWED_DOMAINS` is required, and every recipient must be a plain address at one of those domains. Otherwise the API refuses to start and names the address.
- **TLS:** STARTTLS or SSL must be on, and the certificate and host name are now verified. Python's `smtplib` does not verify them by default. A server that does not offer STARTTLS gets nothing.
- **Local relay:** only a relay on 127.0.0.1 may skip TLS, and never in production.
- **Checked again at send time:** a setting changed while the API runs cannot get round the rules. The email is recorded as off.
- **Tests:** 9 settings tests, plus a live start-up check with a `gmail.com` recipient and with TLS off, which was refused both times.

**9. Regression:**

| Check | Result |
|---|---|
| Backend pytest, 26 files in 5 shards | **523 passed, 0 failed** (74 + 184 + 113 + 61 + 91) |
| `tests/test_enquiry_emails.py` | 36 tests, all passed |
| TypeScript `tsc --noEmit` | 0 errors |
| ESLint | 0 errors, 5 warnings (the same as before) |
| Production build from an empty `.next` | exit 0, 192 pages |

**10. The three forms in the browser:**
- **Setup:** a clean production build. The API ran under the limited `e2e_app` account, with SMTP to a local capture server, approved domain `example.org`, and a list per form.
  - Contact went to `office@`, PGDA to `pgda@`, and Careers to `careers@example.org`.
- `e2e/admin/enquiries.spec.ts` with setup: **10 passed**. It covers:
  - the Contact, PGDA and Careers forms, filled in the browser, with their success messages;
  - each enquiry in Admin → Enquiries under its form;
  - spam handling;
  - the job draft, approval and rejection.
- **Emails captured:** 5, each once, to the right list, with the details and Reply-To. Contact ×2 went to office@, PGDA to pgda@, and Careers ×2 to careers@. The 4 spam submissions were not emailed. Every row reads `sent`, attempt 1.
- **Homepage and public pages (desktop Chromium):** **29 passed**, from the upcoming-events, CSP and page specs.

**Pending configuration (club):**
- **D1:** SMTP host, port, user, password and from-address.
- **D2:** the recipients for each form.
- **D3:** the club's mail domains, and confirmation that the server supports TLS.
- **Then:** one real test per form, with approval to send to those addresses (`STAGING_DEPLOYMENT.md`, section 11, checks 20 and 21). Check SPF and DKIM for the from-domain with the mail provider.

**Uncommitted (in addition to section 16):**
- `app/core/config.py` (domain and TLS rules, hidden input in errors) and `app/modules/enquiries/notify.py` (verified TLS, fixed error sentences, check at send time);
- `tests/test_enquiry_emails.py`;
- `.env.example`, `deploy/env/backend.env.example` and `docs/DEPLOYMENT.md`;
- `qa-reports/PRODUCTION-READINESS.md` (B11) and `handover/PENDING-CLIENT-REQUIREMENTS.md` (new D3).
- `app/modules/content/homepage.py` is back at its committed version.

## 18. Earlier change: SMTP set-up in development (22 Dec 2026)

**State:**
- The development backend runs again with the mail server configured.
- No test email has been sent: the recipient lists are deliberately empty until approved test addresses are given.
- No database record or application code was changed, and nothing was committed.

**What happened:**
- The backend `.env` had been saved at 14:20 with only the mail settings, so the API could not load its database settings.
- When an edit to `notify.py` reloaded the API, it stopped. The site on port 3000 stopped answering with it.

**How it was rebuilt** (no value printed):
- **Development settings:** restored from VS Code's local history copy of 27 Nov. The database account was checked against `adclub_madras_db` first.
- **Added:** `FRONTEND_INTERNAL_URL=http://127.0.0.1:3000`, and `REVALIDATE_SECRET` copied from the frontend's `.env.local`. They match.
- **Kept:** the mail block, unchanged.
- **Backup:** the previous file is kept outside both repositories, in the session scratchpad. `.env` is still ignored by Git (`.gitignore:5`).
- **Check:** all 25 keys are read by `config.py`, the settings load, and the mail rules find no problem.

**Mail settings (development):**
- Server: `mail.ayatiworks.com:465`, `SMTP_SSL=true`, `SMTP_STARTTLS=false`.
- Approved domain: `ayatiworks.com`.
- Sender shown as **Ad Club Madras**, from the new `SMTP_FROM_NAME` setting (default "Ad Club Madras"), whatever name the account carries.
- A connection test, which sent nothing: TLS 1.3, the certificate for mail.ayatiworks.com verified (valid until 4 Mar 2027), and the sign-in accepted.

**Checks after the restart:**
- **API:** restarted by its own reloader in the developer's terminal. `/health` and `/health/database` both answered "healthy".
- **Alembic:** current and head are both `f4a7c2e9b1d5`.
- **Site on port 3000** (`CMS_ENABLED=true`, API at 127.0.0.1:8000):
  - `/`, `/about`, `/events`, `/gallery`, `/contact`, `/careers`, `/pgda/2026-2027` and `/login` answered 200.
  - `/admin/dashboard` redirected to sign-in without a session (307).
  - The homepage reads "Recent Events.".
- **Published content:** the API serves 9 published homepage sections, and the database holds 375 published sections.
- **Admin:** one active user, who is a Super Admin. `/auth/me` answers 401 without a session.
  - Signing in was not tried: it needs that person's password, and a failed attempt would write a login record.
- **Page refresh:** the hook answered 200 with the shared secret and 401 with a wrong one.

**Test fix:**
- With a mail server in `.env`, 9 email tests picked up the developer's settings: SSL on, and a real host.
- A new automatic fixture in `tests/conftest.py` now resets every mail setting to its built-in default for each test, so no test can reach a real mail server.
- Full backend suite: **524 passed, 0 failed** (74 + 185 + 113 + 61 + 91).

**Pending:**
- The approved test recipient addresses, which must be `@ayatiworks.com`.
- Then one real test per form: Contact, PGDA and Careers.

## 19. Earlier change: live SMTP test of all three forms (22 Dec 2026)

**Set-up:**
- Mail server: `mail.ayatiworks.com`, port 465, SSL.
  - Certificate checked: TLS 1.3, valid for that host until 4 Mar 2027.
  - Sign-in accepted. The check sent no mail.
- Recipients: every form sends to one approved `@ayatiworks.com` address.
  - The allowed domain is `ayatiworks.com`.
  - The sender is shown as "Ad Club Madras".
- The development API restarted at 14:38 and loaded these settings. The `.env` file was saved at 14:37.

**Test:** at 14:40 IST, one labelled enquiry was sent from each form on the local site.
- The forms were filled in a real browser.
- Senders used `@example.com` addresses. They appear only as Reply-To, and no mail goes to them.

| # | Form | Saved as | Email | Attempts | Error |
|---|------|----------|-------|----------|-------|
| 1 | Contact | new | sent | 1 | none |
| 2 | PGDA | new | sent | 1 | none |
| 3 | Careers | new, logo stored | sent | 1 | none |

**Email content:** each message was rebuilt from its saved enquiry and checked.
- **From:** "Ad Club Madras".
- **To:** only the approved address, one recipient.
- **Reply-To:** the person who filled in the form. For Careers, this is the posting email under the company name.
- **Subjects:**
  - "New Contact form message: SMTP TEST - Contact"
  - "New PGDA course enquiry: SMTP TEST - PGDA"
  - "New Job submission: SMTP Test (please ignore)"
- **Bodies** carry every submitted detail and the time received (IST). Each ends with a link to the admin area.
  - Contact includes the company and the message.
  - PGDA includes the profile.
  - Careers includes the job title, type, location, application email and description, and says the logo is in the admin area.

**Duplicates:**
- Each enquiry was attempted once.
- The retry job reports "No enquiry emails are due".
- Each send is claimed in the database before it goes out, so the retry job cannot send it a second time.

**Fix found by this test:**
- The opening line of the PGDA email read "A new pgda course enquiry".
- It now keeps the acronym: "A new PGDA course enquiry".
- Two test assertions were added.
- The enquiry tests pass: 106 passed.

**Admin CMS:**
- Without sign-in, the admin enquiries list answers 401.
- The three enquiries are in the database the admin area reads.
- The admin view itself still needs the Super Admin to sign in and look.

**Pending:**
- The user confirms that the three emails arrived in the approved inbox.
- The user checks the three enquiries, and the "Email alert: Sent" row, at `/admin/enquiries`.
- The three test enquiries are development data. They can be deleted or marked as spam in the admin area afterwards.

## 20. Earlier change: branded HTML email templates (22 Dec 2026)

**What changed:**
- Each staff alert is now `multipart/alternative`.
  - The plain-text part stays the fallback. It gains a "Status: Pending approval" line for Careers.
  - The branded HTML part comes second, so clients that can show it do.
- Unchanged: subject, From, To and Reply-To; TLS; claim-then-send; retries; delivery tracking; database schema; CMS; public forms.

**Files:**
- `app/modules/enquiries/email_templates/`:
  - `base.html`: header with logo, content area, footer;
  - `contact.html`, `pgda.html`, `job.html`: one per form.
- `app/modules/enquiries/email_html.py`: fills the templates and escapes every submitted value.
- `app/modules/enquiries/notify.py`:
  - `content_of(enquiry)` reads the stored values;
  - `compose()` adds the HTML part.
- Frontend `public/brand/adclub-logo-email.png`: a PNG of the existing logo, in its own black, rendered from `adclub-logo.svg` at 3×. Email clients do not show SVG.

**Design:**
- The website's own colours, changed at the user's request from the olive and cream in the brief:
  - yellow header (#FEC902) with the black logo, as in the site header;
  - cream page (#FBEDCE);
  - green footer (#0F6546) with the club name in yellow;
  - green links;
  - ivory (#FFFAE5) summary and notice boxes;
  - a yellow "Pending approval" badge.
- White content area, at most 600 px wide.
- Arial/Helvetica only; no web fonts.
- Each email shows:
  - a summary box with the reference number (the enquiry's id), the time received in IST, and for Careers a "Pending approval" badge;
  - a table of the submitted fields;
  - the message or job description, with its line breaks kept;
  - for Careers, a pending-approval note.
- No CMS button or link, removed at the user's request.
  - The email carries every submitted detail, and Reply answers the sender.
  - The CMS has no page for a single enquiry, so a link could only open the list.
  - The Careers note still says that approval happens in the CMS.
- Email addresses and phone numbers are links. Nothing else a visitor typed is.

**Compatibility:**
- Tables only, every one `role="presentation"`.
- Inline styles. The only `<style>` block is the phone layout, which stacks label over value below 620 px.
- Outlook gets its own conditional blocks: a fixed 600 px table and the Arial font.
- No scripts, web fonts, linked stylesheets, flex or grid.
- The logo URL and the site link on it are absolute, built from `FRONTEND_ORIGIN`. In production that is `https://www.adclubmadras.com`.
- The uploaded company logo is never linked: it is private, so the email only says it is in the CMS.

**Checked:**
- HTML and `.eml` were rendered for the three real test enquiries (#1 to #3) and for one made-up job full of special characters: `<script>`, `<img onerror>`, quotes, `&`, Tamil, ₹, emoji.
- All were viewed at 800 px and 375 px. Every special character showed as text and nothing ran.
- The email tests (`tests/test_enquiry_emails.py`) went from 37 to 45. They check:
  - the multipart order and the plain-text fallback;
  - each form's fields, and "Pending approval" on Careers only;
  - escaping;
  - that the logo file is not exposed;
  - absolute URLs, and no CMS link;
  - the email-client rules above.
- The existing content checks read the plain-text part, with the same assertions.
- Full backend suite: **532 passed, 0 failed** (74 + 193 + 113 + 61 + 91).
- Not checked: Outlook and the Gmail app themselves. No test email has been sent with the new templates.

**Note:** enquiries #4 (PGDA, 15:42 IST) and #5 (Contact, 15:54 IST) came from the site while this was being built.
- Each alert went to the approved address once.
- #4 used the old plain-text format. #5 used an earlier draft of the HTML design, with olive colours and a CMS button.

**Pending:**
- Approval to send three test emails with the new templates, one per form, to the approved address.
- Then a check in Outlook, Gmail and a phone.

## 21. Earlier change: logo embedded in the email, and a live test (22 Dec 2026)

**Logo by Content-ID:**
- The black PNG of the club logo is now sent inside each email: `app/modules/enquiries/email_templates/adclub-logo.png`, 408×180, shown at 170 px.
- The HTML shows it with `src="cid:adclub-logo@adclubmadras.com"`.
- The email's structure:
  - `multipart/alternative`
    - `text/plain`
    - `multipart/related`
      - `text/html`
      - `image/png` (inline)
- The email now loads nothing from a website: no logo URL and no localhost. The logo no longer links to the site either.
- The PNG added to the frontend's `public/brand/` in §20 was removed again, so the frontend has no change for the emails.
- Unchanged: the yellow, cream and green design; no CMS link; all submitted fields; the plain-text fallback; subject, Reply-To, recipients, TLS, retries and tracking.

**Tests:**
- The email tests check:
  - the new structure;
  - the logo's Content-ID, that it is inline, and that its bytes match the file;
  - that the only image source in all three forms is the `cid:` logo, with no `http` image and no localhost.
- Full backend suite: **532 passed, 0 failed** (74 + 193 + 113 + 61 + 91).

**Live test, 22 Dec 2026, 17:23–17:24 IST:**
- One "HTML TEST" enquiry was sent from each form on the local site, in a real browser.
- The first PGDA attempt typed into the page before it had finished loading, and sent nothing. The re-run waited for the page and went through.
- No form was changed.

| # | Form | Saved as | Email | Attempts | Error |
|---|------|----------|-------|----------|-------|
| 7 | Contact | new | sent | 1 | none |
| 8 | PGDA | new | sent | 1 | none |
| 9 | Careers | new, logo stored | sent | 1 | none |

**Checks on the three emails** (rebuilt from the saved enquiries):
- **To:** only the approved `@ayatiworks.com` address. **From:** "Ad Club Madras".
- **Reply-To:** the sender's `@example.com` address.
- **Subjects:**
  - "New Contact form message: HTML TEST - Contact"
  - "New PGDA course enquiry: HTML TEST - PGDA"
  - "New Job submission: HTML Test (please ignore)"
- **Logo:** in every email, 13,697 bytes, and it loads in the preview.
- **No external links or images** in any email.
- **Field alignment:** at 800 px, every label starts at 140 px and every value at 306 px. At 375 px, label and value stack at 32 px.
- **Layout:** 600 px wide on desktop, full width on a phone, with no sideways scrolling at either size.
- **Careers** shows "Pending approval".
- **Plain-text fallback:** has every field.
- **Duplicates:** the retry job reports "No enquiry emails are due".

**Genuine enquiries:**
- #4, #5 and #6 came from the site during this work.
- They are untouched: still new, each sent once.

**Pending:**
- The user confirms the three emails arrived and the logo shows in their inbox, including in Outlook and on a phone.
- The six test enquiries (#1 to #3 and #7 to #9) can be deleted or marked as spam in the CMS.

## 22. Earlier change: form and email integration finalised (22 Dec 2026)

**Inbox verification:** the user confirmed that the three "HTML TEST" emails from §21 arrived in the approved inbox. No further emails were sent.

**Test data removed:**
- Deleted: test enquiries #1, #2, #3, #7, #8 and #9, and their two private test logos (media 2066 and 2067, with their web and thumbnail files).
- How: through the application's own delete functions. The audit log has an `enquiry.deleted` or `media.deleted` entry for each, with no user, as for the import script.
- Backup: rows and files were saved outside Git first.
- Kept: genuine enquiries #4 (PGDA), #5 (Contact) and #6 (Contact). Each is still new, with its alert sent once.

**Secrets:**
- `.env` and `.env.local` are ignored, and no `.env` file is tracked in either repository.
- These values from `.env` are found in no tracked file, uncommitted file or commit in either repository: the database password, the revalidation secret, the SMTP username and password, and the sender and recipient addresses.
- Only the mail server's host name appears, in this document. It is not a credential.

**Final regression** (every exit code 0):
- Backend: **532 passed**, 0 failed.
- Alembic: one head, `f4a7c2e9b1d5`, no drift.
- TypeScript: no errors.
- ESLint: 0 errors, the same 5 warnings.
- Production build: 192 pages.

**Reports updated:**
- `qa-reports/FINAL-REGRESSION-REPORT.md` §9.
- `qa-reports/PRODUCTION-READINESS.md`: B11 and the checklist.

**Pending:**
- Approval to push the prepared commits.
- Production mail settings from the club (D1–D3).
- Deployment.

## 23. Latest change: website fixes from the owner's review (22 Dec 2026)

**1. PGDA buttons turned solid black on hover.**
- Affected: "Reserve Your Seat", the phone number, "Submit Enquiry", and the header's "Home" button.
- The hover filled them with ink, the same colour as their offset edge, so they read as one black block.
- They now stay yellow on hover and press toward their edge. Keyboard focus looks the same.
- Files: `pgdam/pgda-ui.tsx` (`OffsetButton`, yellow tone) and `pgdam/PgdaHeader.tsx`.

**2. About page: "GROWN STRONGER." missing until the page was reloaded.**
- Reproduced by arriving at About from another page of the site. Both words stayed below their masks.
- Cause: GSAP kept a `y` offset from an earlier run of the reveal. The words rose to `yPercent: 0`, but that offset still hid them.
- Fix: the reveal starts from `y: 0` as well, as the headline's rise in the same file already did (`useJourneyAnimation.ts`).
- Checked at 1440 px: in view after a direct load, after navigating from the homepage, Events, PGDA and Contact (each from the top and scrolled), and after going back to About.

**3. Homepage: "Recent Events" is now "Upcoming Events".**
- The owner asked for the homepage to say "Upcoming Events" even when the tickets show past events.
- The default of the CMS field "Heading for recent events" is now `Upcoming *Events.*` (`app/modules/content/homepage.py`). The stored content has no value of its own for it, so no CMS content was changed. Editors can still set another heading for past events.
- The frontend's fallback copy (`src/data/homepage.ts`) matches.
- Tests updated to the new requirement:
  - `tests/test_homepage.py`: the default;
  - `e2e/admin/cms.spec.ts`: the heading after the test event is removed;
  - `e2e/public/upcoming-events.spec.ts`: no longer requires the two headings to differ.

**Checks:**
- `tests/test_homepage.py`: 31 passed.
- TypeScript: no errors. ESLint on the changed files: 0 errors; one existing warning in `PgdamDesign.tsx`.
- Browser checks on the development site, at 1440 px, as above.
- The two changed Playwright specs have not been run: they need the e2e environment.

**Not committed.**
