from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from typing import Annotated

import pytest
from alembic import command
from PIL import Image
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from app.db.session import engine
from app.main import app
from app.modules.audit.model import AuditLog
from app.modules.auth.service import utc_now
from app.modules.content import service
from app.modules.content.fields import SectionContent, Text
from app.modules.content.model import ContentRevision, ContentSection
from app.modules.content.pages import PAGES
from app.modules.content.registry import Page, Section, register_page
from app.modules.media.model import MediaAsset
from tests.conftest import ORIGIN


PAGE = "/api/v1/admin/content/pages/sample"
HERO = f"{PAGE}/sections/hero"
LIST = f"{PAGE}/sections/highlights"
SEO = f"{PAGE}/sections/seo"
PUBLIC = "/api/v1/content/sample"


@pytest.fixture
def as_role(make_user, login):
    def sign_in(role):
        user = make_user(role, email=f"{role}@example.com")
        assert login(f"{role}@example.com").status_code == 200
        return user

    return sign_in


@pytest.fixture
def asset(db):
    """A library entry. No file is needed for these tests."""
    count = 0

    def make(kind="image", is_public=False) -> int:
        nonlocal count
        count += 1
        item = MediaAsset(
            public_id=f"{count:032x}", folder="2026/12", kind=kind, title=f"File {count}", alt="Stage lights",
            original_name="a.png", mime_type="image/png" if kind == "image" else "application/pdf", size_bytes=1,
            checksum=f"{count:064x}", width=100, height=50, web_width=80, web_height=40, web_size_bytes=1,
            is_public=is_public, created_at=utc_now(), updated_at=utc_now(),
        )
        db.add(item)
        db.commit()
        return item.id

    return make


def hero(**changes) -> dict:
    return {
        "heading": "Hello", "introduction": "", "image": None, "background": "ivory",
        "button_label": "", "button_link": "", **changes,
    }


def save(client, data, version, url=HERO):
    return client.put(url, json={"version": version, "data": data})


def publish(client, version, url=HERO):
    """Agrees to make private files public, as the admin does when asked."""
    response = client.post(f"{url}/publish", json={"version": version})
    if response.status_code == 428:
        agreed = [item["id"] for item in response.json()["private_media"]]
        response = client.post(f"{url}/publish", json={"version": version, "make_public": agreed})
    return response


def public(client) -> dict:
    response = client.get(PUBLIC)
    assert response.status_code == 200
    return response.json()


def actions(db) -> list[str]:
    db.rollback()
    return list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))


# --- Registry and editor data ----------------------------------------------

def test_pages_and_fields_are_described(client, as_role):
    as_role("editor")
    page = next(p for p in client.get("/api/v1/admin/content/pages").json() if p["slug"] == "sample")
    assert [(s["key"], s["status"], s["version"]) for s in page["sections"]] == [
        ("hero", "empty", 0), ("highlights", "empty", 0), ("seo", "empty", 0),
    ]
    detail = client.get(LIST)
    assert detail.headers["cache-control"] == "no-store"
    body = detail.json()
    items = body["fields"][1]
    assert (items["type"], items["max"], items["blank"]) == ("items", 6, {"title": "", "text": "", "image": None})
    assert [f["name"] for f in items["fields"]] == ["title", "text", "image"]
    assert body["data"] == {"heading": "", "highlights": [], "brochure": None, "numbered": False}


def test_badly_defined_pages_fail_at_startup():
    class Unmarked(SectionContent):
        title: str = ""

    class NoDefault(SectionContent):
        title: Annotated[str, Text("Title")]

    for model in (Unmarked, NoDefault):
        with pytest.raises(TypeError):
            register_page(Page("broken", "Broken", "", (Section("a", "A", "", model),)))
    with pytest.raises(ValueError):
        register_page(PAGES["sample"])
    assert "broken" not in PAGES


def test_unknown_addresses(client, as_role):
    as_role("publisher")
    for url in ("pages/nope", "pages/sample/sections/nope", "pages/sample/sections/hero/revisions/1", "pages/nope/preview"):
        assert client.get(f"/api/v1/admin/content/{url}").status_code == 404
    assert client.post(f"{PAGE}/publish", json={"versions": {"nope": 0}}).status_code == 404
    assert client.post(f"{HERO}/revisions/9/restore", json={"version": 0}).status_code == 404
    assert client.get("/api/v1/content/nope").status_code == 404


# --- The whole journey -----------------------------------------------------

def test_editing_to_publishing(client, as_role, asset, db):
    user = as_role("publisher")
    image = asset()
    assert public(client) == {"slug": "sample", "sections": {}, "collections": {}, "seo": None}

    saved = save(client, hero(image=image, introduction=" One\r\n\r\nTwo\x00 "), 0).json()
    assert (saved["status"], saved["version"], saved["revision"], saved["updated_by"]) == ("draft", 1, 1, "Test User")
    assert saved["data"]["introduction"] == "One\n\nTwo" and saved["media"][str(image)]["title"] == "File 1"
    assert public(client)["sections"] == {}

    live = publish(client, 1).json()
    assert (live["status"], live["version"], live["published_by"]) == ("published", 2, "Test User")
    shown = public(client)["sections"]["hero"]
    assert shown["heading"] == "Hello"
    assert shown["image"] == {
        "url": f"/api/v1/media/{1:032x}/web", "thumb": f"/api/v1/media/{1:032x}/thumb",
        "mime_type": "image/png", "width": 80, "height": 40, "alt": "Stage lights",
    }

    changed = save(client, hero(image=image, heading="SECRET DRAFT"), 2).json()
    assert (changed["status"], changed["revision"]) == ("changed", 2)
    assert "SECRET" not in client.get(PUBLIC).text
    preview = client.get(f"{PAGE}/preview").json()
    assert preview["sections"]["hero"]["heading"] == "SECRET DRAFT"
    assert preview["sections"]["hero"]["image"]["url"].startswith("/api/v1/admin/media/")

    publish(client, 3)
    assert public(client)["sections"]["hero"]["heading"] == "SECRET DRAFT"

    off = client.post(f"{HERO}/unpublish", json={"version": 4}).json()
    assert (off["status"], off["published_at"], off["data"]["heading"]) == ("draft", None, "SECRET DRAFT")
    assert public(client)["sections"] == {}

    assert actions(db) == [
        "content.draft_saved", "media.made_public", "content.published",
        "content.draft_saved", "content.published", "content.unpublished",
    ]
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "content.unpublished"))
    assert entry.user_id == user.id and entry.entity_type == "content_section"
    assert entry.changes == {"page": "sample", "section": "hero", "revision": 2}


def test_publish_and_unpublish_need_something_to_do(client, as_role, asset):
    as_role("publisher")
    assert publish(client, 0).status_code == 400
    assert client.post(f"{HERO}/unpublish", json={"version": 0}).status_code == 400
    save(client, hero(image=asset()), 0)
    publish(client, 1)
    assert publish(client, 2).status_code == 400


def test_saving_without_changes_adds_nothing(client, as_role, asset, db):
    as_role("publisher")
    data = hero(image=asset())
    save(client, data, 0)
    assert save(client, {**data, "heading": " Hello "}, 1).json()["version"] == 1
    publish(client, 1)
    save(client, {**data, "heading": "Other"}, 2)
    # Back to what is live: nothing is left to publish.
    assert save(client, data, 3).json()["status"] == "published"
    assert client.get(f"{HERO}/revisions").json()["total"] == 2


# --- Permissions and isolation ---------------------------------------------

def test_editors_save_but_cannot_publish(client, as_role, asset):
    as_role("editor")
    image = asset()
    assert save(client, hero(image=image), 0).status_code == 200
    assert publish(client, 1).status_code == 403
    assert client.post(f"{HERO}/unpublish", json={"version": 1}).status_code == 403
    assert client.post(f"{PAGE}/publish", json={"versions": {"hero": 1}}).status_code == 403
    assert client.get(f"{PAGE}/preview").status_code == 200
    assert client.get(HERO).json()["status"] == "draft"
    assert client.get(f"/api/v1/admin/media/{image}").json()["is_public"] is False


def test_drafts_never_reach_the_public(client, as_role, asset):
    as_role("editor")
    save(client, hero(heading="SECRET", image=asset()), 0)
    save(client, {"title": "SECRET", "description": "", "share_image": None, "hide_from_search": True}, 0, SEO)
    client.post("/api/v1/auth/logout")
    response = client.get(PUBLIC)
    assert response.json() == {"slug": "sample", "sections": {}, "collections": {}, "seo": None}
    for query in ("?drafts=true", "?preview=1", "?state=draft"):
        assert "SECRET" not in client.get(PUBLIC + query).text
    for path in ("", "/preview", "/sections/hero", "/sections/hero/revisions", "/sections/hero/revisions/1"):
        assert client.get(PAGE + path).status_code == 401


# --- Invalid content -------------------------------------------------------

def errors(response) -> dict:
    assert response.status_code == 422, response.text
    return {".".join(map(str, e["path"])): e["message"] for e in response.json()["errors"]}


def test_drafts_may_be_unfinished_but_not_wrong(client, as_role, asset):
    as_role("publisher")
    document = asset("document")
    assert errors(save(client, hero(heading="x" * 81), 0)) == {"heading": "Use at most 80 characters"}
    assert errors(save(client, hero(background="pink"), 0)) == {"background": "Choose one of the options"}
    assert errors(save(client, hero(extra=1), 0)) == {"extra": "This value is not accepted"}
    assert set(errors(save(client, hero(heading=None, image="x"), 0))) == {"heading", "image"}
    assert errors(save(client, hero(image=document), 0)) == {"image": "Choose an image"}
    assert "no longer" in errors(save(client, hero(image=999), 0))["image"]
    assert "image" in errors(save(client, hero(image=2**70), 0))
    rows = [{"title": "ok", "text": "", "image": None}, {"title": "", "text": "y" * 241, "image": None}]
    body = {"heading": "", "highlights": rows, "brochure": None, "numbered": False}
    assert errors(save(client, body, 0, LIST)) == {"highlights.1.text": "Use at most 240 characters"}
    assert errors(save(client, {**body, "highlights": rows[:1] * 7}, 0, LIST)) == {"highlights": "Use at most 6"}
    assert client.get(HERO).json()["version"] == 0

    assert save(client, hero(heading=""), 0).status_code == 200
    assert errors(publish(client, 1)) == {
        "heading": "Fill this in before publishing", "image": "Choose a file before publishing",
    }
    save(client, {**body, "highlights": [{"title": "", "text": "", "image": None}]}, 0, LIST)
    assert set(errors(publish(client, 1, LIST))) == {"heading", "highlights.0.title"}
    assert public(client)["sections"] == {}


@pytest.mark.parametrize(
    ("link", "ok"),
    [
        ("", True), ("/about", True), ("/", True), ("#top", True), ("https://example.com/a?b=c#d", True),
        ("mailto:a@example.com", True), ("tel:+91 44 1234", True),
        ("javascript:alert(1)", False), ("JaVaScRiPt:alert(1)", False), ("data:text/html,x", False),
        ("//evil.example", False), ("/\\evil.example", False), ("https://", False), ("about", False),
        ("https://a b", False), ("java\nscript:alert(1)", False), ("\x01javascript:alert(1)", False),
    ],
)
def test_links(client, as_role, link, ok):
    as_role("editor")
    assert save(client, hero(button_link=link), 0).status_code == (200 if ok else 422)


# --- Publishing a whole page -----------------------------------------------

def test_page_publish_is_all_or_nothing(client, as_role, asset):
    as_role("publisher")
    save(client, hero(image=asset()), 0)
    save(client, {"heading": "", "highlights": [], "brochure": None, "numbered": False}, 0, LIST)
    versions = {"hero": 1, "highlights": 1}
    found = errors(client.post(f"{PAGE}/publish", json={"versions": versions}))
    assert set(found) == {"highlights.heading", "highlights.highlights"}
    assert public(client)["sections"] == {}

    good = {"heading": "Why", "highlights": [{"title": "A", "text": "", "image": None}], "brochure": asset("document"), "numbered": True}
    save(client, good, 1, LIST)
    assert client.post(f"{PAGE}/publish", json={"versions": versions}).status_code == 409
    assert public(client)["sections"] == {}
    versions = {"hero": 1, "highlights": 2}
    private = client.post(f"{PAGE}/publish", json={"versions": versions}).json()["private_media"]
    assert len(private) == 2 and public(client)["sections"] == {}
    agreed = [item["id"] for item in private]
    body = client.post(f"{PAGE}/publish", json={"versions": versions, "make_public": agreed}).json()
    assert [s["status"] for s in body["sections"]] == ["published", "published", "empty"]
    shown = public(client)["sections"]["highlights"]
    assert shown["brochure"]["mime_type"] == "application/pdf" and shown["brochure"]["width"] is None


def test_seo(client, as_role, asset):
    as_role("publisher")
    save(client, {"title": "Ad Club", "description": "Since 1956", "share_image": asset(), "hide_from_search": False}, 0, SEO)
    publish(client, 1, SEO)
    body = public(client)
    assert body["sections"] == {} and body["seo"]["title"] == "Ad Club" and body["seo"]["share_image"]["url"]


@pytest.mark.usefixtures("media_root")
def test_publishing_a_webp_share_image(client, as_role):
    """A WebP from the library is published as WebP, with a JPEG for link previews."""
    as_role("publisher")
    out = BytesIO()
    Image.new("RGBA", (120, 63), (22, 137, 97, 200)).save(out, "WEBP")
    upload = client.post("/api/v1/admin/media", files=[("files", ("share.webp", out.getvalue(), "image/webp"))])
    media_id = upload.json()["uploaded"][0]["id"]
    save(client, {"title": "Ad Club", "description": "", "share_image": media_id, "hide_from_search": False}, 0, SEO)
    assert publish(client, 1, SEO).status_code == 200

    shown = public(client)["seo"]["share_image"]
    assert (shown["mime_type"], shown["width"], shown["height"]) == ("image/webp", 120, 63)
    client.post("/api/v1/auth/logout")
    assert client.get(shown["url"]).headers["content-type"] == "image/webp"
    share = client.get(shown["url"].replace("/web", "/share"))
    assert share.headers["content-type"] == "image/jpeg" and Image.open(BytesIO(share.content)).size == (120, 63)


# --- Revisions -------------------------------------------------------------

def test_history_and_restore(client, as_role, asset):
    as_role("publisher")
    image = asset()
    for i in range(12):
        save(client, hero(heading=f"Version {i + 1}", image=image), i)
    publish(client, 12)
    save(client, hero(heading="Version 13", image=image), 13)

    first = client.get(f"{HERO}/revisions").json()
    assert first["total"] == 13 and [r["number"] for r in first["items"]] == list(range(13, 3, -1))
    assert (first["items"][0]["is_draft"], first["items"][1]["is_published"]) == (True, True)
    assert len(client.get(f"{HERO}/revisions?page=2").json()["items"]) == 3
    assert client.get(f"{HERO}/revisions/2").json()["data"]["heading"] == "Version 2"

    restored = client.post(f"{HERO}/revisions/2/restore", json={"version": 14}).json()
    assert (restored["data"]["heading"], restored["revision"], restored["status"]) == ("Version 2", 14, "changed")
    assert public(client)["sections"]["hero"]["heading"] == "Version 12"
    assert client.get(f"{HERO}/revisions").json()["items"][0]["restored_from"] == 2
    # Restoring what is live drops the unpublished changes.
    back = client.post(f"{HERO}/revisions/12/restore", json={"version": 15}).json()
    assert (back["status"], back["revision"]) == ("published", 12)


def test_restoring_a_revision_whose_file_is_gone(client, as_role, asset):
    as_role("publisher")
    old, new = asset(), asset()
    save(client, hero(image=old), 0)
    save(client, hero(image=new), 1)
    assert client.delete(f"/api/v1/admin/media/{old}").status_code == 204
    restored = client.post(f"{HERO}/revisions/1/restore", json={"version": 2}).json()
    assert restored["data"]["image"] is None and restored["missing_media"] == 1


def test_content_survives_a_change_of_fields(client, as_role, asset, db):
    as_role("publisher")
    save(client, hero(image=asset()), 0)
    publish(client, 1)
    revision = db.scalar(select(ContentRevision))
    revision.data = {"heading": "Kept", "removed_field": "x", "background": "no-longer-offered"}
    db.commit()
    shown = client.get(HERO).json()
    # A value that breaks the current rules is kept and marked; a removed field is dropped.
    assert shown["data"] == hero(heading="Kept", background="no-longer-offered")
    assert [p["path"] for p in shown["problems"]] == [["background"]]
    assert client.get(PUBLIC).status_code == 503  # the site keeps its last copy


# --- Concurrent edits ------------------------------------------------------

def test_stale_changes_are_refused(client, as_role, asset):
    as_role("publisher")
    image = asset()
    save(client, hero(heading="First", image=image), 0)
    stale = save(client, hero(heading="Second", image=image), 0)
    assert stale.status_code == 409
    body = stale.json()
    assert (body["section"], body["updated_by"]) == ("hero", "Test User") and body["updated_at"].endswith("Z")
    assert publish(client, 0).status_code == 409
    assert client.post(f"{HERO}/unpublish", json={"version": 0}).status_code == 409
    assert client.post(f"{HERO}/revisions/1/restore", json={"version": 0}).status_code == 409
    assert client.get(HERO).json()["data"]["heading"] == "First"


@pytest.mark.parametrize("version", [0, 1])
def test_only_one_of_many_simultaneous_saves_wins(client, as_role, db, version):
    as_role("editor")
    if version:
        save(client, hero(heading="Start"), 0)
    cookies = dict(client.cookies)

    def attempt(i):
        with TestClient(app, headers=ORIGIN, cookies=cookies) as mine:
            return save(mine, hero(heading=f"Writer {i}"), version).status_code

    with ThreadPoolExecutor(8) as pool:
        codes = sorted(pool.map(attempt, range(8)))
    assert codes == [200] + [409] * 7
    db.rollback()
    assert db.scalar(select(ContentSection.version)) == version + 1
    assert len(list(db.scalars(select(ContentRevision)))) == version + 1


# --- Media -----------------------------------------------------------------

def test_media_in_use_is_protected(client, as_role, asset):
    as_role("publisher")
    live, draft = asset(), asset()
    save(client, hero(image=live), 0)
    publish(client, 1)
    save(client, hero(image=draft), 2)

    def usages(media_id):
        return client.get(f"/api/v1/admin/media/{media_id}").json()["usages"]

    assert usages(live) == [{"label": "Sample page", "name": "Hero (published)"}]
    assert usages(draft) == [{"label": "Sample page", "name": "Hero (draft)"}]
    for media_id in (live, draft):
        assert client.delete(f"/api/v1/admin/media/{media_id}").status_code == 409
    assert client.put(f"/api/v1/admin/media/{live}/visibility", json={"is_public": False}).status_code == 409

    publish(client, 3)
    assert usages(live) == [] and usages(draft) == [{"label": "Sample page", "name": "Hero (draft and published)"}]
    assert client.delete(f"/api/v1/admin/media/{live}").status_code == 204


def test_database_stops_a_delete_the_check_missed(client, as_role, asset, monkeypatch):
    as_role("publisher")
    image = asset()
    save(client, hero(image=image), 0)
    monkeypatch.setattr("app.modules.media.service.find_usages", lambda db, asset_id: [])
    assert client.delete(f"/api/v1/admin/media/{image}").status_code == 409


def test_failed_publish_changes_nothing(client, as_role, asset, db, monkeypatch):
    as_role("publisher")
    image = asset()
    save(client, hero(image=image), 0)

    def fail(*args, **kwargs):
        raise RuntimeError("stopped half way")

    monkeypatch.setattr(service, "_log", fail)
    with pytest.raises(RuntimeError):
        publish(client, 1)
    monkeypatch.undo()
    assert client.get(HERO).json()["status"] == "draft"
    assert client.get(f"/api/v1/admin/media/{image}").json()["is_public"] is False
    assert public(client)["sections"] == {} and actions(db) == ["content.draft_saved"]


def test_migration_reverses_cleanly(database, client, make_user, login):
    make_user("editor")
    login()
    save(client, hero(), 0)
    tables = {"content_sections", "content_revisions", "content_media"}
    command.downgrade(database, "276709e10774")
    assert not tables & set(inspect(engine).get_table_names())
    command.upgrade(database, "head")
    assert tables <= set(inspect(engine).get_table_names())
