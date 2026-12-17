"""Careers, Press Release and Headline: import, order, validation, publishing, permissions,
newsletter PDFs and website refresh."""

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.modules.content import site
from app.modules.content.model import ContentRevision
from app.modules.media.model import MediaAsset
from scripts.import_news import import_news
from scripts.importing import load_content
from tests.test_media import pdf


ADMIN = "/api/v1/admin/content/pages"
PUBLIC = "/api/v1/content"
JOB = {
    "company_name": "Brand Co", "location": "Chennai", "job_type": "Full Time", "posted_on": "2026-12-10",
    "description": "Write copy for brands people love.", "application_email": "jobs@brand.example",
    "website": "https://brand.example",
}


@pytest.fixture
def files(tmp_path):
    folder = tmp_path / "pdfs"
    folder.mkdir()
    (folder / "advertising-2026.pdf").write_bytes(pdf())
    return folder


@pytest.fixture
def imported(db, media_root, files):
    result = import_news(db, files)
    db.rollback()
    return result


@pytest.fixture
def signed_in(make_user, login):
    def sign_in(role):
        make_user(role, email=f"{role}@example.com")
        assert login(f"{role}@example.com").status_code == 200

    return sign_in


@pytest.fixture
def refreshed(monkeypatch):
    calls = []
    monkeypatch.setattr(site, "refresh", lambda page: calls.append(page.path) or True)
    return calls


def detail(client, slug, key) -> dict:
    return client.get(f"{ADMIN}/{slug}/sections/{key}").json()


def save(client, slug, key, **changes):
    now = detail(client, slug, key)
    return client.put(f"{ADMIN}/{slug}/sections/{key}", json={"version": now["version"], "data": {**now["data"], **changes}})


def act(client, slug, key, action, **body):
    return client.post(f"{ADMIN}/{slug}/sections/{key}/{action}", json={"version": detail(client, slug, key)["version"], **body})


def add(client, slug, collection, title, **fields):
    created = client.post(f"{ADMIN}/{slug}/collections/{collection}/records", json={"data": {"title": title}})
    assert created.status_code == 201, created.text
    key = created.json()["key"]
    if fields:
        answer = save(client, slug, key, **fields)
        assert answer.status_code == 200, answer.text
    return key


def public(client, slug, collection) -> list[dict]:
    return client.get(f"{PUBLIC}/{slug}").json()["collections"].get(collection, [])


def problems(answer) -> set[str]:
    assert answer.status_code == 422, answer.text
    return {error["path"][-1] for error in answer.json()["errors"]}


# --- Import ----------------------------------------------------------------

def test_import(client, imported):
    done, kept = imported
    expected = {f"{slug}/{key}" for slug in ("careers", "press", "headline") for key in load_content(slug)}
    assert set(done) == expected and kept == []

    careers = client.get(f"{PUBLIC}/careers").json()
    assert list(careers["sections"]) == ["intro", "jobs"] and careers["collections"].get("listings", []) == []
    assert careers["seo"]["title"] == "Careers & Job Opportunities"

    articles = public(client, "press", "articles")
    assert len(articles) == 58
    years = [a["year"] for a in articles]
    assert years == sorted(years, reverse=True)
    dated = [a["published_on"] for a in articles if a["published_on"]]
    assert dated == sorted(dated, reverse=True)
    assert all(a["link"].startswith("https://") for a in articles)

    issues = public(client, "headline", "issues")
    assert [(i["title"], i["issue_date"]) for i in issues] == [
        ("The Feature of Advertising", "2026-01-01"), ("Maddy’s 2025", "2025-12-01"),
    ]
    assert issues[1]["pdf"] is None
    answer = client.get(issues[0]["pdf"]["url"])
    assert answer.status_code == 200 and answer.content.startswith(b"%PDF-")


def test_import_again_keeps_every_admin_decision(client, db, imported, files, signed_in):
    signed_in("publisher")
    article = client.get(f"{ADMIN}/press/collections/articles").json()["records"][0]["key"]
    assert save(client, "press", "list", heading="*Press* Releases").status_code == 200
    assert save(client, "press", article, title="Edited title").status_code == 200
    count = lambda: (db.scalar(select(func.count(ContentRevision.id))), db.scalar(select(func.count(MediaAsset.id))))  # noqa: E731
    before = count()
    db.rollback()

    done, kept = import_news(db, files)

    assert done == [] and count() == before
    assert detail(client, "press", "list")["data"]["heading"] == "*Press* Releases"
    assert detail(client, "press", article)["data"]["title"] == "Edited title"


# --- Careers ---------------------------------------------------------------

def test_job_from_draft_to_public_and_back(client, imported, signed_in, refreshed):
    signed_in("publisher")
    key = add(client, "careers", "listings", "Copywriter")
    assert problems(act(client, "careers", key, "publish")) >= {"company_name", "location", "posted_on", "description", "application_email"}

    assert save(client, "careers", key, **JOB).status_code == 200
    assert public(client, "careers", "listings") == []  # a draft is not public
    assert act(client, "careers", key, "publish").status_code == 200
    assert refreshed == ["/careers"]
    [job] = public(client, "careers", "listings")
    assert (job["title"], job["company_name"], job["logo"]) == ("Copywriter", "Brand Co", None)

    older = add(client, "careers", "listings", "Art Director", **{**JOB, "posted_on": "2026-11-01"})
    assert act(client, "careers", older, "publish").status_code == 200
    assert [j["title"] for j in public(client, "careers", "listings")] == ["Copywriter", "Art Director"]

    assert act(client, "careers", key, "unpublish").status_code == 200
    assert [j["title"] for j in public(client, "careers", "listings")] == ["Art Director"]
    assert client.delete(f"{ADMIN}/careers/sections/{key}", params={"version": detail(client, "careers", key)["version"]}).status_code == 204


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("application_email", "jobs at brand"), ("website", "brand.example"), ("posted_on", "2026-02-30"),
        ("job_type", "Freelance"), ("title", "t" * 101), ("description", "d" * 601),
    ],
)
def test_job_rules(client, imported, signed_in, field, value):
    signed_in("editor")
    key = add(client, "careers", "listings", "Copywriter", **JOB)
    answer = save(client, "careers", key, **{field: value})
    if answer.status_code == 200:  # some rules apply when publishing
        signed_in("publisher")
        answer = act(client, "careers", key, "publish")
    assert field in problems(answer)


def test_roles(client, imported, signed_in):
    assert client.post(f"{ADMIN}/careers/collections/listings/records", json={"data": {"title": "x"}}).status_code == 401
    signed_in("editor")
    key = add(client, "careers", "listings", "Copywriter", **JOB)
    assert act(client, "careers", key, "publish").status_code == 403
    assert public(client, "careers", "listings") == []


# --- Press -----------------------------------------------------------------

def test_article_rules(client, imported, signed_in):
    signed_in("publisher")
    taken = public(client, "press", "articles")[0]["link"]
    key = add(client, "press", "articles", "A new article", publisher="The Hindu", link=taken, year="2026")
    assert "link" in problems(act(client, "press", key, "publish"))  # each article once
    assert "year" in problems(save(client, "press", key, link="https://news.example/a", published_on="2025-10-27", year="2026"))
    assert "link" in problems(save(client, "press", key, link="news.example/a"))
    assert save(client, "press", key, link="https://news.example/a", published_on="2025-10-27", year="2025").status_code == 200
    assert act(client, "press", key, "publish").status_code == 200
    assert "A new article" in {a["title"] for a in public(client, "press", "articles")}


# --- Headline --------------------------------------------------------------

def test_issue_needs_a_pdf_not_a_picture(client, imported, signed_in, tmp_path):
    signed_in("publisher")
    picture = tmp_path / "cover.png"
    Image.new("RGB", (20, 20), (200, 10, 10)).save(picture)
    uploaded = client.post("/api/v1/admin/media", files=[("files", ("cover.png", picture.read_bytes(), "image/png"))], data={"is_public": "true"})
    assert uploaded.status_code in (200, 201), uploaded.text
    image_id = uploaded.json()["uploaded"][0]["id"]
    key = add(client, "headline", "issues", "February issue", issue_date="2026-02-01")
    assert "pdf" in problems(save(client, "headline", key, pdf=image_id))
    assert act(client, "headline", key, "publish").status_code == 200
    assert public(client, "headline", "issues")[0]["title"] == "February issue"


# --- Garbled characters ----------------------------------------------------

def test_built_in_content_has_no_garbled_characters():
    from pathlib import Path

    from scripts.repair_import_text import repaired

    for path in Path("scripts").glob("*_content.json"):
        text = path.read_text(encoding="utf-8")
        assert repaired(text) == text, path.name


def test_garbled_import_is_repaired_but_edits_are_left_alone(client, db, imported, signed_in, monkeypatch):
    from contextlib import nullcontext

    from app.modules.content.model import ContentSection
    from scripts import repair_import_text
    from scripts.repair_import_text import plan, repaired

    assert repaired("2026\u00e2\u20ac\u201c27 \u00e2\u20ac\u02dcquoted\u00e2\u20ac\u2122") == "2026\u201327 \u2018quoted\u2019"
    signed_in("publisher")
    keys = [r["key"] for r in client.get(f"{ADMIN}/press/collections/articles").json()["records"]][:2]
    for key in keys:  # as an import with the wrong encoding would have left them
        row = db.scalar(select(ContentSection).where(ContentSection.page_slug == "press", ContentSection.section_key == key))
        revision = db.get(ContentRevision, row.published_revision_id)
        revision.data = {**revision.data, "title": "For 2026\u00e2\u20ac\u201c27"}
    db.commit()
    assert save(client, "press", keys[1], publisher="Edited").status_code == 200
    db.rollback()

    changes, left = plan(db)
    assert [key for _, key, *_ in changes] == [keys[0]] and left == [f"press/{keys[1]}"]
    monkeypatch.setattr("sys.argv", ["repair", "--apply"])
    monkeypatch.setattr(repair_import_text, "SessionLocal", lambda: nullcontext(db))
    repair_import_text.main()
    titles = {a["id"]: a["title"] for a in public(client, "press", "articles")}
    assert "For 2026\u201327" in titles.values()
    assert detail(client, "press", keys[1])["data"]["title"] == "For 2026\u00e2\u20ac\u201c27"
