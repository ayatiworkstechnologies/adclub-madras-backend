"""The membership page: import, limits that keep text inside the design, fees, publishing,
permissions, artwork protection and website refresh."""

from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.modules.content import site
from app.modules.content.model import ContentRevision
from app.modules.media.model import MediaAsset
from scripts.import_membership import import_membership
from scripts.importing import _pictures, load_content


PAGE = "/api/v1/admin/content/pages/membership"
PUBLIC = "/api/v1/content/membership"
BUILT_IN = load_content("membership")


@pytest.fixture
def images(tmp_path):
    folder = tmp_path / "membership"
    folder.mkdir()
    for number, picture in enumerate(_pictures(list(BUILT_IN.values()))):
        Image.new("RGBA", (30 + number, 20), (number, 90, 60, 200)).save(folder / picture.file)
    return folder


@pytest.fixture
def imported(db, media_root, images):
    result = import_membership(db, images)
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


def tiers(client, **changes):
    rows = detail(client, "membership-fees")["data"]["tiers"]
    return [{**rows[0], **changes}, *rows[1:]]


def test_import(client, imported):
    done, kept = imported
    assert set(done) == BUILT_IN.keys() and kept == []
    page = client.get(PUBLIC).json()
    assert list(page["sections"]) == ["banner", "united-by-creativity", "why-become-a-member", "membership-fees"]
    fees = page["sections"]["membership-fees"]
    assert [(t["highlight"], t["fee"], t["gst_rate"]) for t in fees["tiers"]] == [
        ("Corporate", "6000", "18"), ("Individual", "2500", "18"), ("Student", "1000", "18"),
    ]
    benefits = page["sections"]["why-become-a-member"]["benefits"]
    assert len(benefits) == 4 and all(client.get(b["icon"]["url"]).status_code == 200 for b in benefits)
    assert page["sections"]["banner"]["image"]["width"] == 30
    assert page["seo"]["title"] == "Membership"


def test_import_again_keeps_every_admin_decision(client, db, imported, images, signed_in):
    signed_in("publisher")
    assert save(client, "membership-fees", period="(April – March 2027).").status_code == 200
    assert act(client, "banner", "unpublish").status_code == 200
    count = lambda: (db.scalar(select(func.count(ContentRevision.id))), db.scalar(select(func.count(MediaAsset.id))))  # noqa: E731
    before = count()
    db.rollback()
    done, kept = import_membership(db, images)
    assert done == [] and set(kept) == BUILT_IN.keys() and count() == before
    assert detail(client, "membership-fees")["data"]["period"] == "(April – March 2027)."
    assert "banner" not in client.get(PUBLIC).json()["sections"]


@pytest.mark.parametrize(
    ("key", "changes", "where"),
    [
        ("membership-fees", {"tiers": "fee=6,000"}, ["tiers", 0, "fee"]),
        ("membership-fees", {"tiers": "fee=0"}, ["tiers", 0, "fee"]),
        ("membership-fees", {"tiers": "gst_rate=180"}, ["tiers", 0, "gst_rate"]),
        ("membership-fees", {"tiers": "highlight=Organisational"}, ["tiers", 0, "highlight"]),
        ("membership-fees", {"tiers": "eligibility=" + "x" * 161}, ["tiers", 0, "eligibility"]),
        ("why-become-a-member", {"benefits": "title=" + "x" * 23}, ["benefits", 0, "title"]),
        ("banner", {"heading": "Disrupt With Distinction"}, ["heading"]),
        ("banner", {"heading": "One\nTwo\nThree"}, ["heading"]),
    ],
)
def test_limits_keep_text_inside_the_design(client, imported, signed_in, key, changes, where):
    signed_in("editor")
    (name, change), = changes.items()
    if name in ("tiers", "benefits"):
        field, _, value = change.partition("=")
        rows = detail(client, key)["data"][name]
        changes = {name: [{**rows[0], field: value}, *rows[1:]]}
    response = save(client, key, **changes)
    if response.status_code == 200:  # checks that only apply when publishing
        signed_in("publisher")
        response = act(client, key, "publish")
    assert response.status_code == 422 and response.json()["errors"][0]["path"] == where


def test_benefits_are_exactly_four(client, imported, signed_in):
    signed_in("publisher")
    rows = detail(client, "why-become-a-member")["data"]["benefits"]
    assert save(client, "why-become-a-member", benefits=rows[:3]).status_code == 200
    assert act(client, "why-become-a-member", "publish").status_code == 422
    assert save(client, "why-become-a-member", benefits=[*rows, rows[0]]).status_code == 422


def test_fees_from_draft_to_public(client, imported, signed_in, refreshed):
    signed_in("publisher")
    changed = tiers(client, fee="7000", eligibility="Agencies, media owners and marketers.")
    assert save(client, "membership-fees", tiers=changed).status_code == 200
    shown = lambda: client.get(PUBLIC).json()["sections"]["membership-fees"]["tiers"][0]  # noqa: E731
    assert shown()["fee"] == "6000"  # a draft until it is published
    assert act(client, "membership-fees", "publish").status_code == 200
    assert refreshed == ["/membership"]
    assert (shown()["fee"], shown()["eligibility"]) == ("7000", "Agencies, media owners and marketers.")
    assert act(client, "membership-fees", "revisions/1/restore").status_code == 200
    assert act(client, "membership-fees", "publish").status_code == 200
    assert shown()["fee"] == "6000"
    assert act(client, "membership-fees", "unpublish").status_code == 200
    assert "membership-fees" not in client.get(PUBLIC).json()["sections"]


def test_editors_never_change_the_website(client, imported, signed_in, refreshed):
    signed_in("editor")
    before = client.get(PUBLIC).json()
    assert save(client, "membership-fees", tiers=tiers(client, fee="1")).status_code == 200
    assert act(client, "membership-fees", "publish").status_code == 403
    assert act(client, "banner", "unpublish").status_code == 403
    assert client.get(PUBLIC).json() == before and refreshed == []


def test_membership_needs_a_session(client, imported):
    assert client.get(f"{PAGE}/sections/banner").status_code == 401
    assert client.get(f"{PAGE}/preview").status_code == 401


def test_artwork_is_protected_and_private_files_need_confirmation(client, imported, signed_in):
    signed_in("publisher")
    icon = detail(client, "why-become-a-member")["data"]["benefits"][0]["icon"]
    assert client.delete(f"/api/v1/admin/media/{icon}").status_code == 409

    out = BytesIO()
    Image.new("RGBA", (130, 87), (10, 10, 10, 0)).save(out, "PNG")
    new = client.post("/api/v1/admin/media", files={"files": ("icon.png", out.getvalue(), "image/png")})
    private = new.json()["uploaded"][0]["id"]
    rows = detail(client, "why-become-a-member")["data"]["benefits"]
    assert save(client, "why-become-a-member", benefits=[{**rows[0], "icon": private}, *rows[1:]]).status_code == 200
    asked = act(client, "why-become-a-member", "publish")
    assert asked.status_code == 428 and [m["id"] for m in asked.json()["private_media"]] == [private]
    assert act(client, "why-become-a-member", "publish", make_public=[private]).status_code == 200
