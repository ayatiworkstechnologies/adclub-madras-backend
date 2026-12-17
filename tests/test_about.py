"""The About Us page, and the records of collections that any page can have."""

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.modules.audit.model import AuditLog
from app.modules.content import service, site
from app.modules.content.model import ContentMedia, ContentRevision, ContentSection
from app.modules.content.pages import PAGES
from app.modules.content.registry import Collection, ContentInvalid, Page, Section, register_page
from app.modules.media.model import MediaAsset
from scripts.about_content import ABOUT
from scripts.import_about import import_about
from scripts.importing import ImportFailed, _pictures


PAGE = "/api/v1/admin/content/pages/about"
PUBLIC = "/api/v1/content/about"
SECTIONS = ["legacy", "journey", "past-presidents", "executive-committee", "facilities", "legendary-journey"]


@pytest.fixture
def images(tmp_path):
    folder = tmp_path / "images"
    for number, picture in enumerate(_pictures(list(ABOUT.values()))):
        path = folder / picture.file
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (40 + number, 30), (number * 5, 80, 40)).save(path, lossless=True)
    return folder


@pytest.fixture
def imported(db, media_root, images):
    result = import_about(db, images)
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
    """Pages the website was told about."""
    calls = []
    monkeypatch.setattr(site, "refresh", lambda page: calls.append(page.slug) or True)
    return calls


def collection(client, name) -> dict:
    return client.get(f"{PAGE}/collections/{name}").json()


def keys(client, name) -> list[str]:
    return [record["key"] for record in collection(client, name)["records"]]


def add(client, collection_name, /, **data):
    return client.post(f"{PAGE}/collections/{collection_name}/records", json={"data": data})


def detail(client, key) -> dict:
    return client.get(f"{PAGE}/sections/{key}").json()


def save(client, key, **changes):
    now = detail(client, key)
    return client.put(f"{PAGE}/sections/{key}", json={"version": now["version"], "data": {**now["data"], **changes}})


def act(client, key, action, **body):
    return client.post(f"{PAGE}/sections/{key}/{action}", json={"version": detail(client, key)["version"], **body})


def delete(client, key):
    return client.delete(f"{PAGE}/sections/{key}", params={"version": detail(client, key)["version"]})


def move(client, name, key, to, seen=None):
    now = keys(client, name)
    order = [k for k in now if k != key]
    order.insert(to, key)
    return client.put(f"{PAGE}/collections/{name}/order", json={"seen": seen or now, "order": order})


def public(client, name) -> list[str]:
    return [record["id"] for record in client.get(PUBLIC).json()["collections"][name]]


# --- Import ----------------------------------------------------------------

def test_import(client, imported):
    done, kept = imported
    assert set(done) == ABOUT.keys() and kept == []

    page = client.get(PUBLIC).json()
    assert list(page["sections"]) == SECTIONS
    assert page["seo"]["title"] == "About Us"
    assert [len(page["collections"][name]) for name in ("milestones", "presidents", "committees")] == [7, 45, 18]
    assert [m["id"] for m in page["collections"]["milestones"]][:3] == ["1956", "1977", "1986"]

    first = page["collections"]["presidents"][0]
    assert (first["id"], first["name"], first["start"], first["end"]) == (
        "s-balasubramanian", "S Balasubramanian", "2023", "2025",
    )
    assert first["photo"]["alt"] == "Portrait of S Balasubramanian"
    assert client.get(first["photo"]["url"]).status_code == 200
    committee = page["collections"]["committees"][0]
    assert committee["term"] == "2025-2026" and committee["office_bearers"][0]["role"] == "President"


def test_import_again_keeps_every_admin_decision(client, db, imported, images, signed_in):
    signed_in("publisher")
    assert save(client, "presidents~vijay-xavier", name="Edited name").status_code == 200
    assert act(client, "presidents~cd-harish", "unpublish").status_code == 200
    assert act(client, "milestones~1986", "unpublish").status_code == 200
    assert delete(client, "milestones~1986").status_code == 204
    assert act(client, "journey", "unpublish").status_code == 200
    move(client, "presidents", "presidents~paul-anthony", 0)
    revisions, files = db.scalar(select(func.count(ContentRevision.id))), db.scalar(select(func.count(MediaAsset.id)))
    db.rollback()

    done, kept = import_about(db, images)
    db.rollback()
    assert done == [] and set(kept) == ABOUT.keys()
    assert db.scalar(select(func.count(ContentRevision.id))) == revisions
    assert db.scalar(select(func.count(MediaAsset.id))) == files
    assert detail(client, "presidents~vijay-xavier")["data"]["name"] == "Edited name"
    assert "milestones~1986" not in keys(client, "milestones")
    assert keys(client, "presidents")[0] == "presidents~paul-anthony"
    page = client.get(PUBLIC).json()
    assert "journey" not in page["sections"] and "milestones" not in page["collections"]
    assert "cd-harish" not in [p["id"] for p in page["collections"]["presidents"]]


def test_import_is_all_or_nothing(db, media_root, images):
    (images / "presidents/rk-swamy.png").unlink()
    with pytest.raises(ImportFailed, match="rk-swamy"):
        import_about(db, images)
    db.rollback()
    assert db.scalar(select(func.count(ContentSection.id))) == 0


# --- Records ---------------------------------------------------------------

def test_record_from_new_to_deleted(client, db, imported, signed_in, refreshed):
    signed_in("publisher")
    new = add(client, "presidents", name="  New   President ")
    assert new.status_code == 201
    record = new.json()
    key = record["key"]
    assert record["collection"] == {"key": "presidents", "label": "Presidents"}
    assert (record["label"], record["status"], record["version"]) == ("New   President", "draft", 1)
    assert keys(client, "presidents")[0] == key  # newest first
    assert len(public(client, "presidents")) == 45

    refused = act(client, key, "publish")
    assert refused.status_code == 422
    assert {e["path"][0] for e in refused.json()["errors"]} == {"organisation", "start", "end"}

    assert save(client, key, organisation="Club", start="2025", end="2024").json()["errors"] == [
        {"path": ["end"], "message": "The last year is before the first year"}
    ]
    assert save(client, key, organisation="Club", start="2025", end="soon").status_code == 422
    assert save(client, key, organisation="Club", start="2025", end="2026").status_code == 200
    assert len(public(client, "presidents")) == 45  # still a draft

    published = act(client, key, "publish").json()
    assert published["site_refreshed"] is True and refreshed == ["about"]
    assert public(client, "presidents")[0] == key.partition("~")[2]

    # A newer draft does not change the website.
    save(client, key, name="Renamed")
    assert client.get(PUBLIC).json()["collections"]["presidents"][0]["name"] == "New   President"
    assert collection(client, "presidents")["waiting"] == 1

    assert delete(client, key).status_code == 400  # on the website
    assert act(client, key, "unpublish").json()["site_refreshed"] is True
    assert len(public(client, "presidents")) == 45
    assert delete(client, key).status_code == 204
    assert client.get(f"{PAGE}/sections/{key}").status_code == 404
    assert key not in keys(client, "presidents")

    actions = set(db.scalars(select(AuditLog.action)))
    assert {"content.published", "content.unpublished", "content.deleted"} <= actions


def test_restore_a_record(client, imported, signed_in):
    signed_in("editor")
    key = "milestones~1977"
    before = detail(client, key)["data"]
    save(client, key, description="Changed")
    restored = act(client, key, "revisions/1/restore").json()
    assert restored["data"] == before and restored["status"] == "published"


def test_unknown_records_are_not_created(client, db, imported, signed_in):
    signed_in("publisher")
    for key in ("presidents~nobody", "presidents~", "nothing~1", "presidents"):
        assert client.get(f"{PAGE}/sections/{key}").status_code == 404
        body = {"version": 0, "data": {}}
        assert client.put(f"{PAGE}/sections/{key}", json=body).status_code == 404
        assert client.post(f"{PAGE}/publish", json={"versions": {key: 0}}).status_code == 404
    assert client.get(f"{PAGE}/collections/nothing").status_code == 404
    assert add(client, "presidents", unknown="x").status_code == 422
    assert len(keys(client, "presidents")) == 45


def test_sections_cannot_be_deleted(client, imported, signed_in):
    signed_in("super_admin")
    act(client, "legacy", "unpublish")
    assert delete(client, "legacy").status_code == 405


def test_deleted_record_refuses_late_changes(client, db, imported, signed_in, make_user):
    signed_in("publisher")
    key = "milestones~1995"
    act(client, key, "unpublish")
    page = PAGES["about"]
    version = detail(client, key)["version"]
    assert delete(client, key).status_code == 204
    identity = service.AuthenticatedUser(
        user=make_user("editor", email="late@example.com"), session_id=0, roles=frozenset(), permissions=frozenset()
    )
    for seen in (version, version + 1):
        with pytest.raises(service.Conflict):
            service.save_draft(db, identity, page, page.section(key), seen, {"year": "1995", "description": "Late"})
        db.rollback()


# --- Order -----------------------------------------------------------------

def test_order_is_a_draft_until_published(client, imported, signed_in, refreshed):
    signed_in("publisher")
    live = public(client, "milestones")
    moved = move(client, "milestones", "milestones~2006", 0).json()
    assert moved["order_changed"] is True and moved["waiting"] == 0
    assert public(client, "milestones") == live and refreshed == []
    preview = client.get(f"{PAGE}/preview").json()["collections"]["milestones"]
    assert preview[0]["id"] == "2006"

    seen = keys(client, "milestones")
    done = client.post(f"{PAGE}/collections/milestones/order/publish", json={"seen": seen}).json()
    assert done["order_changed"] is False and done["site_refreshed"] is True
    assert public(client, "milestones") == ["2006", *live[:-1]]
    again = client.post(f"{PAGE}/collections/milestones/order/publish", json={"seen": seen})
    assert again.status_code == 400


def test_order_conflicts(client, imported, signed_in):
    signed_in("publisher")
    old = keys(client, "milestones")
    assert move(client, "milestones", old[0], 3).status_code == 200
    assert move(client, "milestones", old[1], 0, seen=old).status_code == 409
    url = f"{PAGE}/collections/milestones/order"
    now = keys(client, "milestones")
    assert client.put(url, json={"seen": now, "order": now[:-1]}).status_code == 409
    assert client.put(url, json={"seen": now, "order": [*now[:-1], now[0]]}).status_code == 409
    assert client.post(f"{url}/publish", json={"seen": old}).status_code == 409
    assert keys(client, "milestones") == now


def test_a_record_goes_live_in_its_place_without_the_rest_of_the_order(client, imported, signed_in):
    signed_in("publisher")
    live = public(client, "milestones")
    key = add(client, "milestones", year="1980", description="New").json()["key"]
    assert keys(client, "milestones")[-1] == key  # at the end
    move(client, "milestones", key, 2)  # after 1956 and 1977
    move(client, "milestones", "milestones~2006", 0)  # waits
    act(client, key, "publish")
    assert public(client, "milestones") == [*live[:2], key.partition("~")[2], *live[2:]]
    assert collection(client, "milestones")["order_changed"] is True


def test_republishing_keeps_the_place(client, imported, signed_in):
    signed_in("publisher")
    live = public(client, "milestones")
    act(client, "milestones~1994", "unpublish")
    assert public(client, "milestones") == [i for i in live if i != "1994"]
    act(client, "milestones~1994", "publish")
    assert public(client, "milestones") == live


# --- Publishing together ---------------------------------------------------

def test_publish_many_records_or_none(client, imported, signed_in):
    signed_in("publisher")
    good = add(client, "milestones", year="2010", description="Good").json()
    bad = add(client, "milestones", year="2011").json()
    versions = {good["key"]: 1, bad["key"]: 1}
    refused = client.post(f"{PAGE}/publish", json={"versions": versions})
    assert refused.status_code == 422 and refused.json()["errors"][0]["path"] == [bad["key"], "description"]
    assert len(public(client, "milestones")) == 7

    version = save(client, bad["key"], description="Now good").json()["version"]
    done = client.post(f"{PAGE}/publish", json={"versions": {good["key"]: 1, bad["key"]: version}})
    assert done.status_code == 200
    assert next(c for c in done.json()["collections"] if c["key"] == "milestones")["published"] == 9
    assert [m["year"] for m in client.get(PUBLIC).json()["collections"]["milestones"]][-2:] == ["2010", "2011"]


def test_committee_terms(client, imported, signed_in):
    signed_in("publisher")
    assert add(client, "committees", term="2026").status_code == 422
    assert add(client, "committees", term="2026-2028").status_code == 422
    key = add(client, "committees", term="2025-2026").json()["key"]
    assert keys(client, "committees")[0] == key

    empty = act(client, key, "publish").json()["errors"]
    assert empty == [{"path": ["office_bearers"], "message": "Add at least one person before publishing"}]
    save(client, key, members=[{"name": "A", "detail": ""}])
    twice = act(client, key, "publish")
    assert twice.status_code == 422 and "already on the website" in twice.json()["errors"][0]["message"]

    save(client, key, term="2026-2027")
    assert act(client, key, "publish").status_code == 200
    terms = [c["term"] for c in client.get(PUBLIC).json()["collections"]["committees"]]
    assert terms[:2] == ["2026-2027", "2025-2026"] and len(terms) == 19
    # Unchanged title: publishing it again is fine.
    save(client, key, members=[{"name": "A", "detail": ""}, {"name": "B", "detail": ""}])
    assert act(client, key, "publish").status_code == 200
    assert next(r for r in collection(client, "committees")["records"] if r["key"] == key)["description"] == "2 people"


# --- What the public sees --------------------------------------------------

def test_records_are_private_without_their_section(client, imported, signed_in):
    signed_in("publisher")
    act(client, "past-presidents", "unpublish")
    page = client.get(PUBLIC).json()
    assert "presidents" not in page["collections"] and "milestones" in page["collections"]
    assert collection(client, "presidents")["section_published"] is False


def test_empty_collection(client, imported, signed_in):
    signed_in("publisher")
    for key in keys(client, "milestones"):
        assert act(client, key, "unpublish").status_code == 200
    page = client.get(PUBLIC).json()
    assert page["collections"]["milestones"] == [] and "journey" in page["sections"]


def test_homepage_has_no_collections(client, db):
    assert client.get("/api/v1/content/homepage").json()["collections"] == {}


# --- Media -----------------------------------------------------------------

def test_media_of_records(client, db, imported, signed_in):
    signed_in("publisher")
    key = "presidents~rk-swamy"
    photo = detail(client, key)["data"]["photo"]
    used = client.get(f"/api/v1/admin/media/{photo}").json()["usages"]
    assert used == [{"label": "About Us", "name": "President RK Swamy (draft and published)"}]
    assert client.delete(f"/api/v1/admin/media/{photo}").status_code == 409

    act(client, key, "unpublish")
    assert client.delete(f"/api/v1/admin/media/{photo}").status_code == 409  # the draft
    delete(client, key)
    db.rollback()
    assert db.scalar(select(func.count()).select_from(ContentMedia).where(ContentMedia.media_id == photo)) == 0
    assert client.delete(f"/api/v1/admin/media/{photo}").status_code == 204


def test_private_portrait_needs_confirmation(client, db, imported, signed_in):
    signed_in("publisher")
    key = "presidents~rk-swamy"
    image = client.get(f"/api/v1/admin/media/{detail(client, key)['data']['photo']}/files/original").content
    from io import BytesIO

    out = BytesIO()
    Image.open(BytesIO(image)).rotate(180).resize((99, 60)).save(out, "PNG")
    new = client.post("/api/v1/admin/media", files={"files": ("new.png", out.getvalue(), "image/png")})
    photo = new.json()["uploaded"][0]["id"]
    save(client, key, photo=photo)
    asked = act(client, key, "publish")
    assert asked.status_code == 428 and [m["id"] for m in asked.json()["private_media"]] == [photo]
    assert act(client, key, "publish", make_public=[photo]).status_code == 200


# --- Permissions -----------------------------------------------------------

def test_editors_edit_but_never_change_the_website(client, imported, signed_in, refreshed):
    signed_in("editor")
    before = client.get(PUBLIC).json()
    key = add(client, "milestones", year="2012", description="New").json()["key"]
    assert move(client, "milestones", key, 0).status_code == 200
    assert save(client, key, year="2013").status_code == 200
    assert act(client, key, "publish").status_code == 403
    assert act(client, "milestones~1956", "unpublish").status_code == 403
    seen = keys(client, "milestones")
    assert client.post(f"{PAGE}/collections/milestones/order/publish", json={"seen": seen}).status_code == 403
    assert delete(client, "milestones~1956").status_code == 400
    assert client.get(PUBLIC).json() == before and refreshed == []
    assert delete(client, key).status_code == 204


def test_collections_need_a_session(client, imported):
    for method, path in (
        ("GET", "collections/milestones"), ("POST", "collections/milestones/records"),
        ("PUT", "collections/milestones/order"), ("POST", "collections/milestones/order/publish"),
        ("DELETE", "sections/milestones~1956?version=1"),
    ):
        assert client.request(method, f"{PAGE}/{path}", json={}).status_code == 401


# --- Set-up ----------------------------------------------------------------

def test_wrong_collections_fail_at_startup():
    milestone = PAGES["about"].collection("milestones").model
    section = Section("one", "One", "", milestone)

    def page(**changes):
        values = dict(key="many", label="Many", description="", item="thing", model=milestone, section="one", title_field="year", summary=str)
        return Page("broken", "Broken", "", (section,), None, (Collection(**values | changes),))

    for changes in ({"key": "one"}, {"section": "two"}, {"title_field": "name"}):
        with pytest.raises(ValueError):
            register_page(page(**changes))
    assert "broken" not in PAGES


def test_section_fields():
    def errors(key, **changes):
        section = PAGES["about"].section(key)
        try:
            section.validate({**section.blank(), **changes})
        except ContentInvalid as error:
            return [path for path, _ in error.errors]
        return []

    assert errors("facilities", phone="+91 82487") == [("phone",)]
    assert errors("facilities", email="nobody") == [("email",)]
    assert errors("legacy", phones=[{"number": "044 42694778"}, {"number": "call us"}]) == [("phones", 1, "number")]
    assert errors("past-presidents", heading="Past *Presidents*") == []
    assert errors("past-presidents", heading="Past *Presidents and others*") == [("heading",)]
