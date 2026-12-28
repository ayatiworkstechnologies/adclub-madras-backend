import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO

import pytest
from PIL import Image
from pydantic import SecretStr, ValidationError
from sqlalchemy import func, select

from app.core.config import Settings, settings
from app.modules.audit.model import AuditLog
from app.modules.content import service, site
from app.modules.content.fields import Heading
from app.modules.content.model import ContentRevision, ContentSection
from app.modules.content.pages import PAGES
from app.modules.content.registry import ContentInvalid
from app.modules.media.model import MediaAsset
from scripts.homepage_content import HOMEPAGE
from scripts.import_homepage import import_homepage
from scripts.importing import ImportFailed, _pictures


PAGE = "/api/v1/admin/content/pages/homepage"
PUBLIC = "/api/v1/content/homepage"
SECRET = "s" * 40


@pytest.fixture
def images(tmp_path):
    """Small stand-ins for the website's images, each different."""
    folder = tmp_path / "images"
    for number, picture in enumerate(_pictures(list(HOMEPAGE.values()))):
        path = folder / picture.file
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (40 + number, 30), (number * 9, 80, 40, 200)).save(path, lossless=True)
    return folder


@pytest.fixture
def imported(db, media_root, images):
    import_homepage(db, images)
    db.rollback()


@pytest.fixture
def signed_in(make_user, login):
    def sign_in(role):
        make_user(role, email=f"{role}@example.com")
        assert login(f"{role}@example.com").status_code == 200

    return sign_in


@pytest.fixture
def website(monkeypatch):
    """A stand-in for the website's refresh address. `replies` holds the next statuses."""

    class Site:
        calls: list[tuple[str, str | None, dict]] = []
        replies: list[int] = []

    Site.calls, Site.replies = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            Site.calls.append((self.path, self.headers["Authorization"], body))
            status = Site.replies.pop(0) if Site.replies else 200
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "/elsewhere")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(settings, "FRONTEND_INTERNAL_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(settings, "REVALIDATE_SECRET", SecretStr(SECRET))
    yield Site
    server.shutdown()
    server.server_close()


def section(client, key) -> dict:
    return client.get(f"{PAGE}/sections/{key}").json()


def save(client, key, **changes):
    now = section(client, key)
    return client.put(
        f"{PAGE}/sections/{key}", json={"version": now["version"], "data": {**now["data"], **changes}}
    )


def act(client, key, action, **body):
    return client.post(f"{PAGE}/sections/{key}/{action}", json={"version": section(client, key)["version"], **body})


def png(color="red") -> bytes:
    out = BytesIO()
    Image.new("RGB", (50, 40), color).save(out, "PNG")
    return out.getvalue()


# --- Fields ----------------------------------------------------------------

@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("The *Heartbeat*\nof work", True),
        ("  The   *Big Day.* \n\n\n now ", True),
        ("", True),  # an unfinished draft
        ("No stars", False),
        ("One *star", False),
        ("*Two* and *two*", False),
        ("*DNA*.", False),
        ("un*der*line", False),
        ("* spaced *", False),
        ("**", False),
        ("*a\nb*", False),
        ("*a*\nb\nc", False),
        ("*This line is too long*", False),
        ("*Thirteen chars*", False),
    ],
)
def test_headings(value, ok):
    heading = Heading("Heading", lines=2, line_max=14)
    if ok:
        cleaned = heading.clean(value)
        assert "  " not in cleaned and "\n\n" not in cleaned
    else:
        with pytest.raises(Exception, match="stars|at most"):
            heading.clean(value)


def test_lists_have_a_minimum_when_publishing():
    heartbeat = PAGES["homepage"].section("heartbeat")
    data = {**heartbeat.blank(), "cards": [{"title": "A", "subtitle": "B", "icon": 1}]}
    assert heartbeat.validate(data)["cards"]
    with pytest.raises(ContentInvalid) as found:
        heartbeat.validate(data, publishing=True)
    assert dict(found.value.errors)[("cards",)] == "Add at least 3 before publishing"


def test_upcoming_events_has_a_heading_for_recent_events():
    section = PAGES["homepage"].section("upcoming-events")
    saved_earlier = {key: value for key, value in HOMEPAGE["upcoming-events"].items() if key != "recent_heading"}
    # Content saved before the field existed is still valid, and gets the default. The owner
    # asked on 22 Dec 2026 for the homepage to say "Upcoming Events" with past events too.
    assert section.validate(saved_earlier, publishing=True)["recent_heading"] == "Upcoming *Events.*"
    assert section.validate({**saved_earlier, "recent_heading": "Past *Events.*"})["recent_heading"] == "Past *Events.*"
    with pytest.raises(ContentInvalid):
        section.validate({**saved_earlier, "recent_heading": ""}, publishing=True)
    field = next(f for f in section.fields if f["name"] == "recent_heading")
    assert field["hint"].startswith("Shown when no event is coming up")


# --- Import ----------------------------------------------------------------

def test_import_publishes_the_built_in_content(client, db, media_root, images):
    done, kept = import_homepage(db, images)
    assert done == [s.key for s in PAGES["homepage"].sections] and kept == []

    body = client.get(PUBLIC).json()
    assert list(body["sections"]) == done[:-1] and body["seo"]["title"] == "Advertising Club Madras"
    hero = body["sections"]["hero"]
    assert hero["heading"] == HOMEPAGE["hero"]["heading"] and hero["collage"]["alt"].startswith("Collage of the Ripon")
    assert client.get(hero["collage"]["url"]).headers["content-type"] == "image/png"

    # The WebP became a PNG with exactly the same pixels.
    original = Image.open(images / "hero-collage.webp").convert("RGBA")
    stored = Image.open(BytesIO(client.get(hero["collage"]["url"]).content)).convert("RGBA")
    assert list(original.getdata()) == list(stored.getdata())

    # Events and photographs stay with their own collections.
    assert not {"events", "images", "photos"} & (body["sections"]["upcoming-events"].keys() | body["sections"]["gallery"].keys())
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.user_id.is_not(None))) == 0


def test_repeating_the_import_changes_nothing(client, db, imported, images):
    def state():
        db.rollback()
        return [
            db.scalar(select(func.count()).select_from(model)) for model in (ContentRevision, MediaAsset, AuditLog)
        ], list(db.execute(select(ContentSection.section_key, ContentSection.version).order_by(ContentSection.id)))

    before, page = state(), client.get(PUBLIC).json()
    done, kept = import_homepage(db, images)
    assert done == [] and set(kept) == set(HOMEPAGE)
    assert state() == before and client.get(PUBLIC).json() == page


def test_import_never_overwrites_an_edit(client, db, media_root, images, signed_in):
    signed_in("publisher")
    save(client, "gallery", heading="Our *Photos*")  # a draft, before the first import
    done, kept = import_homepage(db, images)
    assert kept == ["gallery"] and "gallery" not in done
    assert "gallery" not in client.get(PUBLIC).json()["sections"]

    save(client, "hero", description="Edited")
    act(client, "membership", "unpublish")
    db.rollback()
    assert import_homepage(db, images)[0] == []
    assert section(client, "hero")["data"]["description"] == "Edited"
    assert "membership" not in client.get(PUBLIC).json()["sections"]


def test_import_is_all_or_nothing(client, db, media_root, images, monkeypatch):
    (images / "maddys/pencil.webp").rename(images / "maddys/gone.webp")
    with pytest.raises(ImportFailed, match="pencil.webp"):
        import_homepage(db, images)
    assert db.scalar(select(func.count()).select_from(MediaAsset)) == 0
    (images / "maddys/gone.webp").rename(images / "maddys/pencil.webp")

    real, calls = service._log, []

    def fail_late(*args, **kwargs):
        calls.append(1)
        if len(calls) == 15:
            raise RuntimeError("stopped half way")
        real(*args, **kwargs)

    monkeypatch.setattr(service, "_log", fail_late)
    with pytest.raises(RuntimeError):
        import_homepage(db, images)
    db.rollback()
    assert client.get(PUBLIC).json()["sections"] == {}
    monkeypatch.undo()


def test_import_resumes_after_a_failure(client, db, media_root, images, monkeypatch):
    monkeypatch.setattr(service, "seed", lambda *args: (_ for _ in ()).throw(RuntimeError()))
    with pytest.raises(RuntimeError):
        import_homepage(db, images)
    monkeypatch.undo()
    db.rollback()
    assert len(import_homepage(db, images)[0]) == len(HOMEPAGE)
    assert db.scalar(select(func.count()).select_from(MediaAsset)) == 11


def test_import_does_not_expose_a_private_file(client, db, media_root, images, signed_in):
    signed_in("publisher")
    data = (images / "industry/inspire.png").read_bytes()
    client.post("/api/v1/admin/media", files={"files": ("Mine.png", data, "image/png")})
    assert db.scalar(select(MediaAsset.is_public)) is False
    db.rollback()
    with pytest.raises(ImportFailed, match="Mine"):
        import_homepage(db, images)
    db.rollback()
    assert client.get(PUBLIC).json()["sections"] == {}


# --- Editing ---------------------------------------------------------------

def test_editing_the_homepage(client, db, imported, signed_in):
    signed_in("publisher")
    save(client, "hero", heading="Still *Young*", description="SECRET DRAFT")
    assert "SECRET" not in client.get(PUBLIC).text
    assert client.get(f"{PAGE}/preview").json()["sections"]["hero"]["description"] == "SECRET DRAFT"
    assert act(client, "hero", "publish").json()["status"] == "published"
    assert client.get(PUBLIC).json()["sections"]["hero"]["heading"] == "Still *Young*"

    # An imported section can be taken back to its first version.
    assert act(client, "hero", "revisions/1/restore").json()["data"]["heading"] == HOMEPAGE["hero"]["heading"]
    assert client.get(PUBLIC).json()["sections"]["hero"]["heading"] == "Still *Young*"

    assert act(client, "hero", "unpublish").status_code == 200
    assert "hero" not in client.get(PUBLIC).json()["sections"]


def test_editors_cannot_publish_or_refresh(client, imported, signed_in, website):
    signed_in("editor")
    assert save(client, "hero", description="Mine").status_code == 200
    assert act(client, "hero", "publish").status_code == 403
    assert act(client, "hero", "unpublish").status_code == 403
    assert client.post(f"{PAGE}/refresh").status_code == 403
    assert website.calls == []


def test_private_files_need_confirmation(client, imported, signed_in, db):
    signed_in("publisher")
    new = client.post("/api/v1/admin/media", files={"files": ("New.png", png(), "image/png")})
    new = new.json()["uploaded"][0]["id"]
    save(client, "advertising-dna", photo=new)

    refused = act(client, "advertising-dna", "publish")
    assert refused.status_code == 428 and [f["id"] for f in refused.json()["private_media"]] == [new]
    version = section(client, "advertising-dna")["version"]
    by_page = client.post(f"{PAGE}/publish", json={"versions": {"advertising-dna": version}})
    assert by_page.status_code == 428
    assert act(client, "advertising-dna", "publish", make_public=[new + 1]).status_code == 428
    assert client.get(f"/api/v1/admin/media/{new}").json()["is_public"] is False
    assert section(client, "advertising-dna")["status"] == "changed"

    assert act(client, "advertising-dna", "publish", make_public=[new]).status_code == 200
    assert client.get(f"/api/v1/admin/media/{new}").json()["is_public"] is True
    assert client.delete(f"/api/v1/admin/media/{new}").status_code == 409


def test_broken_published_content_is_an_error_not_a_gap(client, db, imported):
    row = db.scalar(select(ContentSection).where(ContentSection.section_key == "hero"))
    db.get(ContentRevision, row.published_revision_id).data = {"heading": "Old shape"}
    db.commit()
    assert client.get(PUBLIC).status_code == 503


# --- Refreshing the website ------------------------------------------------

def test_publishing_refreshes_the_website(client, imported, signed_in, website):
    signed_in("publisher")
    save(client, "hero", description="One")
    assert website.calls == []  # drafts change nothing
    assert act(client, "hero", "publish").json()["site_refreshed"] is True
    assert act(client, "hero", "unpublish").json()["site_refreshed"] is True
    version = section(client, "hero")["version"]
    assert client.post(f"{PAGE}/publish", json={"versions": {"hero": version}}).json()["site_refreshed"] is True
    assert website.calls == [("/api/revalidate", f"Bearer {SECRET}", {"page": "homepage"})] * 3


def test_a_failed_refresh_is_reported_and_can_be_repeated(client, imported, signed_in, website, caplog, monkeypatch):
    signed_in("publisher")
    monkeypatch.setattr(site.logger, "disabled", False)  # the migrations' logging setup mutes it
    website.replies += [500]
    save(client, "hero", description="One")
    assert act(client, "hero", "publish").json()["site_refreshed"] is True  # the second attempt

    website.replies += [401, 302]
    save(client, "hero", description="Two")
    body = act(client, "hero", "publish").json()
    assert (body["status"], body["site_refreshed"]) == ("published", False)
    assert client.get(PUBLIC).json()["sections"]["hero"]["description"] == "Two"
    assert "did not refresh" in caplog.text and SECRET not in caplog.text
    assert all(path == "/api/revalidate" for path, _, _ in website.calls)

    assert client.post(f"{PAGE}/refresh").json() == {"site_refreshed": True}


def test_an_unreachable_website_does_not_stop_publishing(client, imported, signed_in, website, monkeypatch):
    signed_in("publisher")
    monkeypatch.setattr(settings, "FRONTEND_INTERNAL_URL", "http://127.0.0.1:1")
    save(client, "hero", description="One")
    assert act(client, "hero", "publish").json()["site_refreshed"] is False
    monkeypatch.setattr(settings, "REVALIDATE_SECRET", None)
    assert act(client, "hero", "unpublish").json()["site_refreshed"] is False


def test_the_secret_must_be_long():
    with pytest.raises(ValidationError, match="32 characters"):
        Settings(REVALIDATE_SECRET="short")


# --- Production ------------------------------------------------------------

PUBLIC_PAGES = {"homepage", "about", "events", "gallery", "membership", "pgda", "adtalks", "sparks", "workshops", "careers", "press", "headline", "settings", "legal"}


def test_sample_page_exists_in_development_only():
    code = "from app.modules.content.pages import PAGES; print(*PAGES)"
    for env, pages in (
        ("development", {*PUBLIC_PAGES, "sample"}),
        ("staging", PUBLIC_PAGES),
        ("production", PUBLIC_PAGES),
    ):
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=True,
            env={**os.environ, "APP_ENV": env, "SESSION_COOKIE_SECURE": "true"},
        )
        assert set(result.stdout.split()) == pages
