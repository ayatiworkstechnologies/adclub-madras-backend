"""The PGDA page and the pages of the other programmes. Records themselves are covered in
test_about.py; this is about their content."""

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.modules.content import site
from app.modules.content.model import ContentRevision
from app.modules.content.pages import PAGES
from app.modules.content.registry import ContentInvalid
from app.modules.media.model import MediaAsset
from scripts.import_pgda import import_pgda
from scripts.importing import _pictures
from scripts.pgda_content import PGDA


PAGE = "/api/v1/admin/content/pages/pgda"
PUBLIC = "/api/v1/content/pgda"
SECTIONS = ["hero", "stats", "about", "industry", "batch", "execution", "curriculum", "faculty", "audience", "admissions"]


@pytest.fixture
def images(tmp_path):
    folder = tmp_path / "images"
    for number, picture in enumerate(_pictures(list(PGDA.values()))):
        path = folder / picture.file
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (40 + number, 30), (number * 5, 80, 40)).save(path)
    return folder


@pytest.fixture
def imported(db, media_root, images):
    result = import_pgda(db, images)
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


def detail(client, key) -> dict:
    return client.get(f"{PAGE}/sections/{key}").json()


def save(client, key, **changes):
    now = detail(client, key)
    return client.put(f"{PAGE}/sections/{key}", json={"version": now["version"], "data": {**now["data"], **changes}})


def act(client, key, action, **body):
    return client.post(f"{PAGE}/sections/{key}/{action}", json={"version": detail(client, key)["version"], **body})


def add(client, collection, /, **data):
    return client.post(f"{PAGE}/collections/{collection}/records", json={"data": data})


def public(client) -> dict:
    return client.get(PUBLIC).json()


def titles(client, collection, field="title") -> list[str]:
    return [record[field] for record in public(client)["collections"].get(collection, [])]


def test_import(client, imported):
    done, kept = imported
    assert set(done) == PGDA.keys() and kept == []

    page = public(client)
    assert list(page["sections"]) == SECTIONS
    assert page["seo"]["title"].startswith("PGDA 2026–2027")
    assert {name: len(rows) for name, rows in page["collections"].items()} == {"highlights": 6, "modules": 12, "mentors": 16}

    module = page["collections"]["modules"][0]
    assert module["title"] == "Basics of Advertising" and len(module["topics"]) == 4
    mentor = page["collections"]["mentors"][0]
    assert mentor["name"] == "Jagannath Ramaswamy" and mentor["photo"]["alt"] == "Jagannath Ramaswamy"
    assert client.get(mentor["photo"]["url"]).status_code == 200


def test_import_again_keeps_every_admin_decision(client, db, imported, images, signed_in):
    signed_in("publisher")
    assert save(client, "mentors~arabbhi", name="Edited").status_code == 200
    assert act(client, "modules~production", "unpublish").status_code == 200
    assert act(client, "highlights~ad-club-madras-network", "unpublish").status_code == 200
    key = "highlights~ad-club-madras-network"
    assert client.delete(f"{PAGE}/sections/{key}", params={"version": detail(client, key)["version"]}).status_code == 204
    assert act(client, "audience", "unpublish").status_code == 200
    count = lambda: (db.scalar(select(func.count(ContentRevision.id))), db.scalar(select(func.count(MediaAsset.id))))  # noqa: E731
    before = count()
    db.rollback()

    done, kept = import_pgda(db, images)

    assert done == [] and len(kept) == len(PGDA) and count() == before
    assert detail(client, "mentors~arabbhi")["data"]["name"] == "Edited"
    page = public(client)
    assert "audience" not in page["sections"]
    assert len(page["collections"]["modules"]) == 11 and len(page["collections"]["highlights"]) == 5


def test_module_with_topics_from_draft_to_public(client, imported, signed_in, refreshed):
    signed_in("publisher")
    created = add(client, "modules", title="Media Law", text="What the law allows.")
    assert created.status_code == 201
    key = created.json()["key"]

    refused = act(client, key, "publish")
    assert refused.status_code == 422 and "Media Law" not in titles(client, "modules")

    topics = [{"text": "Copyright"}, {"text": "Claims"}, {"text": "Privacy"}]
    assert save(client, key, topics=topics).status_code == 200
    assert act(client, key, "publish").status_code == 200
    assert refreshed == ["/pgda/2026-2027"]
    assert [t["text"] for t in public(client)["collections"]["modules"][-1]["topics"]] == ["Copyright", "Claims", "Privacy"]

    # A new order of topics is a draft until it is published.
    assert save(client, key, topics=topics[::-1]).status_code == 200
    live = lambda: public(client)["collections"]["modules"][-1]["topics"][0]["text"]  # noqa: E731
    assert live() == "Copyright"
    assert act(client, key, "publish").status_code == 200 and live() == "Privacy"

    again = add(client, "modules", title="Media Law", text="x", topics=topics).json()["key"]
    assert act(client, again, "publish").status_code == 422  # the title is taken


def test_order_of_modules(client, imported, signed_in, refreshed):
    signed_in("publisher")
    url = f"{PAGE}/collections/modules"
    seen = [record["key"] for record in client.get(url).json()["records"]]
    order = [seen[-1], *seen[:-1]]
    assert client.put(f"{url}/order", json={"seen": seen, "order": order}).status_code == 200
    assert titles(client, "modules")[0] == "Basics of Advertising"
    assert client.post(f"{url}/order/publish", json={"seen": order}).status_code == 200
    assert titles(client, "modules")[0] == "Experiential Marketing"


def test_highlights_fill_one_row(client, imported, signed_in):
    signed_in("publisher")
    refused = add(client, "highlights", title="A seventh", text="x")
    assert refused.status_code == 422 and "at most 6" in refused.text


def test_mentor_without_a_photograph(client, imported, signed_in, refreshed):
    signed_in("publisher")
    key = add(client, "mentors", name="New Mentor", role="Editor", module="Writing").json()["key"]
    assert act(client, key, "publish").status_code == 200
    assert public(client)["collections"]["mentors"][-1]["photo"] is None
    photo = detail(client, "mentors~arabbhi")["data"]["photo"]
    assert client.delete(f"/api/v1/admin/media/{photo}").status_code == 409


def test_editors_cannot_change_the_website(client, imported, signed_in, refreshed):
    signed_in("editor")
    key = add(client, "modules", title="Draft module", text="x", topics=[{"text": "y"}]).json()["key"]
    assert act(client, key, "publish").status_code == 403
    assert act(client, "hero", "unpublish").status_code == 403
    assert refreshed == [] and "Draft module" not in titles(client, "modules")
    preview = client.get(f"{PAGE}/preview").json()["collections"]["modules"]
    assert preview[-1]["title"] == "Draft module"


@pytest.mark.parametrize(
    ("key", "changes", "where"),
    [
        ("stats", {"stats": [{"value": "1", "label": "one"}]}, ("stats",)),
        ("batch", {"facts": []}, ("facts",)),
        ("audience", {"groups": [{"title": "t", "text": "x"}] * 4}, ("groups",)),
        ("audience", {"groups": [{"title": "t", "text": "x"}] * 2 + [{"title": "t", "text": "x" * 111}]}, ("groups", 2, "text")),
        ("hero", {"primary_link": "javascript:alert(1)"}, ("primary_link",)),
        ("hero", {"heading": "No highlighted words"}, ("heading",)),
        ("admissions", {"phone": "call us"}, ("phone",)),
        ("modules~x", {"topics": []}, ("topics",)),
        ("modules~x", {"topics": [{"text": ""}]}, ("topics", 0, "text")),
    ],
)
def test_limits(key, changes, where):
    section = PAGES["pgda"].section(key)
    good = PGDA.get(key) or PGDA["modules~production"]
    good = {name: 1 if hasattr(value, "file") else value for name, value in good.items()}
    with pytest.raises(ContentInvalid) as error:
        section.validate({**good, **changes}, publishing=True)
    assert [path for path, _ in error.value.errors] == [where]


# --- The other programmes --------------------------------------------------

@pytest.mark.parametrize("slug", ["adtalks", "sparks", "workshops"])
def test_programme_pages_start_empty(client, db, signed_in, refreshed, slug):
    signed_in("publisher")
    assert client.get(f"/api/v1/content/{slug}").json()["sections"] == {}

    url = f"/api/v1/admin/content/pages/{slug}/sections/overview"
    assert client.put(url, json={"version": 0, "data": {"title": "Our page", "text": ""}}).status_code == 200
    assert client.get(f"/api/v1/content/{slug}").json()["sections"] == {}
    assert client.post(f"{url}/publish", json={"version": 1}).status_code == 200
    assert refreshed == [f"/programmes/{slug}"]
    assert client.get(f"/api/v1/content/{slug}").json()["sections"]["overview"]["title"] == "Our page"
